#!/usr/bin/env python3
"""Methodology diagrams for network_thresholding/thresholding-logic.md.
Writes figures/methodology_flowchart.{png,pdf} and figures/test_setup_diagram.{png,pdf}."""
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon

OUT = Path(__file__).resolve().parents[1] / "network_thresholding/figures"
mpl.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans"], "pdf.fonttype": 42})
BLUE, GREEN, RED, GOLD, GREY, INK = "#DCEBFA", "#D6F0E0", "#F9D9D6", "#FBE9B7", "#EEEEEE", "#1d1d1d"
EDGE = {BLUE: "#2B6CB0", GREEN: "#1B7F4B", RED: "#B3202F", GOLD: "#B7791F", GREY: "#777"}


class Canvas:
    def __init__(self, w, h, size):
        self.fig, self.ax = plt.subplots(figsize=size)
        self.ax.set_xlim(0, w); self.ax.set_ylim(0, h); self.ax.axis("off")

    def box(self, x, y, w, h, text, fc=BLUE, fs=13, bold=False):
        self.ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.18",
                                         fc=fc, ec=EDGE[fc], lw=2, zorder=2))
        self.ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=INK, zorder=3,
                     fontweight="bold" if bold else "normal", linespacing=1.3)

    def diamond(self, x, y, w, h, text, fs=12.5):
        self.ax.add_patch(Polygon([(x, y + h / 2), (x + w / 2, y), (x, y - h / 2), (x - w / 2, y)],
                                  fc=GOLD, ec=EDGE[GOLD], lw=2, zorder=2))
        self.ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=INK, zorder=3, linespacing=1.25, fontweight="bold")

    def arrow(self, pts, label=None, lpos=None, fs=12.5, color="#333"):
        for a, b in zip(pts[:-2], pts[1:-1]):
            self.ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=2.2, zorder=1, solid_capstyle="round")
        self.ax.annotate("", xy=pts[-1], xytext=pts[-2], arrowprops=dict(arrowstyle="-|>", color=color, lw=2.2, mutation_scale=22), zorder=1)
        if label:
            self.ax.text(*lpos, label, fontsize=fs, fontweight="bold", color=color, ha="center", va="center",
                         bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"), zorder=4)

    def save(self, name):
        self.fig.subplots_adjust(0, 0, 1, 1)
        for e in ("png", "pdf"):
            self.fig.savefig(OUT / f"{name}.{e}", dpi=200, bbox_inches="tight", pad_inches=.25, facecolor="white")
        plt.close(self.fig)


def flowchart():
    c = Canvas(11.8, 21.6, (11.5, 21.5))
    M, R, L, W = 5.0, 9.9, 1.25, 5.4          # main column, right column, left box, main box width
    DW = 4.0                                    # diamond width
    c.ax.text(5.9, 21.2, "Adaptive threshold search — one portal, one direction", ha="center", fontsize=18, fontweight="bold")
    c.box(M, 20.0, W, 1.0, "START\nChoose portal + direction\n(other direction fixed at P50)", GREY, bold=True)
    c.box(M, 18.5, W, 0.95, "Fix controls: native RTT, 0.76 % download loss,\nno upload loss; N = 5 runs per tested rate")
    c.box(M, 17.0, W, 0.95, "LAYER 1 · run the workflow ×5 at P50\n(the reference profile)")
    c.diamond(M, 15.3, DW, 1.8, "P50 majority\npass?  (≥3/5)")
    c.box(R, 15.3, 3.0, 1.3, "reference_failed\nno bracket\n(stop)", RED, bold=True)
    c.box(M, 13.2, W, 1.0, "Test the next lower profile ×5\nP25 → P20 → P10 → P5 → P1")
    c.diamond(M, 11.4, DW, 1.8, "Majority\npass?")
    c.diamond(R, 11.4, 3.0, 1.7, "Was that\nP1?", fs=12)
    c.box(R, 9.35, 3.0, 1.4, "below_tested_range\nno failing rate\nobserved (stop)", GOLD, bold=True)
    c.box(M, 9.35, W, 1.1, "Initial bracket\nF = failing profile (≤2/5)\nP = last passing profile (≥3/5)")
    c.box(M, 7.55, W, 1.0, "LAYER 2 · R = √(F × P)  (geometric midpoint)\nrun the workflow ×5 at R")
    c.diamond(M, 5.75, 3.6, 1.7, "R majority\npass?")
    c.box(L, 5.75, 2.3, 1.0, "F ← R\nfail bound rises", RED)
    c.box(R, 5.75, 3.0, 1.0, "P ← R\npass bound drops", GREEN)
    c.diamond(M, 3.75, 3.8, 1.7, "3 refinements\ndone?")
    c.box(M, 1.7, W, 1.25, "REPORT observed bracket  F → P\nwith profile labels, k/5 counts\nand fixed controls", GREEN, bold=True)
    A = c.arrow
    A([(M, 19.5), (M, 18.98)]); A([(M, 18.02), (M, 17.5)]); A([(M, 16.52), (M, 16.2)])
    A([(M + DW / 2, 15.3), (R - 1.5, 15.3)], "No", (M + 2.75, 15.62), color="#B3202F")
    A([(M, 14.4), (M, 13.7)], "Yes", (M + .45, 14.05), color="#1B7F4B")
    A([(M, 12.7), (M, 12.3)])
    A([(M + DW / 2, 11.4), (R - 1.5, 11.4)], "Pass", (M + 2.75, 11.72), color="#1B7F4B")
    A([(R, 10.55), (R, 10.05)], "Yes", (R + .5, 10.3), color="#B3202F")
    A([(R, 12.25), (R, 13.2), (M + W / 2, 13.2)], "No → next profile", (R - .4, 12.62), fs=11.5, color="#555")
    A([(M, 10.5), (M, 9.9)], "Fail (≤2/5)", (M + .95, 10.2), color="#B3202F")
    A([(M, 8.8), (M, 8.05)]); A([(M, 7.05), (M, 6.6)])
    A([(M - 1.8, 5.75), (L + 1.15, 5.75)], "Fail", (M - 2.55, 6.05), color="#B3202F")
    A([(M + 1.8, 5.75), (R - 1.5, 5.75)], "Pass", (M + 2.55, 6.05), color="#1B7F4B")
    A([(L, 5.25), (L, 4.95), (M - 1.0, 4.95), (M - 1.0, 4.22)])
    A([(R, 5.25), (R, 4.95), (M + 1.0, 4.95), (M + 1.0, 4.22)])
    A([(M, 2.9), (M, 2.33)], "Yes", (M + .45, 2.62), color="#1B7F4B")
    A([(M + 1.9, 3.75), (11.55, 3.75), (11.55, 7.55), (M + W / 2, 7.55)], "No → next R", (10.0, 4.1), fs=11.5, color="#555")
    c.ax.text(.1, .15, "N = 5 per rate · pass = ≥3/5 workflows complete · R1, R2, R3 = successive midpoints · DIKSHA used ≤3 runs (see §9)",
              fontsize=11, color="#555", ha="left")
    c.save("methodology_flowchart")


def setup():
    c = Canvas(20, 6.6, (20, 6.6))
    c.ax.text(10, 6.25, "Test setup — how one run is shaped and measured", ha="center", fontsize=19, fontweight="bold")
    y = 4.0
    c.box(2.3, y, 3.7, 2.2, "Run controller\nrun_adaptive_threshold_\nexperiment.py\n\nchooses profile\n& direction", GREY, 13, True)
    c.box(7.0, y, 3.8, 2.2, "Worker + headless browser\n(Playwright: Firefox;\nDIKSHA: Chromium)\nexecutes the portal's\nregistered workflow ×5", BLUE, 13, True)
    c.box(12.3, y, 4.6, 2.2, "Mahimahi shell\nmm-link: profile rate (↓ / ↑)\nmm-loss: ↓ 0.760459 % loss\nno mm-delay (native RTT)\nother direction = P50", GOLD, 13, True)
    c.box(17.2, y, 3.2, 2.2, "Live Internet\n→ government\nportal", GREEN, 13, True)
    for a, b in ((4.15, 5.1), (8.9, 10.0), (14.6, 15.6)):
        c.arrow([(a, y), (b, y)])
    c.box(5.6, 1.5, 6.4, 1.35, "Per run: success flag, per-step timings,\nfailure step & error, Mahimahi event logs", GREY, 12.5)
    c.box(14.2, 1.5, 6.4, 1.35, "Per profile: successes k of 5 → majority\npass / fail → choose next profile or R", GREY, 12.5)
    c.arrow([(7.0, 2.9), (7.0, 2.2)])
    c.arrow([(8.8, 1.5), (10.9, 1.5)])
    c.save("test_setup_diagram")


flowchart(); setup(); print("ok")
