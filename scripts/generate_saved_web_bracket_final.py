#!/usr/bin/env python3
"""Final slide-ready version of the ORIGINAL bracket figure (same design, larger text,
R1-R3 rates + outcomes written out). Output: figures/saved_web_threshold_brackets_final.{png,pdf}.
Does not touch the original saved_web_threshold_brackets.* files."""
import csv
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1] / "network_thresholding"
OBS = list(csv.DictReader(open(ROOT / "data/saved_web_profile_observations.csv")))
RNG = {(r["portal"], r["direction"]): r for r in csv.DictReader(open(ROOT / "data/saved_web_threshold_ranges.csv"))}
PORTALS = [("myscheme", "myScheme", "#D55E00"), ("agmarknet", "Agmarknet", "#0072B2"), ("jjm_citizen_corner", "JJM", "#CC79A7"),
           ("pmfby", "PMFBY", "#56B4E9"), ("janaushadhi", "Janaushadhi", "#009E73"), ("diksha", "DIKSHA", "#999999")]
OKG, OKR = "#0B6B3A", "#B3202F"
mpl.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans"], "font.size": 15,
                     "axes.titlesize": 22, "axes.labelsize": 18, "xtick.labelsize": 15, "ytick.labelsize": 18,
                     "axes.spines.top": False, "axes.spines.right": False})
LBL = dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=.9)
fig, axes = plt.subplots(1, 2, figsize=(24, 13.5), sharey=True, gridspec_kw={"wspace": .04})
for ax, d in zip(axes, ("download", "upload")):
    for y, (pid, name, col) in enumerate(PORTALS):
        info = RNG[(pid, d)]
        if pid == "diksha":
            ax.text(.97, y, "UI-confounded; no network boundary", transform=ax.get_yaxis_transform(), ha="right",
                    va="center", fontsize=17, color="#D08A00", fontweight="bold")
            continue
        lo = float(info["highest_tested_fail_mbps"]) if info["highest_tested_fail_mbps"] else None
        hi = float(info["lowest_tested_pass_mbps"])
        bl = y + .36
        if lo is None:
            ax.scatter(hi, y, marker="<", s=420, c=col, edgecolor="k", lw=1, zorder=4)
            ax.annotate(f"no failure down to P1 ({info['pass_successful_runs']}/5 pass)", (hi, y), xytext=(16, 0), textcoords="offset points",
                        fontsize=15, va="center", color="#444", bbox=LBL)
            continue
        ax.fill_betweenx([bl - .09, bl + .09], 0, lo, color="#f4c7c3", alpha=.7, lw=0, zorder=0)   # failing-side band
        ax.plot([lo, hi], [bl, bl], color=col, lw=9, solid_capstyle="butt", zorder=2)
        ax.scatter(lo, bl, marker="x", s=330, c=OKR, lw=4, zorder=4)
        ax.scatter(hi, bl, marker="o", s=330, c=col, edgecolor="k", lw=1.2, zorder=4)
        ax.annotate(f"bracket  {lo:.3g} → {hi:.3g} Mbps", (hi, bl), xytext=(16, 0), textcoords="offset points",
                    fontsize=15, va="center", fontweight="bold", bbox=LBL, zorder=3)
        rs = sorted([r for r in OBS if r["portal"] == pid and r["direction"] == d and r["layer"] == "2"], key=lambda r: r["profile"])
        for k, r in enumerate(rs):
            x, ok = float(r["throughput_mbps"]), r["majority_outcome"] == "pass"
            ly = y - .38 + k * .22
            ax.scatter(x, ly, marker="^" if ok else "X", s=300, c=OKG if ok else OKR, edgecolor="k", lw=.8, zorder=4)
            ax.annotate(f"{r['profile']}  {x:.4g} Mbps  {'PASS' if ok else 'FAIL'} {r['successful_runs']}/5", (x, ly),
                        xytext=(16, 0), textcoords="offset points", fontsize=15, va="center",
                        color=OKG if ok else OKR, fontweight="bold", bbox=LBL, zorder=3)
    ax.set_yticks(range(len(PORTALS)), [n for _, n, _ in PORTALS]); ax.set_ylim(len(PORTALS) - .45, -.65)
    ax.set_xlim(0, 6.3 if d == "download" else 0.36)
    ax.set_title(d.capitalize(), pad=12); ax.set_xlabel(f"{d.capitalize()} throughput (Mbps, linear scale)")
    ax.grid(axis="x", color="#dddddd")
axes[0].set_ylabel("Portal", labelpad=10)
fig.suptitle("Per-Portal Threshold Bounds and R1–R3 Refinement Outcomes", fontsize=28, fontweight="bold", y=.985)
fig.legend(handles=[Patch(fc="#f4c7c3", label="observed failing-side band (up to fail bound)"),
                    Line2D([], [], marker="X", ls="", ms=15, mfc=OKR, mec="k", label="R failed (majority ≤2/5)"),
                    Line2D([], [], marker="^", ls="", ms=15, mfc=OKG, mec="k", label="R passed (majority ≥3/5)"),
                    Line2D([], [], marker="x", ls="", ms=14, mec=OKR, mew=3.5, label="fail bound"),
                    Line2D([], [], marker="o", ls="", ms=14, mfc="#888", mec="k", label="pass bound")],
           loc="lower center", ncol=5, frameon=False, fontsize=16, bbox_to_anchor=(.5, .045))
fig.text(.5, .012, "Labels give each refinement rate, outcome and successful/completed runs (N=5). R1–R3 are listed in iteration order, not value order. "
         "Outcomes are discrete and may be non-monotonic. DIKSHA UI failures excluded.", ha="center", fontsize=14, color="#444")
fig.subplots_adjust(left=.09, right=.99, top=.92, bottom=.16)
for ext in ("png", "pdf"):
    fig.savefig(ROOT / f"figures/saved_web_threshold_brackets_final.{ext}", dpi=220)
print("ok")
