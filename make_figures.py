"""Paper figures (IEEE column width ~3.5in). Output: figures/*.pdf|png"""
import json, glob, re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).parent; OUT = ROOT / "figures"; OUT.mkdir(exist_ok=True)
J = [json.loads(l) for l in open(ROOT / "results/judged.jsonl")]
MODELS = [("anthropic:claude-haiku-5-5", "Haiku 5.5"), ("anthropic:claude-sonnet-5-5", "Sonnet 5.5"),
          ("anthropic:claude-opus-5-5", "Opus 5.5")]
CONDS = [("symptom", "Symptom only"), ("tools", "Tools"), ("tools+tax", "Tools + taxonomy")]
COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]          # validated categorical slots 1-3 (light)
HATCH = ["", "//", ".."]                             # secondary encoding for print / CVD
INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.linewidth": 0.6, "hatch.linewidth": 0.5,
                     "hatch.color": "white", "pdf.fonttype": 42})

def lay(s):
    m = re.match(r"\s*(L\d)", s or ""); return m.group(1) if m else ("none" if "none" in (s or "").lower() else "?")

def acc(model, cond, key):
    R = [r for r in J if r["model"] == model and r["cond"] == cond]
    if key == "rc": return 100 * sum(r["root_cause"] == "correct" for r in R) / len(R)
    return 100 * sum(lay(r["pred_layer"]) == r["gt_layer"] for r in R) / len(R)

# ---- Fig. 2/3: grouped bars (one per metric; same layout) ----
for key, ylabel, fname in [("rc", "Root cause correct (%)", "fig_rc_accuracy"),
                           ("layer", "Root-cause layer correct (%)", "fig_layer_accuracy")]:
    fig, ax = plt.subplots(figsize=(3.5, 2.0))
    x = np.arange(len(MODELS)); w = 0.26
    for i, (c, cl) in enumerate(CONDS):
        vals = [acc(m, c, key) for m, _ in MODELS]
        bars = ax.bar(x + (i - 1) * w, vals, w - 0.02, color=COLORS[i], hatch=HATCH[i], label=cl,
                      edgecolor=SURF, linewidth=0.8, zorder=3)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}", ha="center", va="bottom", fontsize=6.5, color=INK)
    ax.set_xticks(x, [n for _, n in MODELS]); ax.set_ylim(0, 112); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel(ylabel); ax.grid(axis="y", color=GRID, linewidth=0.5, zorder=0)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    ax.legend(ncol=3, frameon=False, fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, 1.2), handlelength=1.4)
    fig.tight_layout(pad=0.3)
    for ext in ("pdf", "png"): fig.savefig(OUT / f"{fname}.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)

# ---- Fig. 4: layer confusion, pooled over models; small multiples with a shared scale ----
LAY = ["L2", "L3", "L4", "L5", "L7"]
fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.15), sharey=True)
for ax, (c, cl) in zip(axes, CONDS[1:]):
    M = np.zeros((len(LAY), len(LAY)))
    for r in J:
        if r["cond"] == c and r["gt_layer"] in LAY and lay(r["pred_layer"]) in LAY:
            M[LAY.index(r["gt_layer"]), LAY.index(lay(r["pred_layer"]))] += 1
    M = 100 * M / M.sum(axis=1, keepdims=True)
    ax.imshow(M, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#f4f8fd", "#86b6ef", "#256abf", "#0d366b"]),
              vmin=0, vmax=100)
    for i in range(len(LAY)):
        for j in range(len(LAY)):
            if M[i, j] >= 1:
                ax.text(j, i, f"{M[i,j]:.0f}", ha="center", va="center", fontsize=6.5,
                        color="white" if M[i, j] > 55 else INK)
    ax.set_xticks(range(len(LAY)), LAY); ax.set_yticks(range(len(LAY)), LAY)
    ax.set_title(cl, fontsize=7.5, color=INK); ax.set_xlabel("Predicted layer")
    ax.tick_params(length=0)
    for s in ax.spines.values(): s.set_visible(False)
