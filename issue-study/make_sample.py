"""Build the candidate pool and a stratified random sample (Plan A).

Plan A scope: llm-d, production-stack, vLLM (K8s-related issues), LWS, GPU Operator.
  - candidate = failure-like (bug label or failure keyword in title)
                AND LLM-related (skipped for GPU Operator, an infra layer)
  - sample    = proportional stratified sampling over (repo x status),
                LWS fully included (small population)

Output:
  data/candidates.jsonl
  data/sample.jsonl
"""

import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

SEED = 42
TARGET = 250

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"

REPOS = {
    "llm-d__llm-d": {"llm_filter": True},
    "vllm-project__production-stack": {"llm_filter": True},
    "vllm-project__vllm__k8s": {"llm_filter": True},
    "kubernetes-sigs__lws": {"llm_filter": True, "census": True},
    "NVIDIA__gpu-operator": {"llm_filter": False},
}

LLM_RE = re.compile(
    r"\b(llm|vllm|sglang|tgi|text-generation|huggingface|hugging face|llama|qwen|"
    r"mistral|deepseek|gpt|tensorrt|triton|kv.?cache|openai|token)\b", re.I)
FAIL_RE = re.compile(
    r"\b(error|fail|crash|oom|hang|stuck|timeout|not work|broken|exception|panic|"
    r"restart|pending|unable|cannot|can't)\b", re.I)


def status(r):
    """GitHub-reported status only; actual resolution is judged manually later."""
    if r["state"] == "open":
        return "open"
    return "completed" if r["state_reason"] == "completed" else "not_planned"


def is_candidate(r, llm_filter):
    failure = any("bug" in l.lower() for l in r["labels"]) or FAIL_RE.search(r["title"])
    llm = (not llm_filter) or LLM_RE.search(r["title"] + " " + r["body"][:3000])
    return bool(failure and llm)


def main():
    pool = []
    for name, cfg in REPOS.items():
        for line in open(RAW / f"{name}.jsonl"):
            r = json.loads(line)
            if is_candidate(r, cfg["llm_filter"]):
                r["source"] = name
                r["gh_status"] = status(r)
                r["id"] = f"{name}#{r['number']}"
                pool.append(r)

    census = [r for r in pool if REPOS[r["source"]].get("census")]
    rest = [r for r in pool if not REPOS[r["source"]].get("census")]

    strata = defaultdict(list)
    for r in rest:
        strata[(r["source"], r["gh_status"])].append(r)

    rate = (TARGET - len(census)) / len(rest)
    rng = random.Random(SEED)
    sample = list(census)
    for key in sorted(strata):
        items = sorted(strata[key], key=lambda r: r["number"])
        k = min(len(items), max(1, round(len(items) * rate)))
        sample += rng.sample(items, k)

    sample.sort(key=lambda r: (r["source"], r["number"]))

    with open(ROOT / "data" / "candidates.jsonl", "w") as f:
        for r in pool:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(ROOT / "data" / "sample.jsonl", "w") as f:
        for r in sample:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    pc = Counter((r["source"], r["gh_status"]) for r in pool)
    sc = Counter((r["source"], r["gh_status"]) for r in sample)
    print(f"sampling rate (non-census): {rate:.3f}, seed={SEED}")
    print(f"{'source':34} {'status':12} {'pool':>5} {'sample':>6}")
    for key in sorted(pc):
        print(f"{key[0]:34} {key[1]:12} {pc[key]:>5} {sc[key]:>6}")
    print(f"{'TOTAL':47} {len(pool):>5} {len(sample):>6}")


if __name__ == "__main__":
    main()
