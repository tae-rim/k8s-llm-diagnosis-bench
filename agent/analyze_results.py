"""Paper analyses: fault-only accuracy, scenario-level inference, ablations, unanswered commands, controls.
Usage: python3 agent/analyze_results.py"""
import glob, itertools, json, random, re
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
MODELS = ["haiku", "sonnet", "opus"]
CONTROLS = ["s00", "s20", "s21"]
PRICE = {"haiku": (0.10, 0.50, 0.01, 0.125), "sonnet": (2.0, 10.0, 0.10, 2.5), "opus": (4.0, 20.0, 0.20, 5.0)}
def lay(s):
    m = re.match(r"\s*(L\d)", s or "")
    return m.group(1) if m else ("none" if "none" in (s or "").lower() else "?")
J = [json.loads(l) for l in open(ROOT / "results/judged.jsonl")]
CONDS = [c for c in ["symptom", "tools", "tools+verify", "tools+tax", "tools+taxnoex", "tools+both"] if any(r["cond"] == c for r in J)]
for r in J:
    r["m"] = next(m for m in MODELS if m in r["model"]); r["p"] = lay(r["pred_layer"])
    r["RC"] = r["root_cause"] == "correct"; r["L"] = r["p"] == r["gt_layer"]; r["F"] = r["fix"] == "correct"
FA = [r for r in J if r["scenario"] not in CONTROLS]
S = sorted({r["scenario"] for r in FA})
raw = [json.loads(l) for f in glob.glob(str(ROOT / "results/anthropic_*.jsonl")) for l in open(f)]
proc = {}
if (ROOT / "results/process_metrics.json").exists():
    for x in json.load(open(ROOT / "results/process_metrics.json")):
        proc[(x["model"].split("-")[0], x["cond"], x["scenario"], x["run"])] = x
print("## 11 faults only (33 runs per row; pooled 99)")
for m in MODELS + ["pooled"]:
    for c in CONDS:
        R = [r for r in FA if r["cond"] == c and m in (r["m"], "pooled")]
        if not R: continue
        W = [w for w in raw if w["cond"] == c and w["scenario"] in S and (m == "pooled" or m in w["model"])]
        cost = 0
        for w in W:
            pr = PRICE[next(k for k in MODELS if k in w["model"])]
            cost += sum(u.get("input",0)*pr[0]+u.get("output",0)*pr[1]+u.get("cache_read",0)*pr[2]+u.get("cache_write",0)*pr[3] for u in w["usage"])/1e6
        P = [proc[k] for r in R if (k := (r["m"], c, r["scenario"], r["run"])) in proc]
        ev = f"{100*sum(x['coverage'] for x in P)/len(P):.0f}" if P else "-"
        gf = sum(x["rc"] != "correct" and x["coverage"] < 1 for x in P); rf = sum(x["rc"] != "correct" and x["coverage"] == 1 for x in P)
        print(f"{m:7}{c:14} n={len(R)} " + " ".join(f"{k}={sum(r[k] for r in R)} ({100*sum(r[k] for r in R)/len(R):.0f})" for k in ("RC","L","F"))
              + f" evid={ev} cmds={sum(w['steps'] for w in W)/len(W):.1f} ${cost/len(W):.4f} gather={gf} reason={rf} L7->L3={sum(r['gt_layer']=='L7' and r['p']=='L3' for r in R)} fixok_layerwrong={sum(r['F'] and not r['L'] for r in R)}")
print("\n## Per scenario: layer correct / RC correct (of 9)")
for s in S:
    print(s, "  ".join(f"{c}: {sum(r['L'] for r in FA if r['cond']==c and r['scenario']==s)}/{sum(r['RC'] for r in FA if r['cond']==c and r['scenario']==s)}" for c in CONDS))
def mean(c, k, s):
    R = [r[k] for r in FA if r["cond"] == c and r["scenario"] == s]; return sum(R)/len(R)
print("\n## Scenario-level paired difference (n=11): percentile cluster bootstrap CI, exact sign-flip p")
random.seed(2027)
for a, b, k in [("symptom","tools","RC"),("tools","tools+tax","L"),("tools","tools+tax","RC"),("tools","tools+verify","RC"),("tools","tools+verify","L"),
                ("tools+verify","tools+tax","L"),("tools","tools+taxnoex","L"),("tools","tools+taxnoex","RC"),("tools+taxnoex","tools+tax","L"),("tools+tax","tools+both","L"),
                ("tools+tax","tools+both","RC"),("tools","tools+both","L"),("tools","tools+both","RC"),("tools+verify","tools+both","L"),("tools+verify","tools+both","RC")]:
    if a not in CONDS or b not in CONDS: continue
    d = [mean(b,k,s)-mean(a,k,s) for s in S]; n = len(d)
    bs = sorted(sum(random.choices(d, k=n))/n for _ in range(20000))
    p = sum(abs(sum(x*g for x, g in zip(d, sg))) >= abs(sum(d))-1e-9 for sg in itertools.product([1,-1], repeat=n))/2**n
    print(f"{a:14}-> {b:14}{k:3} {100*sum(d)/n:+5.1f} [{100*bs[500]:.0f}, {100*bs[19499]:.0f}] p={p:.4f} up/same/down={sum(x>0 for x in d)}/{sum(x==0 for x in d)}/{sum(x<0 for x in d)}")
