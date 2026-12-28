"""Summarize labels: distributions and cross-tabs used in the paper.

Usage: python3 analyze.py [labels_file=data/labels.jsonl]
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
LF = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "labels.jsonl"

SHORT = {
    "llm-d__llm-d": "llm-d", "vllm-project__production-stack": "prod-stack",
    "vllm-project__vllm__k8s": "vLLM", "kubernetes-sigs__lws": "LWS",
    "NVIDIA__gpu-operator": "GPU-Op",
}
LAYERS = ["L1", "L2", "L3", "L4", "L5", "L6", "L7", "LU"]
SYMS = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"]
TRIG = ["T1", "T2", "T3", "T4", "T5", "T0"]
RES = ["R1", "R2", "R3", "R4", "R5", "R6"]

labels = [json.loads(l) for l in open(LF)]
for r in labels:
    r["source"] = SHORT[r["id"].split("#")[0]]

inc = [r for r in labels if r["include"]]
print(f"labeled={len(labels)} included={len(inc)} excluded={len(labels)-len(inc)} "
      f"{dict(Counter(r['exclude_code'] for r in labels if not r['include']))}")
print("excluded by source:", dict(Counter(r["source"] for r in labels if not r["include"])))


def dist(key, order):
    c = Counter(r[key] for r in inc)
    return "  ".join(f"{k}={c[k]}({c[k]/len(inc):.0%})" for k in order)


def crosstab(rk, rows, ck, cols, title):
    print(f"\n## {title}")
    print(f"{'':10}" + "".join(f"{c:>8}" for c in cols) + f"{'total':>8}")
    for rv in rows:
        sub = [r for r in inc if r[rk] == rv]
        if not sub:
            continue
        cc = Counter(r[ck] for r in sub)
        print(f"{rv:10}" + "".join(f"{cc[c]:>8}" for c in cols) + f"{len(sub):>8}")


print("\n## Root-cause layer\n" + dist("layer", LAYERS))
eng = Counter(r["engine_subtype"] for r in inc if r["layer"] == "L7")
print("L7 subtypes:", dict(eng))
print("\n## Symptom\n" + dist("symptom", SYMS))
print("\n## Trigger\n" + dist("trigger", TRIG))
print("\n## Resolution\n" + dist("resolution", RES))
print("\n## Confidence\n" + dist("confidence", ["high", "med", "low"]))

srcs = ["GPU-Op", "LWS", "llm-d", "prod-stack", "vLLM"]
crosstab("source", srcs, "layer", LAYERS, "Source x Layer")
crosstab("layer", LAYERS, "symptom", SYMS, "Layer x Symptom")
crosstab("layer", LAYERS, "resolution", RES, "Layer x Resolution")
crosstab("layer", LAYERS, "trigger", TRIG, "Layer x Trigger")
crosstab("gh_status", ["completed", "not_planned", "open"], "resolution", RES,
         "GitHub status x Judged resolution")

# Symptom-layer mismatch: start-up failures (S3) by root-cause layer
s3 = Counter(r["layer"] for r in inc if r["symptom"] == "S3")
print("\n## Start-up failures (S3) by root-cause layer:", dict(s3.most_common()))
cr = [r for r in inc if "[code-review]" in r["note"]]
print(f"\n[code-review] reports: {len(cr)}")
