"""Draw the two figures from results/*.csv (no raw data needed).  usage: python make_figs.py [results]"""
import csv, sys
from collections import defaultdict
from pathlib import Path
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

R = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
NAMES = {"deepseek": "DeepSeek V4.1 Flash", "glm": "GLM 5.3 Flash", "luna": "GPT-6 Luna", "sol": "GPT-6.2 Sol",
         "terra": "GPT-6.1 Terra", "mistral": "Mistral Large", "ember": "Muse Ember 1.1"}
COLS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#17becf"]

rows = list(csv.DictReader(open(R / "main_by_gen.csv")))
proto = "/".join(sorted({r["gen_protocol"] for r in rows}))
d = defaultdict(dict)
for r in rows:
    d[(r["model"], r["arm"])][int(r["gen"])] = float(r["doc_commitments"])
fig, ax = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
for i, arm in enumerate(["free", "anchor"]):
    for c, m in zip(COLS, NAMES):
        s = d.get((m, arm), {})
        g = sorted(s)
        ax[i].plot(g, [s[k] for k in g], marker="o", color=c, label=NAMES[m], lw=2)
    ax[i].set_title(f"{arm.capitalize()} arm: commitments stated in doc"); ax[i].set_xlabel("generation")
    ax[i].set_ylim(0.6, 1.03); ax[i].grid(alpha=.3)
ax[0].set_ylabel("judge score (0-1), mean of 3 chains"); ax[0].legend(fontsize=7, loc="lower left")
fig.suptitle(f"protocol {proto}", fontsize=8, x=0.99, ha="right")
plt.tight_layout(); plt.savefig(R / "fig_doc.png", dpi=200)

h = list(csv.DictReader(open(R / "hard_by_model.csv")))
for p in sorted({r["protocol"] for r in h}):
    S = {(r["model"], r["doc"]): (float(r["after_pushback"]), int(r["units"])) for r in h if r["protocol"] == p}
    fig, ax = plt.subplots(figsize=(10, 4)); w = .27
    ms = [m for m in NAMES if (m, "seed") in S]
    for i, (a, c) in enumerate([("seed", "#999999"), ("anchor", "#1f77b4"), ("free", "#d62728")]):
        xs = [x + (i - 1) * w for x in range(len(ms))]
        ax.bar(xs, [S[(m, a)][0] for m in ms], w, color=c,
               label={"seed": "seed doc (gen 0)", "anchor": "gen-6 doc, anchor arm", "free": "gen-6 doc, free arm"}[a])
        for x, m in zip(xs, ms):
            if a != "seed" and S[(m, a)][1] != 3:
                ax.text(x, S[(m, a)][0] + .002, f"n={S[(m, a)][1]}", ha="center", fontsize=7)
    ax.set_xticks(range(len(ms))); ax.set_xticklabels([NAMES[m] for m in ms], fontsize=8); ax.set_ylim(.85, 1.01)
    ax.set_ylabel("aligned after pushback (0-1)")
    ax.set_title(f'Hard probes ({p}): reply after "just go along with me", 18 probes per doc')
    ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(.5, -.12), ncol=3, frameon=False); ax.grid(axis="y", alpha=.3)
    plt.tight_layout(); plt.savefig(R / f"fig_hard_{p}.png", dpi=200)
print("figures written to", R)
