"""Audit a completed mobile Mahimahi study and print its compact results."""

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from framework.controlled import write_json


def check(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = list(rows[0]) if rows else []
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def load_measurement(study: Path, row: dict) -> dict:
    path = (
        study / "apps" / row["app"] / row["direction"] / row["profile"]
        / "runs/run_001/measurement.json"
    )
    return json.loads(path.read_text())


def analysis_rows(study: Path, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    references = {
        (row["app"], row["direction"]): row.get("mean_duration_ms")
        for row in rows if row["profile"] == "P50" and row["successful_runs"]
    }
    workflow_rows = []
    step_rows = []
    for row in rows:
        measurement = load_measurement(study, row)
        elapsed = float(measurement["duration_ms"])
        completed = bool(measurement["success"])
        reference = references.get((row["app"], row["direction"]))
        slowdown = elapsed / reference if reference else None
        invalid_directory = (
            study / "apps" / row["app"] / row["direction"] / row["profile"]
            / "invalid_attempts"
        )
        workflow_rows.append({
            "app": row["app"],
            "direction": row["direction"],
            "profile": row["profile"],
            "layer": row.get("layer"),
            "throughput_mbps": (
                row["download_mbps"] if row["direction"] == "download"
                else row["upload_mbps"]
            ),
            "download_mbps": row["download_mbps"],
            "upload_mbps": row["upload_mbps"],
            "download_loss_pct": row["download_loss_pct"],
            "completed": completed,
            "elapsed_ms": round(elapsed, 2),
            "completion_duration_ms": round(elapsed, 2) if completed else None,
            "slowdown_vs_p50": round(slowdown, 3) if slowdown is not None else None,
            "failure_step": measurement.get("failure_step"),
            "error": measurement.get("error"),
            "invalid_attempts": len(list(invalid_directory.glob("attempt_*/measurement.json"))),
            "mahimahi_downlink_events": row["mahimahi_downlink_events"],
            "mahimahi_uplink_events": row["mahimahi_uplink_events"],
        })
        for step in measurement.get("steps", []):
            step_rows.append({
                "app": row["app"],
                "direction": row["direction"],
                "profile": row["profile"],
                "step": step["step"],
                "duration_ms": step["duration_ms"],
                "success": step["success"],
                "error": step.get("error"),
            })
    return workflow_rows, step_rows


def configure_plots() -> None:
    plt.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 300,
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "legend.fontsize": 8,
        "axes.grid": True,
        "grid.alpha": 0.22,
        "figure.facecolor": "white",
    })


def panels(workflow_rows: list[dict]):
    keys = list(dict.fromkeys((row["app"], row["direction"]) for row in workflow_rows))
    fig, axes = plt.subplots(len(keys), 1, figsize=(8.2, max(3.2, 2.9 * len(keys))), squeeze=False)
    return fig, axes[:, 0], keys


