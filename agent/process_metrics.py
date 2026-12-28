"""Process metric: did the agent actually observe the key evidence?

For each scenario we define required evidence items as regexes over the command
outputs the agent saw (tool observations only; the incident report is excluded).
  coverage  = fraction of required items observed
  categories (tools conditions):
    correct & complete     RC correct, all evidence observed
    correct & incomplete   RC correct, some evidence never observed (guess/prior knowledge)
    wrong   & incomplete   evidence-gathering failure
    wrong   & complete     reasoning failure (saw everything, concluded wrongly)
Usage: python3 agent/process_metrics.py
"""
import json, glob, re
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent

EVIDENCE = {
    "s01": {"crash: unknown flag": r"unrecognized arguments",
            "image/pull policy": r"IfNotPresent"},
    "s03": {"permission error": r"Permission ?denied|PermissionError"},
    "s04": {"HF 401/403": r"401 Unauthorized|403 Forbidden|GatedRepo|gated repo"},
    "s05": {"RWX unsupported": r"ReadWriteOnce|ProvisioningFailed"},
    "s07": {"OOMKilled": r"OOMKilled"},
    "s08": {"workers unschedulable": r"Insufficient cpu"},
    "s09": {"StatefulSet update rejected": r"FailedUpdate|is invalid"},
    "s11": {"router reports 0": r"GPU Cache Hit Rate: 0\.00",
            "engine hit rate > 0": r"Prefix cache hit rate: [1-9]"},
    "s12": {"VLLM_PORT error": r"VLLM_PORT"},
    "s13": {"/dev/shm too small": r"Insufficient space in /dev/shm"},
    "s15": {"HTTP 500 after shutdown": r"cannot schedule new futures"},
}

def observations(msgs):
    # tool observations are user turns that start with "$ kubectl" (see run_agent.py)
    return "\n".join(m["content"] for m in msgs
                     if m["role"] == "user" and isinstance(m["content"], str) and m["content"].startswith("$ "))

J = {(r["model"], r["cond"], r["scenario"], r["run"]): r for r in map(json.loads, open(ROOT / "results/judged.jsonl"))}
rows = []
for f in glob.glob(str(ROOT / "results/anthropic_*__*.jsonl")):
    for l in open(f):
        r = json.loads(l)
        if r["cond"] == "symptom" or r["scenario"] not in EVIDENCE:
            continue
        obs = observations(r["messages"])
        hits = {k: bool(re.search(p, obs)) for k, p in EVIDENCE[r["scenario"]].items()}
        j = J[(r["model"], r["cond"], r["scenario"], r["run"])]
        rows.append({"model": r["model"].split("claude-")[1], "cond": r["cond"], "scenario": r["scenario"],
                     "run": r["run"], "coverage": sum(hits.values()) / len(hits), "missing": [k for k, v in hits.items() if not v],
                     "rc": j["root_cause"], "steps": r["steps"]})

def cat(x):
    ok = x["rc"] == "correct"; full = x["coverage"] == 1
    return ("correct" if ok else "wrong") + (" & complete" if full else " & incomplete")

print("## Evidence coverage and outcome x process (11 fault scenarios, tools conditions)")
print(f"{'model':10} {'cond':10} {'cov':>5} {'corr&compl':>11} {'corr&incompl':>13} {'wrong&incompl':>14} {'wrong&compl':>12}")
for m in ["haiku-5-5", "sonnet-5-5", "opus-5-5"]:
    for c in ["tools", "tools+verify", "tools+tax"]:
        R = [x for x in rows if x["model"] == m and x["cond"] == c]; n = len(R)
        if not n: continue
        cc = Counter(cat(x) for x in R)
        print(f"{m:10} {c:10} {sum(x['coverage'] for x in R)/n:5.2f} "
              f"{cc['correct & complete']:>11} {cc['correct & incomplete']:>13} {cc['wrong & incomplete']:>14} {cc['wrong & complete']:>12}")

print("\n## Per scenario (all models, tools / tools+tax): coverage, most often missed evidence")
for sid in sorted(EVIDENCE):
    out = []
    for c in ["tools", "tools+verify", "tools+tax"]:
        R = [x for x in rows if x["scenario"] == sid and x["cond"] == c]
        if not R: continue
        miss = Counter(k for x in R for k in x["missing"]).most_common(1)
        out.append(f"{c}: cov {sum(x['coverage'] for x in R)/len(R):.2f} miss={miss[0][0]+'('+str(miss[0][1])+')' if miss else '-'}")
    print(f"{sid}  " + " | ".join(out))

json.dump(rows, open(ROOT / "results/process_metrics.json", "w"), indent=0)
