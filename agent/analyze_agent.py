"""Summarize judged agent results across models and conditions.
Usage: python3 agent/analyze_agent.py"""
import json, glob, re
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
J = [json.loads(l) for l in open(ROOT / "results/judged.jsonl")]
META = {json.load(open(p))["id"]: json.load(open(p)) for p in glob.glob(str(ROOT / "scenarios/*/meta.json"))}
CONDS = ["symptom", "tools", "tools+verify", "tools+tax"]
MODELS = [m for m in ["anthropic:claude-haiku-5-5", "anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5"]
          if any(r["model"] == m for r in J)]
# $/MTok: input, output, cache read, cache write (5-min, 1.25x input)
PRICE = {"haiku": (0.10, 0.50, 0.01, 0.125), "sonnet": (2.0, 10.0, 0.10, 2.5), "opus": (4.0, 20.0, 0.20, 5.0)}
short = lambda m: m.split("claude-")[-1]

def lay(s):
    m = re.match(r"\s*(L\d)", s or "")
    return m.group(1) if m else ("none" if "none" in (s or "").lower() else "?")

def pct(n, d): return f"{100*n/d:5.1f}%" if d else "  -  "

print("## Overall: 12 scenarios x 3 runs per (model, condition)")
print(f"{'model':12} {'cond':10} {'RC correct':>11} {'RC corr+part':>13} {'layer acc':>10} {'fix correct':>12} {'steps':>6}")
for m in MODELS:
    for c in CONDS:
        R = [r for r in J if r["model"] == m and r["cond"] == c]; n = len(R)
        if not n: continue
        print(f"{short(m):12} {c:10} {pct(sum(r['root_cause']=='correct' for r in R),n):>11} "
              f"{pct(sum(r['root_cause']!='wrong' for r in R),n):>13} "
              f"{pct(sum(lay(r['pred_layer'])==r['gt_layer'] for r in R),n):>10} "
              f"{pct(sum(r['fix']=='correct' for r in R),n):>12} {sum(r['steps'] for r in R)/n:6.1f}")

for m in MODELS:
    print(f"\n## {short(m)}: root cause correct (of 3) [predicted layers]")
    print(f"{'id':5} {'gt':5} {'sym':4} " + " ".join(f"{c:>22}" for c in CONDS))
    for sid in sorted(META):
        cells = []
        for c in CONDS:
            R = [r for r in J if r["model"] == m and r["cond"] == c and r["scenario"] == sid]
            cells.append(f"{sum(r['root_cause']=='correct' for r in R)}/{len(R)} [{','.join(lay(r['pred_layer']) for r in R)}]")
        print(f"{sid:5} {META[sid]['layer']:5} {META[sid]['symptom']:4} " + " ".join(f"{x:>22}" for x in cells))

print("\n## Start-up failures (S3: 6 scenarios spanning L2/L3/L7) - layer accuracy / RC correct")
for m in MODELS:
    for c in CONDS:
        R = [r for r in J if r["model"] == m and r["cond"] == c and META[r["scenario"]]["symptom"] == "S3"]
        if R:
            print(f"  {short(m):12} {c:10} layer {pct(sum(lay(r['pred_layer'])==r['gt_layer'] for r in R),len(R))}"
                  f"  RC {pct(sum(r['root_cause']=='correct' for r in R),len(R))}")

print("\n## Engine-boundary failures (L7: s12,s13,s15) predicted as L3 (fix-location bias)")
for m in MODELS:
    for c in CONDS:
        R = [r for r in J if r["model"] == m and r["cond"] == c and r["gt_layer"] == "L7"]
        if R:
            print(f"  {short(m):12} {c:10} L3 {sum(lay(r['pred_layer'])=='L3' for r in R)}/{len(R)}"
                  f"  L7 {sum(lay(r['pred_layer'])=='L7' for r in R)}/{len(R)}")

print("\n## Cost (agent runs only)")
for m in MODELS:
    tot = defaultdict(float)
    for f in glob.glob(str(ROOT / f"results/{m.replace(':','_')}__*.jsonl")):
        for l in open(f):
            for u in json.loads(l)["usage"]:
                for k in ("input", "output", "cache_read", "cache_write"): tot[k] += u.get(k, 0)
    p = PRICE[[k for k in PRICE if k in m][0]]
    cost = (tot["input"]*p[0] + tot["output"]*p[1] + tot["cache_read"]*p[2] + tot["cache_write"]*p[3]) / 1e6
    print(f"  {short(m):12} {dict((k,int(v)) for k,v in tot.items())}  ${cost:.2f}")
