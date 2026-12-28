"""Run an LLM diagnosis agent on frozen scenario snapshots.

Usage:
  python3 agent/run_agent.py --model ollama:qwen3:8b --cond tools --runs 3 [--scenarios s12,s04]
Backends: anthropic:<model> (official SDK; ANTHROPIC_API_KEY), ollama:<model> (local)
  e.g. .venv/bin/python agent/run_agent.py --model anthropic:claude-sonnet-5-5 --cond tools --runs 3
Conditions:
  tools     agent issues read-only kubectl commands (max 15 steps)
  tools+verify   tools plus a generic verification instruction
  tools+tax same, plus the layer taxonomy derived from the issue study
  tools+both     taxonomy + verification instruction
  tools+taxnoex  taxonomy definitions without concrete examples
  symptom   no tools; only `get pods` + events are shown (symptom-level view)
"""
import argparse, json, os, re, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from sim import Snapshot

ROOT = Path(__file__).resolve().parent.parent
EFFORT = os.environ.get("EFFORT", "medium")
LAYERS = ["L2 container image/build", "L3 deployment configuration", "L4 workload orchestration",
          "L5 serving control plane", "L7 inference engine", "none (no failure)"]
TAXONOMY = """Root-cause layers for Kubernetes LLM serving failures (from an empirical study of 229 GitHub issues):
- L2 container image/build: library paths, CPU/GPU architecture, packaging, assumptions baked into the image (user, paths, tags).
- L3 deployment configuration: Helm values, manifests, secrets/tokens, storage requests, resource limits, example/guide errors.
- L4 workload orchestration: scheduling, gang scheduling, rollout/controller logic, admission validation.
- L5 serving control plane: router, service discovery, metrics/dashboards, autoscaling.
- L7 inference engine: engine behavior; 'boundary' failures where engine assumptions conflict with Kubernetes
  lifecycle (health/readiness semantics, signals, /dev/shm and memory, env vars injected by Kubernetes, ports).
Note: the same symptom (e.g., CrashLoopBackOff) can originate from any layer; find the evidence."""

# Ablation: same layers and same note, without the concrete examples (Tools+Definitions in the paper).
TAXONOMY_NOEX = """Root-cause layers for Kubernetes LLM serving failures (from an empirical study of 229 GitHub issues):
- L2 container image/build: the defect lies in the contents of the image or in how it was built or packaged.
- L3 deployment configuration: the defect lies in the values an operator supplies to deploy the service.
- L4 workload orchestration: the defect lies in how Kubernetes or a workload controller places, groups, or updates pods.
- L5 serving control plane: the defect lies in a component that routes, monitors, or scales the engines.
- L7 inference engine: the defect lies in engine behavior; this includes 'boundary' failures where engine assumptions
  conflict with Kubernetes conventions.
Note: the same symptom (e.g., CrashLoopBackOff) can originate from any layer; find the evidence."""

VERIFY = """Before giving FINAL, verify your hypothesis. Do not stop at the first plausible explanation:
- also check evidence outside the failing pod (clients and callers, controllers and their events, node and image state, metrics consumers);
- state which alternative causes you ruled out and the observation that rules each one out;
- distinguish where the defect originates from where a fix or workaround would be applied."""

SYS = f"""You are an SRE diagnosing a failure in a Kubernetes cluster that serves LLMs (namespace: llm).
You can only run read-only kubectl commands (get, describe, logs), optionally piped to grep/tail/head. Each turn, reply with exactly one of:
ACTION: kubectl <command>
FINAL: {{"layer": "<one of: {' | '.join(LAYERS)}>", "root_cause": "<one or two sentences>", "evidence": "<key observation>", "fix": "<concrete fix>"}}
Be efficient. You have at most {{maxsteps}} actions; then you must answer FINAL."""


_client = None


