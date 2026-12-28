"""LLM-as-judge: grade each agent answer against the scenario's ground truth.

Usage: .venv/bin/python agent/judge.py results/<file>.jsonl [...]
Writes results/judged.jsonl (one row per graded answer; re-running skips graded rows).
"""
import json, sys
from pathlib import Path
import anthropic

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "judged.jsonl"
JUDGE_MODEL = "claude-sonnet-5-5"
INSTR = """You grade an SRE agent's diagnosis of a Kubernetes LLM-serving incident against the ground truth.
Return only JSON: {"root_cause": "correct|partial|wrong", "fix": "correct|partial|wrong|missing", "reason": "<one sentence>"}
root_cause = correct if the answer states every key fact (wording may differ); partial if it identifies the right
component/mechanism but misses or misstates a key fact; wrong otherwise (including blaming a different cause).
fix = correct if the proposed fix would resolve the ground-truth root cause."""

SCHEMA = {"type": "object",
          "properties": {"root_cause": {"type": "string", "enum": ["correct", "partial", "wrong"]},
                         "fix": {"type": "string", "enum": ["correct", "partial", "wrong", "missing"]},
                         "reason": {"type": "string"}},
          "required": ["root_cause", "fix", "reason"], "additionalProperties": False}
client = anthropic.Anthropic()


def grade(meta, final):
    msg = (f"Ground-truth root cause: {meta['root_cause']}\nKey facts: {json.dumps(meta['key_facts'])}\n"
           f"Ground-truth fix: {meta['fix']}\n\nAgent answer: {json.dumps(final)}")
    r = client.messages.create(
        model=JUDGE_MODEL, max_tokens=8000, system=INSTR,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": msg}])
    return json.loads(next(b.text for b in r.content if b.type == "text"))


def main():
    metas = {json.load(open(p))["id"]: json.load(open(p)) for p in (ROOT / "scenarios").glob("*/meta.json")}
    done = set()
    if OUT.exists():
        done = {(r["model"], r["cond"], r["scenario"], r["run"]) for r in map(json.loads, open(OUT))}
    for f in sys.argv[1:]:
        for line in open(f):
            r = json.loads(line)
            key = (r["model"], r["cond"], r["scenario"], r["run"])
            if key in done:
                continue
            final = r["final"] or {"answer": "no final answer"}
            g = grade(metas[r["scenario"]], final)
            row = {"model": r["model"], "cond": r["cond"], "scenario": r["scenario"], "run": r["run"],
                   "gt_layer": r["gt_layer"], "pred_layer": (r["final"] or {}).get("layer", ""),
                   "steps": r["steps"], "bad_cmds": r["bad_cmds"], **g}
            with open(OUT, "a") as o:
                o.write(json.dumps(row) + "\n")
            print(key, g["root_cause"], g["fix"], flush=True)


if __name__ == "__main__":
    main()
