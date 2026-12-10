#!/usr/bin/env python3
"""IEEE-style, slide-ready figures for the saved web threshold study.

Writes to network_thresholding/figures/:
  saved_web_threshold_refinement_funnel.{png,pdf}  zoomed bracket-narrowing ("funnel") per portal/direction
  saved_web_threshold_overview.{png,pdf}  full-ladder overview of every tested rate
"""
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
NAMES = {"myscheme": "myScheme", "agmarknet": "Agmarknet", "jjm_citizen_corner": "JJM Citizen Corner",
         "pmfby": "PMFBY", "janaushadhi": "Janaushadhi", "diksha": "DIKSHA"}
PASS, FAIL, BAND, BAR, INK = "#0072B2", "#D55E00", "#E69F00", "#C9D6E2", "#222222"  # Okabe-Ito, colour-blind safe

mpl.rcParams.update({
    "font.family": "serif", "font.serif": ["Liberation Serif", "Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix", "font.size": 16, "axes.labelsize": 17, "axes.titlesize": 19,
    "axes.linewidth": 1.2, "xtick.labelsize": 14, "ytick.labelsize": 16, "figure.facecolor": "white",
    "axes.spines.top": False, "axes.spines.right": False, "savefig.dpi": 300, "pdf.fonttype": 42})


LBL = dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=.85)


def rows(portal, direction, layer=None):
    out = [r for r in OBS if r["portal"] == portal and r["direction"] == direction and (layer is None or r["layer"] == layer)]
    return sorted(out, key=lambda r: float(r["throughput_mbps"]))


def marker(ax, x, y, r, size=620):
    ok = r["majority_outcome"] == "pass"
    ax.scatter(x, y, s=size, marker="o" if ok else "s", c=PASS if ok else FAIL, edgecolor="white", lw=2, zorder=5)
    ax.text(x, y, r["successful_runs"], color="white", ha="center", va="center", fontsize=15, fontweight="bold", zorder=6)


def funnel_panel(ax, portal, direction):
    l1, l2 = rows(portal, direction, "1"), rows(portal, direction, "2")
    fails = [r for r in l1 if r["majority_outcome"] == "fail"]
    f_row = max(fails, key=lambda r: float(r["throughput_mbps"]))
    p_row = min([r for r in l1 if r["majority_outcome"] == "pass" and float(r["throughput_mbps"]) > float(f_row["throughput_mbps"])],
                key=lambda r: float(r["throughput_mbps"]))
    F, P = float(f_row["throughput_mbps"]), float(p_row["throughput_mbps"])
    steps = [("Layer 1", None, F, P)]
    for r in sorted(l2, key=lambda r: r["profile"]):
        x = float(r["throughput_mbps"])
        F, P = (x, P) if r["majority_outcome"] == "fail" else (F, x)
        steps.append((r["profile"], r, F, P))
    F0, P0 = steps[0][2], steps[0][3]
    Ff, Pf = steps[-1][2], steps[-1][3]
    lo_x, hi_x = F0 / 1.25, P0 * 1.25
    ax.axvspan(lo_x, Ff, color=FAIL, alpha=.10, lw=0, zorder=0)       # fail-side zone
    ax.axvspan(Pf, hi_x, color=PASS, alpha=.09, lw=0, zorder=0)       # pass-side zone
    ax.axvspan(Ff, Pf, color=BAND, alpha=.55, lw=0, zorder=1)         # final bracket
    for xv, c in ((Ff, FAIL), (Pf, PASS)):
        ax.axvline(xv, color=c, lw=1.8, ls=(0, (4, 3)), zorder=1.5)
    for y, (label, r, F, P) in enumerate(steps):
        ax.plot([F, P], [y, y], color=BAR, lw=17, solid_capstyle="round", zorder=2)
        ax.plot([F, P], [y, y], color="#8aa0b4", lw=19, solid_capstyle="round", zorder=1.9)
        if r is None:
            marker(ax, F, y, f_row); marker(ax, P, y, p_row)
            ax.text(F, y - .3, f_row["profile"], ha="center", va="bottom", fontsize=13, bbox=LBL)
            ax.text(P, y - .3, p_row["profile"], ha="center", va="bottom", fontsize=13, bbox=LBL)
        else:
            x = float(r["throughput_mbps"]); marker(ax, x, y, r)
            ax.text(x, y - .3, f"{x:.3g}", ha="center", va="bottom", fontsize=13, color=INK, bbox=LBL)
    ax.set_xscale("log")
    ax.set_xlim(F0 / 1.25, P0 * 1.25)
    ax.set_ylim(len(steps) - .45, -.75)
    ax.set_yticks(range(len(steps)), [s[0] for s in steps])
    ticks = sorted({F0, P0})
    ax.set_xticks(ticks, [f"{t:.3g}" for t in ticks]); ax.minorticks_off()
    ax.grid(axis="x", color="#e6e6e6", lw=1)
    ax.set_title(f"{Ff:.3g} → {Pf:.3g} Mbps", fontsize=17, fontweight="bold", color="#8a5a00", pad=8)