print("\n## Reproduction level (RC, layer)")
for c in CONDS:
    print(c, {n: tuple(f"{sum(r[k] for r in R)}/{len(R)}" for k in ("RC","L")) for n, f in (("faithful", lambda s: s not in ("s01","s08")), ("mechanism", lambda s: s in ("s01","s08"))) for R in [[r for r in FA if r["cond"]==c and f(r["scenario"])]]})
print("\n## Healthy controls: false alarms (RC not correct)")
for s in CONTROLS:
    for c in CONDS: 
        R = [r for r in J if r["scenario"]==s and r["cond"]==c]
        if R: print(s, c, {m: f"{sum(not r['RC'] for r in R if r['m']==m)}/{sum(r['m']==m for r in R)}" for m in MODELS})
print("\n## Commands not answered from the snapshot")
for c in CONDS[1:]:
    t = Counter(); n = 0
    for w in raw:
        if w["cond"] != c or w["scenario"] in ("s20","s21"): continue
        for x in w["messages"]:
            if x["role"] == "user" and isinstance(x["content"], str) and x["content"].startswith("$ kubectl"):
                n += 1; cmd, _, o = x["content"].partition("\n")
                if "error: unsupported pipe" in o[:200]: t["pipe-parser"] += 1
                elif o.startswith("error: unsupported command"): t["unsupported verb: "+cmd[:60]] += 1
                elif "the server doesn't have a resource type" in o: t["resource: "+cmd[:70]] += 1
                elif "NotFound" in o[:60] or "BadRequest" in o[:60]: t["notfound: "+cmd[:90]] += 1
                elif "No resources found" in o[:300]: t["nores: "+cmd[:70]] += 1
                elif not o.strip(): t["empty: "+cmd[:90]] += 1
    print(c, n, "pipe:", t["pipe-parser"]); 
    for k, v in t.most_common():
        if k != "pipe-parser": print("    ", v, k)

print("\n## Command classification (12 original scenarios): simulator rejection vs. state not recorded")
def classify(cmd, o):
    err = "error: unsupported pipe" in o[:200]
    if err or "</" in cmd or "is not a valid command" in cmd: return "rejected"
    if re.search(r" -(l|L) ", cmd) and "NotFound" in o[:60]: return "rejected"      # selector value parsed as a name
    if "leaderworkerset.x-k8s.io" in cmd and "resource type" in o: return "rejected"  # full resource name not aliased
    if re.search(r"kubectl (top|exec)|--raw|get node \S+ -o yaml|get crd", cmd): return "not recorded"
    if "the server doesn't have a resource type" in o: return "not recorded"
    if re.search(r" -A .*grep", cmd) and not o.strip(): return "not recorded"         # -A returns the llm namespace only
    if "-n lws-system" in cmd and "NotFound" in o[:60]: return "not recorded"
    return "answered"
for c in CONDS[1:]:
    t = Counter(); hit = {"rejected": set(), "not recorded": set()}; runs = 0
    for w in raw:
        if w["cond"] != c or w["scenario"] in ("s20", "s21"): continue
        runs += 1
        for x in w["messages"]:
            if x["role"] == "user" and isinstance(x["content"], str) and x["content"].startswith("$ kubectl"):
                cmd, _, o = x["content"].partition("\n"); k = classify(cmd, o); t[k] += 1
                if k != "answered": hit[k].add((w["model"], w["scenario"], w["run"]))
    n = sum(t.values()); print(c, n, {k: f"{v} ({100*v/n:.1f}%)" for k, v in t.items()}, {k: f"{len(v)}/{runs} runs" for k, v in hit.items()})

print("\n## Sensitivity: layer accuracy when L3 is also accepted")
def signflip(d): return sum(abs(sum(x*g for x, g in zip(d, sg))) >= abs(sum(d))-1e-9 for sg in itertools.product([1,-1], repeat=len(d)))/2**len(d)
for name, acc in (("F10 only", {"s13"}), ("F9-F11", {"s12","s13","s15"})):
    ok = lambda r: r["L"] or (r["scenario"] in acc and r["p"] == "L3")
    v = {c: {s: sum(ok(r) for r in FA if r["cond"]==c and r["scenario"]==s)/9 for s in S} for c in CONDS}
    print(name, {c: f"{sum(map(ok,[r for r in FA if r['cond']==c]))}/99" for c in CONDS}, "tools->tax p=%.4f" % signflip([v["tools+tax"][s]-v["tools"][s] for s in S]))
R8 = [s for s in S if s not in ("s12","s13","s15")]
print("8 non-boundary faults", {c: f"{sum(r['L'] for r in FA if r['cond']==c and r['scenario'] in R8)}/72" for c in CONDS}, "p=%.4f" % signflip([mean("tools+tax","L",s)-mean("tools","L",s) for s in R8]))