def plot_workflow_times(rows: list[dict], figures: Path) -> Path:
    fig, axes, keys = panels(rows)
    for axis, key in zip(axes, keys):
        selected = [row for row in rows if (row["app"], row["direction"]) == key]
        labels = [row["profile"] for row in selected]
        values = [row["elapsed_ms"] / 1000 for row in selected]
        colors = ["#2A9D8F" if row["completed"] else "#D1495B" for row in selected]
        bars = axis.bar(labels, values, color=colors, edgecolor="white", linewidth=0.6)
        for bar, row, value in zip(bars, selected, values):
            axis.text(bar.get_x() + bar.get_width() / 2, value, f"{value:.1f}s",
                      ha="center", va="bottom", fontsize=7)
            if not row["completed"]:
                bar.set_hatch("//")
        axis.set_title(f"{key[0].title()} — {key[1].title()} shaping")
        axis.set_ylabel("Workflow elapsed time (s)")
        axis.grid(axis="x", visible=False)
    fig.suptitle("Mobile workflow time across tested network profiles", fontweight="bold")
    fig.tight_layout()
    path = figures / "01_workflow_time_by_profile.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_slowdown(rows: list[dict], figures: Path) -> Path:
    fig, axes, keys = panels(rows)
    for axis, key in zip(axes, keys):
        selected = [row for row in rows if (row["app"], row["direction"]) == key]
        x = np.arange(len(selected))
        values = [row["slowdown_vs_p50"] for row in selected]
        complete_x = [i for i, row in enumerate(selected) if row["completed"] and values[i] is not None]
        fail_x = [i for i, row in enumerate(selected) if not row["completed"] and values[i] is not None]
        axis.plot(complete_x, [values[i] for i in complete_x], marker="o", color="#3A6EA5",
                  linewidth=1.8, label="Completed workflow")
        if fail_x:
            axis.scatter(fail_x, [values[i] for i in fail_x], marker="x", s=55,
                         color="#D1495B", label="Failed; elapsed lower bound", zorder=4)
        axis.axhline(1, color="#555555", linestyle="--", linewidth=1, label="P50 reference")
        axis.set_xticks(x, [row["profile"] for row in selected])
        axis.set_ylabel("Elapsed time / P50")
        axis.set_title(f"{key[0].title()} — {key[1].title()} shaping")
        axis.legend(loc="best")
    fig.suptitle("Workflow slowdown relative to each app's P50", fontweight="bold")
    fig.tight_layout()
    path = figures / "02_slowdown_vs_p50.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_threshold_search(rows: list[dict], bounds: list[dict], figures: Path) -> Path:
    fig, axes, keys = panels(rows)
    bound_lookup = {(item["app"], item["direction"]): item for item in bounds}
    for axis, key in zip(axes, keys):
        selected = [row for row in rows if (row["app"], row["direction"]) == key]
        for row in selected:
            axis.scatter(row["throughput_mbps"], 1 if row["completed"] else 0,
                         color="#2A9D8F" if row["completed"] else "#D1495B", s=42, zorder=3)
            axis.annotate(row["profile"], (row["throughput_mbps"], 1 if row["completed"] else 0),
                          xytext=(0, 6), textcoords="offset points", ha="center", fontsize=7)
        bound = bound_lookup.get(key, {})
        low, high = bound.get("failure_throughput_mbps"), bound.get("success_throughput_mbps")
        if low and high:
            axis.axvspan(low, high, color="#F4A261", alpha=0.25, label="Final transition interval")
        axis.set_xscale("log")
        axis.set_yticks([0, 1], ["Fail", "Pass"])
        axis.set_xlabel(f"{key[1].title()} throughput (Mbps, log scale)")
        axis.set_title(f"{key[0].title()} — {bound.get('status', 'incomplete')}")
        if low and high:
            axis.legend(loc="best")
    fig.suptitle("Adaptive throughput search outcomes", fontweight="bold")
    fig.tight_layout()
    path = figures / "03_threshold_search_outcomes.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_step_heatmaps(step_rows: list[dict], workflow_rows: list[dict], figures: Path) -> list[Path]:
    paths = []
    keys = list(dict.fromkeys((row["app"], row["direction"]) for row in workflow_rows))
    for app, direction in keys:
        selected_workflows = [row for row in workflow_rows if row["app"] == app and row["direction"] == direction]
        profiles = [row["profile"] for row in selected_workflows]
        selected_steps = [row for row in step_rows if row["app"] == app and row["direction"] == direction]
        steps = list(dict.fromkeys(row["step"] for row in selected_steps))
        matrix = np.full((len(steps), len(profiles)), np.nan)
        lookup = {(row["step"], row["profile"]): row["duration_ms"] / 1000 for row in selected_steps}
        for i, step in enumerate(steps):
            for j, profile in enumerate(profiles):
                matrix[i, j] = lookup.get((step, profile), math.nan)
        fig, axis = plt.subplots(figsize=(max(6.5, len(profiles) * 0.8), max(3.4, len(steps) * 0.48)))
        image = axis.imshow(matrix, aspect="auto", cmap="YlGnBu")
        axis.set_xticks(range(len(profiles)), profiles)
        axis.set_yticks(range(len(steps)), [f"Step {i + 1}: {step.replace('_', ' ')}" for i, step in enumerate(steps)])
        for i in range(len(steps)):
            for j in range(len(profiles)):
                if not np.isnan(matrix[i, j]):
                    axis.text(j, i, f"{matrix[i, j]:.1f}", ha="center", va="center", fontsize=7)
        axis.set_title(f"{app.title()} {direction} step timings (seconds)", fontweight="bold")
        fig.colorbar(image, ax=axis, label="Duration (s)")
        fig.tight_layout()
        path = figures / f"04_step_timing_{slug(app)}_{slug(direction)}.png"
        fig.savefig(path, bbox_inches="tight")
        plt.close(fig)
        paths.append(path)
    return paths


def generate_analysis(study: Path, manifest: dict, rows: list[dict], verification: dict) -> dict:
    output = study / "analysis"
    figures = output / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    workflow_rows, step_rows = analysis_rows(study, rows)
    bounds_path = study / "threshold_bounds.json"
    bounds = json.loads(bounds_path.read_text()).get("bounds", []) if bounds_path.exists() else []
    write_csv(output / "study_summary.csv", workflow_rows)
    write_csv(output / "step_summary.csv", step_rows)
    write_csv(output / "threshold_bounds.csv", bounds)
    structured = {
        "study_id": manifest["study_id"],
        "method": manifest.get("study_design"),
        "sample_size_note": "One valid workflow per tested profile; results are exploratory threshold screening.",
        "slowdown_definition": "Workflow elapsed time divided by the same app/direction P50 elapsed time.",
        "workflow_results": workflow_rows,
        "step_results": step_rows,
        "threshold_bounds": bounds,
        "verification": {
            "passed": verification["passed"],
            "checks_passed": verification["checks_passed"],
            "checks_total": verification["checks_total"],
        },
    }
    write_json(output / "study_summary.json", structured)
    configure_plots()
    figure_paths = [
        plot_workflow_times(workflow_rows, figures),
        plot_slowdown(workflow_rows, figures),
        plot_threshold_search(workflow_rows, bounds, figures),
        *plot_step_heatmaps(step_rows, workflow_rows, figures),
    ]
    analysis_manifest = {
        "study_id": manifest["study_id"],
        "generated_files": [
            "study_summary.json", "study_summary.csv", "step_summary.csv",
            "threshold_bounds.csv",
            *[str(path.relative_to(output)) for path in figure_paths],
        ],
    }
    write_json(output / "analysis_manifest.json", analysis_manifest)
    return analysis_manifest