def fig_funnel():
    portals = ["myscheme", "jjm_citizen_corner", "pmfby", "janaushadhi"]
    fig, axes = plt.subplots(2, 4, figsize=(20, 11.25), gridspec_kw={"hspace": .38, "wspace": .22})
    for j, p in enumerate(portals):
        for i, d in enumerate(("download", "upload")):
            ax = axes[i, j]
            funnel_panel(ax, p, d)
            if i == 0:
                ax.text(.5, 1.2, NAMES[p], transform=ax.transAxes, ha="center", fontsize=22, fontweight="bold")
            ax.set_xlabel("Shaped {} rate (Mbps, log)".format(d), fontsize=15)
            if j:
                ax.tick_params(axis="y", labelleft=True)
    for i, d in enumerate(("Download", "Upload")):
        fig.text(.008, .72 - i * .45, d + " sweep", rotation=90, fontsize=22, fontweight="bold", va="center")
    fig.suptitle("Adaptive refinement narrows the fail → pass bracket (N = 5 workflows per rate)",
                 fontsize=24, fontweight="bold", y=.995)
    fig.legend(handles=[
        Line2D([], [], marker="o", ls="", ms=17, mfc=PASS, mec="white", label="pass (≥3/5)"),
        Line2D([], [], marker="s", ls="", ms=16, mfc=FAIL, mec="white", label="fail (≤2/5)"),
        Patch(fc=BAR, ec="#8aa0b4", label="bracket after each step"),
        Patch(fc=FAIL, alpha=.2, label="fail side"),
        Patch(fc=BAND, alpha=.55, label="final bracket"),
        Patch(fc=PASS, alpha=.2, label="pass side")],
        loc="lower center", ncol=6, frameon=False, fontsize=16, bbox_to_anchor=(.5, .018), columnspacing=1.4, handletextpad=.5)
    fig.text(.5, .003, "Number in marker = successful runs of 5.  R1–R3 test the geometric midpoint √(F·P) of the current bracket; "
             "label above each point = tested rate (Mbps).  Other direction held at P50.", ha="center", fontsize=13.5, color="#444")
    fig.subplots_adjust(left=.075, right=.99, top=.86, bottom=.15)
    return fig


def fig_overview():
    order = ["myscheme", "agmarknet", "jjm_citizen_corner", "pmfby", "janaushadhi", "diksha"]
    fig, axes = plt.subplots(1, 2, figsize=(20, 9), sharey=True, gridspec_kw={"wspace": .06})
    for ax, d in zip(axes, ("download", "upload")):
        for y, p in enumerate(order):
            ax.axhline(y, color="#e4e4e4", lw=1.2, zorder=0)
            info = RNG[(p, d)]
            if p == "diksha":
                ax.text(.5, y, "UI-confounded — no network bound", transform=ax.get_yaxis_transform(), ha="center",
                        va="center", fontsize=16, style="italic", color="#555",
                        bbox=dict(boxstyle="round,pad=.4", fc="#f2f2f2", ec="#888", ls="--"))
                continue
            if info["highest_tested_fail_mbps"]:
                ax.fill_betweenx([y - .38, y + .38], float(info["highest_tested_fail_mbps"]),
                                 float(info["lowest_tested_pass_mbps"]), color=BAND, alpha=.9, lw=0, zorder=1)
            l1, prev = [r for r in rows(p, d) if r["layer"] == "1"], None
            for r in l1:
                x = float(r["throughput_mbps"])
                close = prev is not None and x / prev < 1.2      # P5/P10 upload are ~9 % apart: stagger them
                dy = .17 if close else (-.17 if (r is not l1[-1] and float(l1[l1.index(r) + 1]["throughput_mbps"]) / x < 1.2) else 0)
                marker(ax, x, y + dy, r, size=520)
                if dy:   # staggered pair: label beside the marker
                    ax.text(x * (0.80 if dy < 0 else 1.25), y + dy, r["profile"], ha="right" if dy < 0 else "left",
                            va="center", fontsize=12, bbox=LBL)
                else:
                    ax.text(x, y - .3, r["profile"], ha="center", va="bottom", fontsize=12, bbox=LBL)
                prev = x
            if not info["highest_tested_fail_mbps"]:
                ax.text(float(info["lowest_tested_pass_mbps"]) * 1.2, y + .3, "no failure observed down to P1",
                        ha="left", va="top", fontsize=13, color="#8a5a00", style="italic")
        ax.set_xscale("log"); ax.set_ylim(len(order) - .4, -.6)
        ax.set_yticks(range(len(order)), [NAMES[p] for p in order])
        ax.set_xlabel(f"Shaped {d} rate (Mbps, log scale)")
        ax.set_title(d.capitalize(), fontweight="bold", loc="left")
        ax.grid(axis="x", color="#e6e6e6")
        ax.set_xlim((0.1, 60) if d == "download" else (0.014, 12))
    fig.suptitle("Layer-1 coarse scan and final bracket per portal", fontsize=24, fontweight="bold", x=.01, ha="left")
    fig.legend(handles=[
        Line2D([], [], marker="o", ls="", ms=16, mfc=PASS, mec="white", label="majority pass (≥3/5)"),
        Line2D([], [], marker="s", ls="", ms=15, mfc=FAIL, mec="white", label="majority fail (≤2/5)"),
        Patch(fc=BAND, label="final fail → pass bracket (after R1–R3)")],
        loc="lower center", ncol=3, frameon=False, fontsize=16, bbox_to_anchor=(.5, .01))
    fig.subplots_adjust(left=.11, right=.99, top=.88, bottom=.17)
    return fig


for name, fn in (("saved_web_threshold_refinement_funnel", fig_funnel), ("saved_web_threshold_overview", fig_overview)):
    f = fn()
    for ext in ("png", "pdf"):
        f.savefig(ROOT / f"figures/{name}.{ext}")
    plt.close(f)
print("ok")
