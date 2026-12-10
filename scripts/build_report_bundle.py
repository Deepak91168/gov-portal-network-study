"""Build one report-ready bundle from the latest completed web and mobile studies."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEB_STUDY = (
    ROOT / "results_threshold_profiles"
    / "adaptive-threshold__all-portals__both__n005__2026-11-06_10-46-56"
)
DEFAULT_MOBILE_STUDY = (
    ROOT / "results_mobile_threshold_profiles"
    / "mobile-adaptive-threshold__damini-mausam__n001__2026-11-25_01-19-07"
)
PROFILE_ORDER = ("P50", "P25", "P20", "P10", "P5", "P1", "R1", "R2", "R3")
PLATFORM_NAMES = {
    "myscheme": "myScheme",
    "agmarknet": "AGMARKNET",
    "jjm_citizen_corner": "JJM",
    "pmfby": "PMFBY",
    "janaushadhi": "Janaushadhi",
    "diksha": "DIKSHA",
    "damini": "Damini",
    "mausam": "Mausam",
}


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Required result is missing: {path}")
    return json.loads(path.read_text())


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = list(rows[0]) if rows else []
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def copy(path: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, destination)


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


def normalize_profiles(web: dict, mobile: dict) -> list[dict]:
    rows: list[dict] = []
    for row in web["profiles"]:
        rows.append({
            "platform_type": "web",
            "platform": row["portal"],
            "direction": row["direction"],
            "profile": row["profile"],
            "layer": f"layer_{row['layer']}",
            "throughput_mbps": row["throughput_mbps"],
            "requested_runs": row["requested_runs"],
            "completed_runs": row["completed_runs"],
            "successful_runs": row["successful_runs"],
            "failed_runs": row["failed_runs"],
            "success_rate": row["success_rate"],
            "mean_duration_ms": row["mean_duration_ms"],
            "median_duration_ms": row["median_duration_ms"],
        })
    for row in mobile["rows"]:
        direction = row["direction"]
        rows.append({
            "platform_type": "mobile",
            "platform": row["app"],
            "direction": direction,
            "profile": row["profile"],
            "layer": row["layer"],
            "throughput_mbps": row[f"{direction}_mbps"],
            "requested_runs": row["requested_runs"],
            "completed_runs": row["completed_runs"],
            "successful_runs": row["successful_runs"],
            "failed_runs": row["failed_runs"],
            "success_rate": row["success_rate"],
            "mean_duration_ms": row["mean_duration_ms"],
            "median_duration_ms": row["median_duration_ms"],
        })
    return rows


def normalize_bounds(web: dict, mobile: dict) -> list[dict]:
    rows: list[dict] = []
    for item in web["bounds"]:
        rows.append({
            "platform_type": "web",
            "platform": item["portal"],
            "direction": item["direction"],
            "status": item["status"],
            "failure_profile": item["failure_profile"],
            "failure_throughput_mbps": item["failure_throughput_mbps"],
            "success_profile": item["success_profile"],
            "success_throughput_mbps": item["success_throughput_mbps"],
        })
    for item in mobile["bounds"]:
        rows.append({
            "platform_type": "mobile",
            "platform": item["app"],
            "direction": item["direction"],
            "status": item["status"],
            "failure_profile": item["failure_profile"],
            "failure_throughput_mbps": item["failure_throughput_mbps"],
            "success_profile": item["success_profile"],
            "success_throughput_mbps": item["success_throughput_mbps"],
        })
    return rows


def platform_order(rows: list[dict]) -> list[str]:
    return list(dict.fromkeys(row["platform"] for row in rows))


def plot_success_heatmap(rows: list[dict], destination: Path) -> Path:
    coarse = [row for row in rows if row["profile"] in PROFILE_ORDER[:6]]
    platforms = platform_order(coarse)
    labels = [(platform, direction) for platform in platforms for direction in ("download", "upload")]
    matrix = np.full((len(labels), 6), np.nan)
    lookup = {(r["platform"], r["direction"], r["profile"]): r["success_rate"] for r in coarse}
    for y, (platform, direction) in enumerate(labels):
        for x, profile in enumerate(PROFILE_ORDER[:6]):
            value = lookup.get((platform, direction, profile))
            if value is not None:
                matrix[y, x] = value * 100
    fig, axis = plt.subplots(figsize=(8.2, max(5.2, len(labels) * 0.38)))
    cmap = matplotlib.colormaps.get_cmap("RdYlGn").copy()
    cmap.set_bad("#E3E6E8")
    image = axis.imshow(matrix, aspect="auto", vmin=0, vmax=100, cmap=cmap)
    axis.set_xticks(range(6), PROFILE_ORDER[:6])
    axis.set_yticks(range(len(labels)), [
        f"{PLATFORM_NAMES.get(p, p)} — {d.title()}" for p, d in labels
    ])
    for y in range(len(labels)):
        for x in range(6):
            value = matrix[y, x]
            axis.text(x, y, "NT" if np.isnan(value) else f"{value:.0f}%",
                      ha="center", va="center", fontsize=7,
                      color="#555555" if np.isnan(value) else "black")
    axis.set_xlabel("Throughput profile (best to worst)")
    axis.set_title("Workflow completion across all tested platforms\nWeb N=5; mobile N=1; NT = not tested after adaptive stop")
    fig.colorbar(image, ax=axis, label="Workflow success rate (%)", pad=0.02)
    fig.tight_layout()
    path = destination / "01_cross_platform_success_heatmap.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_p50_runtime(rows: list[dict], destination: Path) -> Path:
    selected = [row for row in rows if row["profile"] == "P50"]
    labels = [f"{PLATFORM_NAMES.get(r['platform'], r['platform'])}\n{r['direction'].title()}" for r in selected]
    values = [(r["median_duration_ms"] or 0) / 1000 for r in selected]
    colors = ["#2A9D8F" if r["successful_runs"] else "#D1495B" for r in selected]
    fig, axis = plt.subplots(figsize=(11.2, 5.4))
    bars = axis.bar(range(len(selected)), values, color=colors, edgecolor="white")
    for index, (bar, row, value) in enumerate(zip(bars, selected, values)):
        if row["successful_runs"]:
            text = f"{value:.1f}s"
            axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), text,
                      ha="center", va="bottom", fontsize=7)
        else:
            bar.set_height(0)
            axis.scatter(index, 0.65, marker="x", color="#D1495B", s=55, linewidth=2)
            axis.text(index, 1.05, "Fail", ha="center", va="bottom", fontsize=7,
                      color="#A62C3B", fontweight="bold")
    axis.set_xticks(range(len(labels)), labels, rotation=38, ha="right")
    axis.set_ylabel("Median successful workflow completion time (s)")
    axis.set_title("P50 workflow outcome and completion time across platforms")
    axis.grid(axis="x", visible=False)
    fig.tight_layout()
    path = destination / "02_p50_workflow_completion_time.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_threshold_bounds(rows: list[dict], destination: Path) -> Path:
    fig, axis = plt.subplots(figsize=(10.2, max(5.5, len(rows) * 0.38)))
    y = np.arange(len(rows))
    labels = [
        f"{PLATFORM_NAMES.get(r['platform'], r['platform'])} — {r['direction'].title()}"
        for r in rows
    ]
    for index, row in enumerate(rows):
        failure = row["failure_throughput_mbps"]
        success = row["success_throughput_mbps"]
        if failure is not None and success is not None:
            low, high = sorted((failure, success))
            axis.hlines(index, low, high, color="#E9C46A", linewidth=5)
            axis.scatter(failure, index, marker="x", color="#D1495B", s=52, zorder=3)
            axis.scatter(success, index, marker="o", color="#2A9D8F", s=42, zorder=3)
        elif failure is not None:
            axis.scatter(failure, index, marker="x", color="#D1495B", s=52, zorder=3)
        elif success is not None:
            axis.scatter(success, index, marker="o", color="#2A9D8F", s=42, zorder=3)
        anchor = success if success is not None else failure
        if anchor is not None:
            axis.annotate(row["status"].replace("_", " "), (anchor, index),
                          xytext=(6, 5), textcoords="offset points", fontsize=6.8)
    axis.set_xscale("log")
    axis.set_yticks(y, labels)
    axis.invert_yaxis()
    axis.set_xlabel("Shaped throughput (Mbps, log scale)")
    axis.set_title("Observed adaptive threshold bounds\n× failure-side bound; ● success-side bound; line = transition interval")
    axis.grid(axis="y", visible=False)
    fig.tight_layout()
    path = destination / "03_cross_platform_threshold_bounds.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def build(web_study: Path, mobile_study: Path, output: Path) -> None:
    web_manifest = load_json(web_study / "study_manifest.json")
    mobile_manifest = load_json(mobile_study / "study_manifest.json")
    if web_manifest.get("status") != "completed" or mobile_manifest.get("status") != "completed":
        raise ValueError("Both selected studies must be completed before report generation.")

    if output.exists():
        shutil.rmtree(output)
    (output / "combined" / "figures").mkdir(parents=True)
    (output / "web" / "source_data").mkdir(parents=True)
    (output / "mobile" / "source_data").mkdir(parents=True)

    subprocess.run([
        sys.executable, "-m", "scripts.generate_network_threshold_figures",
        "--study", str(web_study), "--output", str(output / "web"), "--skip-kmeans",
    ], cwd=ROOT, check=True)
    subprocess.run([
        sys.executable, "-m", "scripts.analyze_mobile_controlled_experiment",
        str(mobile_study),
    ], cwd=ROOT, check=True)
    subprocess.run([
        sys.executable, "-m", "scripts.generate_mobile_report_figures",
        str(mobile_study), "--output", str(output / "mobile"),
    ], cwd=ROOT, check=True)

    for name in ("study_manifest.json", "consolidated_results.json", "consolidated_results.csv",
                 "threshold_bounds.json", "threshold_bounds.csv"):
        copy(web_study / name, output / "web" / "source_data" / name)
    for name in ("study_manifest.json", "consolidated_summary.json", "consolidated_summary.csv",
                 "threshold_bounds.json", "threshold_bounds.csv", "verification_report.json"):
        copy(mobile_study / name, output / "mobile" / "source_data" / name)

    web_results = load_json(web_study / "consolidated_results.json")
    mobile_results = load_json(mobile_study / "consolidated_summary.json")
    web_bounds = load_json(web_study / "threshold_bounds.json")
    mobile_bounds = load_json(mobile_study / "threshold_bounds.json")
    profiles = normalize_profiles(web_results, mobile_results)
    bounds = normalize_bounds(web_bounds, mobile_bounds)
    write_csv(output / "combined" / "all_platform_profile_results.csv", profiles)
    write_csv(output / "combined" / "all_platform_threshold_bounds.csv", bounds)
    (output / "combined" / "all_platform_profile_results.json").write_text(
        json.dumps(profiles, indent=2) + "\n"
    )
    (output / "combined" / "all_platform_threshold_bounds.json").write_text(
        json.dumps(bounds, indent=2) + "\n"
    )

    configure_plots()
    figures = output / "combined" / "figures"
    combined_figures = [
        plot_success_heatmap(profiles, figures),
        plot_p50_runtime(profiles, figures),
        plot_threshold_bounds(bounds, figures),
    ]

    # The report directory is intentionally PNG-only; source studies retain vector PDFs.
    for path in output.rglob("*.pdf"):
        path.unlink()
    web_metadata_path = output / "web" / "threshold_figure_metadata.json"
    web_metadata = load_json(web_metadata_path)
    web_metadata["vector_pdf_figures"] = []
    web_metadata["figure_font_policy"] = "Report bundle contains 300-DPI PNG figures only."
    web_metadata.pop("kmeans_profile_comparison", None)
    web_metadata.pop("kmeans_profile_table_files", None)
    web_metadata_path.write_text(json.dumps(web_metadata, indent=2) + "\n")
    metadata = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "scope": "Latest completed web and mobile throughput-threshold studies only",
        "web_study": {
            "study_id": web_manifest["study_id"],
            "path": str(web_study),
            "platforms": web_manifest.get("portals"),
            "runs_per_profile": web_manifest.get("runs_per_profile"),
        },
        "mobile_study": {
            "study_id": mobile_manifest["study_id"],
            "path": str(mobile_study),
            "platforms": mobile_manifest.get("apps"),
            "runs_per_profile": mobile_manifest.get("runs"),
        },
        "combined_profile_rows": len(profiles),
        "combined_threshold_rows": len(bounds),
        "combined_figures": [str(path.relative_to(output)) for path in combined_figures],
        "mobile_figure_manifest": "mobile/mobile_report_manifest.json",
        "mobile_figures": load_json(output / "mobile" / "mobile_report_manifest.json")["figures"],
        "interpretation_caveat": (
            "Web rates use N=5. Mobile rates use N=1 and are exploratory screening results; "
            "unattempted profiles after adaptive stopping are marked not tested, not failed."
        ),
        "excluded": [
            "Interrupted studies", "smoke tests", "older percentile studies",
            "K-means studies", "raw packet logs", "Mahimahi trace files",
        ],
    }
    (output / "report_manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    (output / "README.txt").write_text(
        "REPORT-READY RESULT BUNDLE\n\n"
        "combined/  Cross-platform tables and three overview PNG figures.\n"
        "web/       Current six-portal N=5 analysis plots, tables, and source summaries.\n"
        "mobile/    Mobile overview plus separate app/download and app/upload figures.\n\n"
        "Use report_manifest.json for exact source study IDs and interpretation caveats.\n"
        "Mobile N=1 results are exploratory and must not be compared as equally precise to web N=5.\n"
    )
    print(f"Report bundle written to: {output}")
    print(f"Normalized profile rows: {len(profiles)}")
    print(f"Threshold-bound rows: {len(bounds)}")
    print(f"PNG figures: {len(list(output.rglob('*.png')))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-study", type=Path, default=DEFAULT_WEB_STUDY)
    parser.add_argument("--mobile-study", type=Path, default=DEFAULT_MOBILE_STUDY)
    parser.add_argument("--output", type=Path, default=ROOT / "report")
    args = parser.parse_args()
    build(args.web_study.resolve(), args.mobile_study.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