axes[0].set_ylabel("True layer")
fig.tight_layout(pad=0.3)
for ext in ("pdf", "png"): fig.savefig(OUT / f"fig_layer_confusion.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.03)
print("ok")

# ---- Fig. A: K8s LLM-serving stack and root-cause layers ----
from matplotlib.patches import FancyBboxPatch
fig, ax = plt.subplots(figsize=(3.5, 2.7))
ax.set_xlim(0, 100); ax.set_ylim(0, 80); ax.axis("off")
ACC, NEU = "#2a78d6", "#f4f3f0"
def layer_box(y, h, code, name, ex, sc, rep):
    ax.add_patch(FancyBboxPatch((12, y), 76, h, boxstyle="round,pad=0,rounding_size=1.2",
                                fc=NEU if rep else "white", ec=INK2 if rep else "#c3c2b7", lw=0.6,
                                ls="-" if rep else (0, (3, 2)), zorder=1))
    ax.text(14.5, y + h - 2.7, f"{code}  {name}", fontsize=6.6, color=INK if rep else INK2, va="center", weight="bold")
    if ex:
        ax.text(14.5, y + h - 6.2, ex, fontsize=5.8, color=INK2, va="center")
    ax.text(86, y + h - 2.7, sc, fontsize=6.2, color=ACC if rep else INK2, ha="right", va="center", weight="bold")
layer_box(70, 9, "L5", "Serving control plane", "router, discovery, metrics, autoscaler", "F8", True)
layer_box(59, 9, "L4", "Workload orchestration", "Deployment, LWS, scheduler, rollout", "F6, F7", True)
layer_box(48, 9, "L3", "Deployment configuration", "Helm values, manifests, secrets, PVC", "F3–F5", True)
layer_box(19, 27, "L2", "Container image", "", "F1, F2", True)
layer_box(9.5, 8, "L6", "Distributed communication", "NCCL, RDMA, Ray (not reproduced)", "", False)
layer_box(0, 8, "L1", "GPU infrastructure", "driver, toolkit, device plugin (not reproduced)", "", False)
# engine inside the image box; the boundary is its interface with the K8s pod lifecycle
ax.add_patch(FancyBboxPatch((17, 21), 66, 17, boxstyle="round,pad=0,rounding_size=1.0", fc="white", ec=ACC, lw=1.1, zorder=2))
ax.text(19.5, 34.8, "L7  Inference engine (vLLM)", fontsize=6.6, color=INK, va="center", weight="bold")
ax.text(81, 34.8, "F9–F11", fontsize=6.2, color=ACC, ha="right", va="center", weight="bold")
ax.text(19.5, 30.6, "internal: engine logic bugs", fontsize=5.8, color=INK2, va="center")
ax.text(19.5, 27.0, "boundary: conflicts with the K8s pod lifecycle", fontsize=5.8, color=ACC, va="center")
ax.text(19.5, 23.6, "(probes, SIGTERM, /dev/shm, injected env vars)", fontsize=5.8, color=ACC, va="center")
ax.annotate("", xy=(6, 1), xytext=(6, 79), arrowprops=dict(arrowstyle="->", color=INK2, lw=0.8))
ax.text(3.2, 40, "request path", rotation=90, fontsize=6, color=INK2, va="center", ha="center")
fig.tight_layout(pad=0.1)
for ext in ("pdf", "png"): fig.savefig(OUT / f"fig_stack.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.02)
plt.close(fig)

# ---- Fig. B: per-scenario heatmap (correct runs out of 3) ----
ID = {"s01": "F1", "s03": "F2", "s04": "F3", "s05": "F4", "s07": "F5", "s08": "F6", "s09": "F7",
      "s11": "F8", "s12": "F9", "s13": "F10", "s15": "F11", "s00": "C0"}
order = ["s01", "s03", "s04", "s05", "s07", "s08", "s09", "s11", "s12", "s13", "s15", "s00"]
cols = [(m, c) for m, _ in MODELS for c, _ in CONDS]
H = np.array([[sum(r["root_cause"] == "correct" for r in J if r["model"] == m and r["cond"] == c and r["scenario"] == s)
               for m, c in cols] for s in order])
fig, ax = plt.subplots(figsize=(3.5, 2.45))
cmap = matplotlib.colors.ListedColormap(["#f4f8fd", "#9ec5f4", "#5598e7", "#184f95"])
ax.imshow(H, cmap=cmap, vmin=-0.5, vmax=3.5, aspect="auto")
for i in range(H.shape[0]):
    for j in range(H.shape[1]):
        ax.text(j, i, str(H[i, j]), ha="center", va="center", fontsize=6.2, color="white" if H[i, j] >= 2 else INK)
ax.set_yticks(range(len(order)), [ID[s] for s in order])
ax.set_xticks(range(len(cols)), ["Sym", "Tools", "+Tax"] * 3, fontsize=6)
for k, (_, mn) in enumerate(MODELS):
    ax.text(3 * k + 1, -1.15, mn, ha="center", va="bottom", fontsize=6.8, color=INK)
for x in (2.5, 5.5):
    ax.axvline(x, color="white", lw=2.5)
ax.tick_params(length=0)
for s in ax.spines.values(): s.set_visible(False)
fig.tight_layout(pad=0.2)
for ext in ("pdf", "png"): fig.savefig(OUT / f"fig_scenario_heatmap.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.03)
print("ok2")
