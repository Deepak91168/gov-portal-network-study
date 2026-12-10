"""Generate report-ready, direction-separated figures for a mobile study."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("P50", "P25", "P20", "P10", "P5", "P1", "R1", "R2", "R3")
APP_NAMES = {"damini": "Damini", "mausam": "Mausam"}


def configure_plots() -> None:
    plt.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 300,
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.labelsize": 9,
        "legend.fontsize": 8,
        "axes.grid": True,
        "grid.alpha": 0.22,
        "figure.facecolor": "white",
    })


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Required mobile analysis file is missing: {path}")
    return json.loads(path.read_text())


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0]) if rows else []
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def profile_rank(profile: str) -> int:
    try:
        return PROFILES.index(profile)
    except ValueError:
        return len(PROFILES)


def plot_overview_success(rows: list[dict], output: Path) -> Path:
    coarse_profiles = PROFILES[:6]
    keys = list(dict.fromkeys((row["app"], row["direction"]) for row in rows))
    matrix = np.full((len(keys), len(coarse_profiles)), np.nan)
    lookup = {(r["app"], r["direction"], r["profile"]): r for r in rows}
    for y, key in enumerate(keys):
        for x, profile in enumerate(coarse_profiles):
            row = lookup.get((*key, profile))
            if row is not None:
                matrix[y, x] = 100 if row["completed"] else 0
    fig, axis = plt.subplots(figsize=(7.8, max(3.5, len(keys) * 0.65)))
    cmap = matplotlib.colormaps.get_cmap("RdYlGn").copy()
    cmap.set_bad("#E3E6E8")
    image = axis.imshow(matrix, aspect="auto", vmin=0, vmax=100, cmap=cmap)
    axis.set_xticks(range(len(coarse_profiles)), coarse_profiles)
    axis.set_yticks(range(len(keys)), [
        f"{APP_NAMES.get(app, app.title())} — {direction.title()}" for app, direction in keys
    ])
    for y in range(len(keys)):
        for x in range(len(coarse_profiles)):
            value = matrix[y, x]
            axis.text(x, y, "NT" if np.isnan(value) else ("Pass" if value else "Fail"),
                      ha="center", va="center", fontsize=8,
                      color="#555555" if np.isnan(value) else "black")
    axis.set_xlabel("Throughput profile (best to worst)")
    axis.set_title("Mobile workflow completion across tested profiles\nN=1; NT = not tested after adaptive stop")
    fig.colorbar(image, ax=axis, label="Workflow success rate (%)", pad=0.02)
    fig.tight_layout()
    path = output / "01_coarse_profile_success_heatmap.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_overview_p50(rows: list[dict], output: Path) -> Path:
    selected = [row for row in rows if row["profile"] == "P50"]
    labels = [f"{APP_NAMES.get(r['app'], r['app'].title())}\n{r['direction'].title()}" for r in selected]
    values = [(r["completion_duration_ms"] or 0) / 1000 for r in selected]
    fig, axis = plt.subplots(figsize=(7.6, 4.6))
    bars = axis.bar(range(len(selected)), values,
                    color=["#2A9D8F" if r["completed"] else "#D1495B" for r in selected])
    for index, (bar, row, value) in enumerate(zip(bars, selected, values)):
        if row["completed"]:
            axis.text(index, value, f"{value:.2f}s", ha="center", va="bottom", fontsize=8)
        else:
            bar.set_height(0)
            axis.scatter(index, 0.12, marker="x", color="#D1495B", s=60, linewidth=2)
            axis.text(index, 0.22, "Fail", ha="center", va="bottom", fontsize=8,
                      color="#A62C3B", fontweight="bold")
    axis.set_xticks(range(len(labels)), labels)
    axis.set_ylabel("Successful workflow completion time (s)")
    axis.set_title("Mobile P50 workflow outcome and completion time")
    axis.grid(axis="x", visible=False)
    fig.tight_layout()
    path = output / "02_p50_total_flow_runtime.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_overview_bounds(bounds: list[dict], output: Path) -> Path:
    fig, axis = plt.subplots(figsize=(8.2, max(3.8, len(bounds) * 0.7)))
    labels = [
        f"{APP_NAMES.get(r['app'], r['app'].title())} — {r['direction'].title()}" for r in bounds
    ]
    for index, row in enumerate(bounds):
        failure = row.get("failure_throughput_mbps")
        success = row.get("success_throughput_mbps")
        if failure is not None and success is not None:
            axis.hlines(index, min(failure, success), max(failure, success),
                        color="#E9C46A", linewidth=5)
        if failure is not None:
            axis.scatter(failure, index, marker="x", color="#D1495B", s=60, linewidth=2)
        if success is not None:
            axis.scatter(success, index, marker="o", color="#2A9D8F", s=50)
        anchor = success if success is not None else failure
        if anchor is not None:
            axis.annotate(row["status"].replace("_", " "), (anchor, index),
                          xytext=(7, 5), textcoords="offset points", fontsize=8)
    axis.set_xscale("log")
    axis.set_yticks(range(len(labels)), labels)
    axis.invert_yaxis()
    axis.set_xlabel("Shaped throughput (Mbps, log scale)")
    axis.set_title("Mobile observed threshold bounds\n× failure-side bound; ● success-side bound")
    axis.grid(axis="y", visible=False)
    fig.tight_layout()
    path = output / "03_observed_threshold_brackets.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_flow_time(rows: list[dict], app: str, direction: str, output: Path) -> Path:
    selected = sorted(
        [row for row in rows if row["app"] == app and row["direction"] == direction],
        key=lambda row: profile_rank(row["profile"]),
    )
    values = [row["elapsed_ms"] / 1000 for row in selected]
    fig, axis = plt.subplots(figsize=(7.2, 4.4))
    bars = axis.bar(range(len(selected)), values,
                    color=["#2A9D8F" if row["completed"] else "#D1495B" for row in selected])
    for index, (bar, row, value) in enumerate(zip(bars, selected, values)):
        axis.text(index, value, f"{value:.1f}s", ha="center", va="bottom", fontsize=8)
        if not row["completed"]:
            bar.set_hatch("//")
            axis.text(index, value * 0.5, "FAIL", ha="center", va="center",
                      color="white", fontweight="bold", fontsize=8)
    axis.set_xticks(range(len(selected)), [row["profile"] for row in selected])
    axis.set_xlabel(f"{direction.title()} throughput profile")
    axis.set_ylabel("Workflow elapsed time (s)")
    axis.set_title(f"{APP_NAMES.get(app, app.title())} — {direction.title()} workflow time\nHatched bars are failed attempts, not completion times")
    axis.grid(axis="x", visible=False)
    fig.tight_layout()
    path = output / "01_workflow_time_by_profile.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_step_timing(step_rows: list[dict], app: str, direction: str, output: Path) -> Path:
    selected = [row for row in step_rows if row["app"] == app and row["direction"] == direction]
    profiles = sorted(dict.fromkeys(row["profile"] for row in selected), key=profile_rank)
    steps = list(dict.fromkeys(row["step"] for row in selected))
    lookup = {(row["profile"], row["step"]): row for row in selected}
    fig, axis = plt.subplots(figsize=(max(7.2, len(steps) * 1.35), 4.8))
    x = np.arange(len(steps))
    colors = plt.cm.viridis(np.linspace(0.12, 0.88, max(1, len(profiles))))
    for color, profile in zip(colors, profiles):
        values = []
        for step in steps:
            row = lookup.get((profile, step))
            values.append(row["duration_ms"] / 1000 if row else np.nan)
        axis.plot(x, values, marker="o", linewidth=1.8, color=color, label=profile)
        for index, step in enumerate(steps):
            row = lookup.get((profile, step))
            if row and not row["success"]:
                axis.scatter(index, values[index], marker="x", color="#D1495B", s=55,
                             linewidth=2, zorder=5)
    labels = [
        f"Step {index + 1}" + (f"\n{step.replace('_', ' ').title()}" if index == 0 else "")
        for index, step in enumerate(steps)
    ]
    axis.set_xticks(x, labels)
    axis.set_ylabel("Step duration (s)")
    axis.set_title(f"{APP_NAMES.get(app, app.title())} — {direction.title()} step timings")
    axis.legend(title="Profile", ncol=min(3, len(profiles)), loc="best")
    axis.grid(axis="x", visible=False)
    fig.tight_layout()
    path = output / "02_step_timing_by_profile.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_slowdown(rows: list[dict], app: str, direction: str, output: Path) -> Path | None:
    selected = sorted(
        [row for row in rows if row["app"] == app and row["direction"] == direction
         and row["completed"] and row["slowdown_vs_p50"] is not None],
        key=lambda row: profile_rank(row["profile"]),
    )
    if len(selected) < 2:
        return None
    fig, axis = plt.subplots(figsize=(7.2, 4.4))
    values = [row["slowdown_vs_p50"] for row in selected]
    axis.plot(range(len(selected)), values, marker="o", linewidth=2, color="#3A6EA5")
    axis.axhline(1, linestyle="--", linewidth=1, color="#555555", label="P50 reference")
    for index, value in enumerate(values):
        axis.text(index, value, f"{value:.2f}×", ha="center", va="bottom", fontsize=8)
    axis.set_xticks(range(len(selected)), [row["profile"] for row in selected])
    axis.set_ylabel("Workflow time / P50 workflow time")
    axis.set_xlabel(f"{direction.title()} throughput profile")
    axis.set_title(f"{APP_NAMES.get(app, app.title())} — {direction.title()} slowdown relative to P50")
    axis.legend(loc="best")
    fig.tight_layout()
    path = output / "03_slowdown_vs_p50.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def generate(study: Path, output: Path) -> dict:
    analysis = load_json(study / "analysis" / "study_summary.json")
    manifest = load_json(study / "study_manifest.json")
    workflow_rows = analysis["workflow_results"]
    step_rows = analysis["step_results"]
    bounds = analysis["threshold_bounds"]
    overview = output / "overview"
    tables = output / "tables"
    overview.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    configure_plots()
    figures = [
        plot_overview_success(workflow_rows, overview),
        plot_overview_p50(workflow_rows, overview),
        plot_overview_bounds(bounds, overview),
    ]
    keys = list(dict.fromkeys((row["app"], row["direction"]) for row in workflow_rows))
    for app, direction in keys:
        folder = output / "apps" / app / direction
        folder.mkdir(parents=True, exist_ok=True)
        figures.append(plot_flow_time(workflow_rows, app, direction, folder))
        figures.append(plot_step_timing(step_rows, app, direction, folder))
        slowdown = plot_slowdown(workflow_rows, app, direction, folder)
        if slowdown:
            figures.append(slowdown)

    for name in ("study_summary.json", "study_summary.csv", "step_summary.csv", "threshold_bounds.csv"):
        shutil.copy2(study / "analysis" / name, tables / name)
    definitions = []
    for app in manifest["apps"]:
        app_steps = list(dict.fromkeys(
            row["step"] for row in step_rows if row["app"] == app
        ))
        definitions.extend({"app": app, "step_number": i + 1, "step": step}
                           for i, step in enumerate(app_steps))
    write_csv(tables / "workflow_step_definitions.csv", definitions)
    report_manifest = {
        "study_id": manifest["study_id"],
        "sample_size_note": "One valid workflow per tested profile (N=1 exploratory screening).",
        "directory_policy": "Each app and shaping direction has an independent figure directory.",
        "figures": [str(path.relative_to(output)) for path in figures],
        "slowdown_policy": (
            "A slowdown plot is generated only when a successful P50 reference and at least one "
            "additional successful profile exist."
        ),
    }
    (output / "mobile_report_manifest.json").write_text(json.dumps(report_manifest, indent=2) + "\n")
    return report_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = generate(args.study.resolve(), args.output.resolve())
    print(f"Mobile report figures: {len(result['figures'])}")
    print(f"Mobile report directory: {args.output.resolve()}")


if __name__ == "__main__":
    main()