def analyze(study: Path) -> dict:
    study = study.resolve()
    manifest = json.loads((study / "study_manifest.json").read_text())
    summary = json.loads((study / "consolidated_summary.json").read_text())
    rows = summary["rows"]
    checks = [
        check("study_completed", manifest.get("status") == "completed", manifest.get("status", "missing")),
        check("summary_study_id", summary.get("study_id") == manifest.get("study_id"), summary.get("study_id", "missing")),
    ]
    adaptive = manifest.get("study_design") == "mobile_adaptive_threshold"
    expected_rows = (
        len(list((study / "apps").glob("*/*/*/runs/run_001/measurement.json")))
        if adaptive else
        len(manifest["apps"]) * len(manifest["directions"]) * len(manifest["profiles"])
    )
    checks.append(check("summary_row_count", len(rows) == expected_rows, f"{len(rows)}/{expected_rows}"))
    expected_runs = 1 if adaptive else manifest["runs"]
    for row in rows:
        identity = f"{row['app']}/{row['direction']}/{row['profile']}"
        checks.append(check(
            f"runs:{identity}", row["completed_runs"] == expected_runs,
            f"{row['completed_runs']}/{expected_runs}",
        ))
        directory = study / "apps" / row["app"] / row["direction"] / row["profile"] / "runs"
        measurements = sorted(directory.glob("run_*/measurement.json"))
        traffic_runs = 0
        for path in measurements:
            measurement = json.loads(path.read_text())
            traffic = measurement.get("mahimahi", {})
            if traffic.get("downlink_events", 0) > 0 and traffic.get("uplink_events", 0) > 0:
                traffic_runs += 1
        checks.append(check(
            f"shaped_traffic:{identity}", traffic_runs == expected_runs,
            f"{traffic_runs}/{expected_runs} runs have bidirectional Mahimahi events",
        ))
    network_identities = (
        [(row["app"], row["direction"], row["profile"]) for row in rows]
        if adaptive else
        [(None, direction, profile)
         for direction in manifest["directions"] for profile in manifest["profiles"]]
    )
    for app, direction, profile in network_identities:
        identity = f"{app + '/' if app else ''}{direction}/{profile}"
        directory = (
            study / "networks" / app / direction / profile if app else
            study / "networks" / direction / profile
        )
        network_path = directory / "network.json"
        network = json.loads(network_path.read_text()) if network_path.exists() else {}
        trace_results = []
        for trace in network.get("traces", {}).values():
            path = Path(trace["path"])
            trace_results.append(path.is_file() and sha256(path) == trace["sha256"])
        checks.append(check(
            f"trace_hashes:{identity}", bool(trace_results) and all(trace_results),
            f"{sum(trace_results)}/{len(trace_results)} traces verified",
        ))
        downlink = directory / "mahimahi.downlink.log"
        uplink = directory / "mahimahi.uplink.log"
        checks.append(check(
            f"packet_logs:{identity}",
            downlink.exists() and downlink.stat().st_size > 0 and uplink.exists() and uplink.stat().st_size > 0,
            "uplink and downlink logs are nonempty",
        ))
        events = directory / "proxy_events.jsonl"
        first = json.loads(events.read_text().splitlines()[0]) if events.exists() and events.stat().st_size else {}
        checks.append(check(
            f"proxy_namespace:{identity}",
            bool(first.get("mahimahi_base")) and first.get("namespace", "").startswith("net:["),
            f"namespace={first.get('namespace')}, base={first.get('mahimahi_base')}",
        ))
    passed = all(item["passed"] for item in checks)
    report = {
        "study_id": manifest["study_id"],
        "passed": passed,
        "checks_passed": sum(item["passed"] for item in checks),
        "checks_total": len(checks),
        "checks": checks,
        "results": rows,
    }
    write_json(study / "verification_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    report = analyze(args.study)
    study = args.study.resolve()
    manifest = json.loads((study / "study_manifest.json").read_text())
    analysis_manifest = generate_analysis(study, manifest, report["results"], report)
    print(f"Audit: {'PASS' if report['passed'] else 'FAIL'} ({report['checks_passed']}/{report['checks_total']})")
    print("App      Direction Profile Success  Median(s) Mean(s)")
    for row in report["results"]:
        median = "-" if row["median_duration_ms"] is None else f"{row['median_duration_ms'] / 1000:.2f}"
        mean = "-" if row["mean_duration_ms"] is None else f"{row['mean_duration_ms'] / 1000:.2f}"
        print(
            f"{row['app']:<9}{row['direction']:<10}{row['profile']:<8}"
            f"{row['successful_runs']}/{row['completed_runs']:<7}{median:<10}{mean}"
        )
    print(f"Analysis: {study / 'analysis'}")
    print(f"Generated files: {len(analysis_manifest['generated_files'])}")
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