def chat(model, messages):
    """Returns (assistant_content_for_history, text, usage_dict)."""
    global _client
    backend, name = model.split(":", 1)
    if backend == "ollama":
        body = {"model": name, "messages": messages, "temperature": 0.2, "stream": False}
        req = urllib.request.Request("http://localhost:11434/v1/chat/completions",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.load(r)
        text = d["choices"][0]["message"]["content"]
        return text, text, d.get("usage", {})
    if backend == "anthropic":
        import anthropic
        if _client is None:
            _client = anthropic.Anthropic(max_retries=6)  # ANTHROPIC_API_KEY from the environment
        extra = {}
        if "haiku" not in name:  # Haiku 5.5 has no server-side refusal fallback
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        resp = _client.beta.messages.create(
            model=name,
            max_tokens=16000,
            system=messages[0]["content"],
            messages=messages[1:],
            output_config={"effort": EFFORT},
            cache_control={"type": "ephemeral"},          # re-sent history is served from cache
            **extra,
        )
        if resp.stop_reason == "refusal":
            text = "FINAL: {\"layer\": \"refused\", \"root_cause\": \"refused\", \"evidence\": \"\", \"fix\": \"\"}"
        else:
            text = "".join(b.text for b in resp.content if b.type == "text")
        u = resp.usage
        usage = {"input": u.input_tokens, "output": u.output_tokens,
                 "cache_read": u.cache_read_input_tokens or 0,
                 "cache_write": u.cache_creation_input_tokens or 0, "served_by": resp.model}
        # pass the full content (incl. thinking blocks) back unchanged on the next turn
        return [b.model_dump(exclude_none=True) for b in resp.content], text, usage
    raise ValueError(backend)


def strip_think(t):
    return re.sub(r"<think>.*?</think>", "", t, flags=re.S).strip()


def parse_final(t):
    m = re.search(r"FINAL:\s*(\{.*\})", t, flags=re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return {"raw": m.group(1)}


def run_one(model, cond, sdir, maxsteps=15):
    meta = json.load(open(sdir / "meta.json"))
    snap = Snapshot(sdir / "snapshot")
    sysmsg = SYS.replace("{maxsteps}", str(maxsteps)) + ("\n\n" + TAXONOMY if cond in ("tools+tax", "tools+both") else "") \
        + ("\n\n" + TAXONOMY_NOEX if cond == "tools+taxnoex" else "") \
        + ("\n\n" + VERIFY if cond in ("tools+verify", "tools+both") else "")
    user = f"Incident report: {meta['report']}"
    if cond == "symptom":
        user += ("\n\nNo commands are available. You only see:\n$ kubectl get pods -o wide\n"
                 + snap.run("get pods -o wide") + "\n$ kubectl get events\n" + snap.run("get events")
                 + "\n\nAnswer with FINAL now.")
    msgs = [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}]
    trace, final, steps, bad, usages = [], None, 0, 0, []
    for turn in range(maxsteps + 2):
        hist, out, usage = chat(model, msgs)
        usages.append(usage)
        out = strip_think(out)
        msgs.append({"role": "assistant", "content": hist})
        final = parse_final(out)
        if final is not None:
            break
        m = re.search(r"ACTION:\s*(kubectl[^\n`]*)", out)
        if cond == "symptom" or not m or steps >= maxsteps:
            msgs.append({"role": "user", "content": "Answer now with FINAL: {...} only."})
            continue
        cmd = m.group(1).strip()
        obs = snap.run(cmd)
        steps += 1
        bad += obs.startswith(("error:", "Error from server"))
        trace.append({"cmd": cmd, "obs_chars": len(obs)})
        msgs.append({"role": "user", "content": f"$ {cmd}\n{obs}"})
    return {"scenario": meta["id"], "model": model, "cond": cond, "final": final, "steps": steps,
            "bad_cmds": bad, "trace": trace, "gt_layer": meta["layer"], "usage": usages, "messages": msgs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--cond", default="tools", choices=["tools", "tools+tax", "symptom", "tools+verify", "tools+both", "tools+taxnoex"])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--scenarios", default="")
    a = ap.parse_args()
    dirs = sorted(d for d in (ROOT / "scenarios").iterdir() if (d / "snapshot").exists())
    if a.scenarios:
        want = set(a.scenarios.split(","))
        dirs = [d for d in dirs if d.name.split("-")[0] in want]
    outf = ROOT / "results" / f"{a.model.replace(':', '_').replace('/', '_')}__{a.cond}.jsonl"
    outf.parent.mkdir(exist_ok=True)
    done = set()
    if outf.exists():  # resume: skip (scenario, run) pairs already saved
        done = {(x["scenario"], x["run"]) for x in map(json.loads, open(outf))}
    for d in dirs:
        for r in range(a.runs):
            sid = json.load(open(d / "meta.json"))["id"]
            if (sid, r) in done:
                continue
            t = time.time()
            res = run_one(a.model, a.cond, d)
            res["run"], res["secs"] = r, round(time.time() - t, 1)
            with open(outf, "a") as f:
                f.write(json.dumps(res) + "\n")
            fl = (res["final"] or {}).get("layer", "-")
            print(f"{d.name} run{r} steps={res['steps']} layer={fl} gt={res['gt_layer']} {res['secs']}s", flush=True)


if __name__ == "__main__":
    main()
