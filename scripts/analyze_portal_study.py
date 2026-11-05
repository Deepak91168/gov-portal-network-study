"""Create a publication-ready comparison of a baseline and controlled batch."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional


CONDITION_ORDER = {
    "IIT baseline": 0,
    "Average": 1,
    "Moderately degraded": 2,
    "Degraded": 3,
    "Poor": 4,
    "Very poor": 5,
    "Extreme": 6,
}

CONDITION_COLORS = {
    "IIT baseline": "#4E79A7",
    "Average": "#59A14F",
    "Moderately degraded": "#76B7B2",
    "Degraded": "#F28E2B",
    "Poor": "#E15759",
    "Very poor": "#B07AA1",
    "Extreme": "#2F2F2F",
    "D1": "#009E73",
    "D2": "#E69F00",
    "D3": "#D55E00",
    "U1": "#56B4E9",
    "U2": "#CC79A7",
}


def condition_color(condition: str) -> str:
    """Return stable colors for built-in studies and a safe fallback for new profiles."""
    return CONDITION_COLORS.get(condition, "#7A7A7A")


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Required file does not exist: {path}")
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc


def ratio(value: Optional[float], reference: Optional[float]) -> Optional[float]:
    if value is None or reference in (None, 0):
        return None
    return round(float(value) / float(reference), 2)


def mean(values: Iterable[Optional[float]]) -> Optional[float]:
    available = [float(value) for value in values if value is not None]
    return round(statistics.fmean(available), 2) if available else None


def median(values: Iterable[Optional[float]]) -> Optional[float]:
    available = [float(value) for value in values if value is not None]
    return round(statistics.median(available), 2) if available else None


def fmt_seconds(value_ms: Optional[float]) -> str:
    return "N/A" if value_ms is None else f"{value_ms / 1000:.2f} s"


def fmt_ratio(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:.2f}x"


def fmt_percent(value: Optional[float], digits: int = 1) -> str:
    return "N/A" if value is None else f"{value * 100:.{digits}f}%"


def successful_workflow_durations(measurements: dict) -> list[float]:
    return [
        float(run["workflow_summary"]["duration_ms"])
        for run in measurements["runs"]
        if run["workflow_summary"]["success"]
    ]


def step_navigation_samples(measurements: dict, step_name: str) -> dict[str, list[float]]:
    result = {"ttfb_ms": [], "dom_content_loaded_ms": [], "page_load_ms": []}
    for run in measurements["runs"]:
        for step in run.get("steps", []):
            if step["step_name"] != step_name or not step["success"]:
                continue
            navigation = step.get("navigation") or {}
            for field in result:
                value = navigation.get(field)
                if value is not None:
                    result[field].append(float(value))
    return result


def dataset(
    *,
    label: str,
    kind: str,
    summary: dict,
    measurements: dict,
    network: Optional[dict],
    source_directory: Path,
) -> dict:
    if summary.get("portal") != measurements.get("experiment", {}).get("portal"):
        raise ValueError(f"Summary and measurements disagree in {source_directory}")
    runs = summary["runs"]
    duration = summary.get("workflow", {}).get("duration_ms", {})
    activity = summary.get("workflow", {}).get("activity", {})
    requests = summary.get("workflow", {}).get("requests", {})
    request_activity = activity.get("requests", {})
    transfer = activity.get("transfer", {})
    early = summary.get("early_stopping", {})
    navigation_samples = step_navigation_samples(measurements, "open_homepage")
    return {
        "condition": label,
        "kind": kind,
        "source_directory": str(source_directory.resolve()),
        "network": {
            "download_mbps": network.get("download_mbps") if network else None,
            "upload_mbps": network.get("upload_mbps") if network else None,
            "rtt_ms": network.get("rtt_ms") if network else None,
            "download_loss_pct": network.get("download_loss_pct") if network else None,
        },
        "runs": {
            "requested": runs.get("requested", runs["completed"]),
            "completed": runs["completed"],
            "successful": runs["successful"],
            "failed": runs["failed"],
            "success_rate": runs["success_rate"],
        },
        "early_stopping": {
            "stopped_early": bool(early.get("stopped_early", False)),
            "stopping_reason": early.get("stopping_reason"),
            "zero_success_threshold_valid_runs": early.get(
                "zero_success_threshold_valid_runs"
            ),
            "approximate_95pct_upper_success_rate": early.get(
                "approximate_95pct_upper_success_rate"
            ),
        },
        "workflow_duration_ms": {
            key: duration.get(key) for key in ("mean", "median", "stddev", "min", "max")
        },
        "workflow_duration_samples_ms": successful_workflow_durations(measurements),
        "requests": {
            "mean_total": requests.get("mean_total_requests"),
            "mean_failed": requests.get("mean_failed_requests"),
            "mean_http_errors": requests.get("mean_http_error_responses"),
            "mean_duration_ms": requests.get("mean_request_duration_ms"),
            "total": request_activity.get("total"),
            "failed": request_activity.get("failed"),
            "http_errors": request_activity.get("http_error_responses"),
        },
        "transfer": {
            "mean_downlink_bytes": transfer.get("mean_downlink_bytes_per_run"),
            "mean_uplink_bytes": transfer.get("mean_uplink_bytes_per_run"),
        },
        "homepage_navigation": {
            field: {
                "samples": len(values),
                "mean_ms": mean(values),
                "median_ms": median(values),
            }
            for field, values in navigation_samples.items()
        },
        "homepage_navigation_samples": navigation_samples,
        "failures": summary.get("failures", {}).get("by_step", []),
        "steps": summary.get("steps", {}),
    }


def load_controlled_study(
    controlled_directory: Path,
) -> tuple[str, list[dict], dict]:
    manifest = load_json(controlled_directory / "batch_manifest.json")
    overall = load_json(controlled_directory / "overall_summary.json")
    portal = manifest.get("portal")
    if portal != overall.get("portal"):
        raise ValueError("Controlled manifest and summary are for different portals")
    if manifest.get("status") != "completed":
        raise ValueError(f"Controlled batch is not complete: {manifest.get('status')}")
    datasets = []
    for record in manifest["scenarios"]:
        scenario_directory = controlled_directory / record["relative_directory"]
        summary = load_json(scenario_directory / "summary.json")
        measurements = load_json(scenario_directory / "measurements.json")
        datasets.append(
            dataset(
                label=record["condition"],
                kind="controlled",
                summary=summary,
                measurements=measurements,
                network=record["network"],
                source_directory=scenario_directory,
            )
        )
    labels = [item["condition"] for item in datasets]
    if len(labels) != len(set(labels)):
        raise ValueError("Controlled batch contains duplicate condition labels")
    verification_path = controlled_directory / "verification_report.json"
    verification = load_json(verification_path) if verification_path.exists() else {
        "checks_passed": None,
        "note": "Run scripts.analyze_controlled_experiment to create the integrity audit.",
    }
    return portal, datasets, verification


def load_study(
    baseline_directory: Path,
    controlled_directory: Path,
    reference_condition: str = "Average",
) -> tuple[str, list[dict], dict]:
    baseline_summary = load_json(baseline_directory / "baseline_summary.json")
    baseline_measurements = load_json(baseline_directory / "baseline_measurements.json")
    portal, controlled_datasets, verification = load_controlled_study(controlled_directory)
    if portal != baseline_summary.get("portal"):
        raise ValueError("Baseline and controlled results are for different portals")
    datasets = [
        dataset(
            label="IIT baseline",
            kind="baseline",
            summary=baseline_summary,
            measurements=baseline_measurements,
            network=None,
            source_directory=baseline_directory,
        ),
        *controlled_datasets,
    ]
    if reference_condition not in {item["condition"] for item in controlled_datasets}:
        raise ValueError(f"Controlled batch has no {reference_condition} reference condition")
    if reference_condition == "Average":
        datasets.sort(key=lambda item: CONDITION_ORDER.get(item["condition"], 999))
    return portal, datasets, verification


def build_condition_rows(
    datasets: list[dict], reference_condition: Optional[str] = "Average"
) -> list[dict]:
    iit = next((item for item in datasets if item["condition"] == "IIT baseline"), None)
    reference = (next(item for item in datasets if item["condition"] == reference_condition)
                 if reference_condition else None)
    rows = []
    for item in datasets:
        duration = item["workflow_duration_ms"]
        network = item["network"]
        requests = item["requests"]
        transfer = item["transfer"]
        early = item.get("early_stopping", {})
        rows.append({
            "condition": item["condition"],
            "kind": item["kind"],
            **network,
            "requested_runs": item["runs"].get("requested", item["runs"]["completed"]),
            "completed_runs": item["runs"]["completed"],
            "successful_runs": item["runs"]["successful"],
            "failed_runs": item["runs"]["failed"],
            "success_rate": item["runs"]["success_rate"],
            "stopped_early": bool(early.get("stopped_early", False)),
            "stopping_reason": early.get("stopping_reason"),
            "approximate_95pct_upper_success_rate": early.get(
                "approximate_95pct_upper_success_rate"
            ),
            "mean_duration_ms": duration["mean"],
            "median_duration_ms": duration["median"],
            "stddev_duration_ms": duration["stddev"],
            "min_duration_ms": duration["min"],
            "max_duration_ms": duration["max"],
            "mean_slowdown_vs_iit": ratio(
                duration["mean"], iit["workflow_duration_ms"]["mean"] if iit else None
            ),
            "median_slowdown_vs_iit": ratio(
                duration["median"], iit["workflow_duration_ms"]["median"] if iit else None
            ),
            "mean_slowdown_vs_average": ratio(
                duration["mean"], reference["workflow_duration_ms"]["mean"] if reference else None
            ),
            "median_slowdown_vs_average": ratio(
                duration["median"], reference["workflow_duration_ms"]["median"] if reference else None
            ),
            "mean_slowdown_vs_reference": ratio(
                duration["mean"], reference["workflow_duration_ms"]["mean"] if reference else None
            ),
            "median_slowdown_vs_reference": ratio(
                duration["median"], reference["workflow_duration_ms"]["median"] if reference else None
            ),
            "mean_requests": requests["mean_total"],
            "mean_failed_requests": requests["mean_failed"],
            "mean_http_errors": requests["mean_http_errors"],
            "mean_request_duration_ms": requests["mean_duration_ms"],
            "total_requests_observed": requests["total"],
            "total_failed_requests": requests["failed"],
            "total_http_error_responses": requests["http_errors"],
            "mean_transport_completed_requests": (
                max(0, requests["mean_total"] - requests["mean_failed"])
                if requests["mean_total"] is not None and requests["mean_failed"] is not None
                else None
            ),
            "request_completion_rate": (
                1 - requests["failed"] / requests["total"]
                if requests["total"] else None
            ),
            "http_non_error_rate": (
                1 - requests["http_errors"] / requests["total"]
                if requests["total"] else None
            ),
            "mean_downlink_bytes": transfer["mean_downlink_bytes"],
            "mean_uplink_bytes": transfer["mean_uplink_bytes"],
        })
    return rows


def build_step_rows(
    datasets: list[dict], reference_condition: Optional[str] = "Average"
) -> list[dict]:
    iit = next((item for item in datasets if item["condition"] == "IIT baseline"), None)
    reference = (next(item for item in datasets if item["condition"] == reference_condition)
                 if reference_condition else None)
    step_names = list(datasets[0]["steps"])
    for item in datasets:
        for name in item["steps"]:
            if name not in step_names:
                step_names.append(name)
    rows = []
    for item in datasets:
        for step_name in step_names:
            step = item["steps"].get(step_name, {})
            duration = step.get("duration_ms", {})
            attempted = step.get("attempted_samples", 0)
            successful = step.get("successful_samples", 0)
            failed = step.get("failed_samples", 0)
            iit_median = (iit["steps"].get(step_name, {}).get("duration_ms", {}).get("median")
                          if iit else None)
            reference_median = (
                reference["steps"].get(step_name, {}).get("duration_ms", {}).get("median")
                if reference else None
            )
            rows.append({
                "condition": item["condition"],
                "step_name": step_name,
                "attempted": attempted,
                "successful": successful,
                "failed": failed,
                "success_rate": successful / attempted if attempted else None,
                "mean_duration_ms": duration.get("mean"),
                "median_duration_ms": duration.get("median"),
                "median_slowdown_vs_iit": ratio(duration.get("median"), iit_median),
                "median_slowdown_vs_average": ratio(duration.get("median"), reference_median),
                "median_slowdown_vs_reference": ratio(duration.get("median"), reference_median),
            })
    return rows


def failure_rows(datasets: list[dict]) -> list[dict]:
    rows = []
    for item in datasets:
        for failure in item["failures"]:
            rows.append({
                "condition": item["condition"],
                "step_name": failure["step_name"],
                "attempted": failure["attempted"],
                "failed": failure["failed"],
                "failure_rate": failure["failure_rate"],
                "reasons": failure.get("reasons", []),
            })
    return rows


def findings(
    condition_rows: list[dict], failures: list[dict], reference_condition: str = "Average"
) -> list[str]:
    by_name = {row["condition"]: row for row in condition_rows}
    iit, reference = by_name["IIT baseline"], by_name[reference_condition]
    result = [
        (
            f"Controlled {reference_condition} completed {reference['successful_runs']}/{reference['completed_runs']} "
            f"workflows ({reference['success_rate'] * 100:.0f}%) versus "
            f"{iit['successful_runs']}/{iit['completed_runs']} ({iit['success_rate'] * 100:.0f}%) "
            "on the unshaped IIT baseline."
        )
    ]
    if reference["mean_slowdown_vs_iit"] is not None:
        result.append(
            f"Controlled {reference_condition} was {reference['mean_slowdown_vs_iit']:.2f}x slower by mean "
            f"and {reference['median_slowdown_vs_iit']:.2f}x slower by median than IIT among successful workflows."
        )
    result.append(
        "The IIT and controlled success percentages are descriptive: their sample sizes differ, and the IIT run contained clustered resource-initialization failures."
    )
    slowest_request = max(
        (row for row in condition_rows if row["mean_request_duration_ms"] is not None),
        key=lambda row: row["mean_request_duration_ms"],
    )
    result.append(
        f"Mean request duration increased from {iit['mean_request_duration_ms'] / 1000:.2f} s on IIT "
        f"to {slowest_request['mean_request_duration_ms'] / 1000:.2f} s under {slowest_request['condition']}."
    )
    for row in condition_rows:
        name = row["condition"]
        if name in {"IIT baseline", reference_condition}:
            continue
        if row["successful_runs"] == 0:
            if row["stopped_early"]:
                bound = row["approximate_95pct_upper_success_rate"] * 100
                result.append(
                    f"{name} stopped early after 0/{row['completed_runs']} successful workflows; "
                    f"the approximate one-sided 95% upper success-rate bound is {bound:.0f}%. "
                    "No successful-workflow latency is reported."
                )
            else:
                result.append(f"{name} completed no workflows ({row['failed_runs']}/{row['completed_runs']} failed), so no successful-workflow latency is reported.")
        else:
            result.append(
                f"{name} completed {row['successful_runs']}/{row['completed_runs']} workflows and had "
                f"{fmt_ratio(row['mean_slowdown_vs_reference'])} mean and "
                f"{fmt_ratio(row['median_slowdown_vs_reference'])} median latency relative to controlled {reference_condition}."
            )
    grouped: dict[str, list[dict]] = {}
    for item in failures:
        grouped.setdefault(item["condition"], []).append(item)
    for name, items in grouped.items():
        main = max(items, key=lambda item: item["failed"])
        result.append(
            f"The most frequent recorded failure for {name} was {main['step_name']} "
            f"({main['failed']}/{main['attempted']} attempts)."
        )
    return result


def peer_profile_findings(condition_rows: list[dict], failures: list[dict]) -> list[str]:
    """Describe controlled profiles without declaring any profile a reference."""
    result = [
        f"{row['condition']} completed {row['successful_runs']}/{row['completed_runs']} "
        f"workflows ({row['success_rate'] * 100:.0f}%)."
        for row in condition_rows
    ]
    timed = [row for row in condition_rows if row["median_duration_ms"] is not None]
    if timed:
        fastest = min(timed, key=lambda row: row["median_duration_ms"])
        slowest = max(timed, key=lambda row: row["median_duration_ms"])
        result.append(
            f"Observed median workflow duration ranged from "
            f"{fastest['median_duration_ms'] / 1000:.2f} s under {fastest['condition']} to "
            f"{slowest['median_duration_ms'] / 1000:.2f} s under {slowest['condition']}."
        )
    grouped: dict[str, list[dict]] = {}
    for item in failures:
        grouped.setdefault(item["condition"], []).append(item)
    for name, items in grouped.items():
        main = max(items, key=lambda item: item["failed"])
        result.append(
            f"The most frequent recorded failure for {name} was {main['step_name']} "
            f"({main['failed']}/{main['attempted']} attempts)."
        )
    return result


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = list(rows[0]) if rows else []
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def plot_style() -> None:
    cache_directory = Path(tempfile.gettempdir()) / "gov-portal-network-study-matplotlib"
    cache_directory.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(cache_directory))
    import matplotlib as mpl

    mpl.use("Agg")
    mpl.rcParams.update({
        "font.family": "serif",
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.titlesize": 9,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.linewidth": 0.6,
        "grid.linewidth": 0.4,
        "lines.linewidth": 1.0,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    })


def save_figure(fig: Any, directory: Path, stem: str) -> None:
    fig.savefig(directory / f"{stem}.png", dpi=300)


def short_labels(datasets: list[dict]) -> list[str]:
    labels = []
    for item in datasets:
        label = {"IIT baseline": "IIT", "Moderately degraded": "Moderately\ndegraded"}.get(
            item["condition"], item["condition"]
        )
        if item["early_stopping"]["stopped_early"]:
            label += f"\nEarly stop 0/{item['runs']['completed']}"
        labels.append(label)
    return labels


def step_axis_labels(steps: list[str]) -> list[str]:
    return ["Step 1:\nOpen Home Page"] + [
        f"Step {index}" for index in range(2, len(steps) + 1)
    ]


def plot_reliability(datasets: list[dict], directory: Path) -> None:
    import matplotlib.pyplot as plt

    labels = short_labels(datasets)
    rates = [item["runs"]["success_rate"] * 100 for item in datasets]
    fig, ax = plt.subplots(figsize=(3.5, 2.8))
    y = list(range(len(datasets)))
    colors = [condition_color(item["condition"]) for item in datasets]
    bars = ax.barh(y, rates, color=colors, edgecolor="black", linewidth=0.5)
    for bar, item in zip(bars, datasets):
        if item["early_stopping"]["stopped_early"]:
            bar.set_hatch("///")
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Successful workflows (%)")
    ax.set_title("Workflow Reliability Across Network Conditions")
    ax.grid(axis="x", color="0.85")
    ax.set_axisbelow(True)
    for bar, item in zip(bars, datasets):
        inside = bar.get_width() >= 85
        ax.text(
            bar.get_width() - 2 if inside else bar.get_width() + 2,
            bar.get_y() + bar.get_height() / 2,
            (f"{item['runs']['successful']}/{item['runs']['completed']} (early)"
             if item["early_stopping"]["stopped_early"] else
             f"{item['runs']['successful']}/{item['runs']['completed']}"),
            va="center",
            ha="right" if inside else "left",
            fontsize=7,
        )
    if any(item["early_stopping"]["stopped_early"] for item in datasets):
        ax.text(1, -0.14, "Early-stopped denominators contain valid runs only",
                transform=ax.transAxes, ha="right", va="top", fontsize=6.3)
    fig.tight_layout()
    save_figure(fig, directory, "01_reliability")
    plt.close(fig)


def plot_workflow_duration(datasets: list[dict], directory: Path) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    fig, ax = plt.subplots(figsize=(7.16, 3.5))
    positions, samples = [], []
    for position, item in enumerate(datasets, 1):
        values = [value / 1000 for value in item["workflow_duration_samples_ms"]]
        if values:
            positions.append(position)
            samples.append(values)
    boxes = ax.boxplot(
        samples,
        positions=positions,
        widths=0.55,
        patch_artist=True,
        showfliers=False,
        showmeans=True,
        meanprops={"marker": "D", "markerfacecolor": "white", "markeredgecolor": "black", "markersize": 4.5},
        medianprops={"color": "#D55E00", "linewidth": 1.5},
        boxprops={"edgecolor": "black", "linewidth": 0.6},
        whiskerprops={"color": "black", "linewidth": 0.6},
        capprops={"color": "black", "linewidth": 0.6},
    )
    if any(item["early_stopping"]["stopped_early"] for item in datasets):
        ax.text(1, -0.14, "Early stopping uses valid runs only",
                transform=ax.transAxes, ha="right", va="top", fontsize=6.3)
    for patch, position in zip(boxes["boxes"], positions):
        patch.set_facecolor(condition_color(datasets[position - 1]["condition"]))
        patch.set_alpha(0.72)
    top = max(value for values in samples for value in values)
    for position, values in zip(positions, samples):
        offsets = [((index % 5) - 2) * 0.035 for index in range(len(values))]
        ax.scatter(
            [position + offset for offset in offsets], values, s=8,
            facecolors="white", edgecolors="black", linewidths=0.35,
            alpha=0.75, zorder=3,
        )
    for position, item in enumerate(datasets, 1):
        if not item["workflow_duration_samples_ms"]:
            message = (f"Early stop\n0/{item['runs']['completed']} valid runs"
                       if item["early_stopping"]["stopped_early"] else
                       "No successful\nruns")
            ax.text(position, top * 0.04, message, ha="center", va="bottom", fontsize=6.5)
    ax.set_ylim(0, top * 1.08)
    ax.set_ylabel("Successful workflow duration (s)")
    duration_labels = [
        f"{label}\n(n={item['runs']['successful']})"
        for label, item in zip(short_labels(datasets), datasets)
    ]
    ax.set_xticks(range(1, len(datasets) + 1), duration_labels)
    ax.set_title("Workflow Timing Across Network Conditions")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(
        handles=[
            Line2D([], [], marker="D", color="black", markerfacecolor="white", linestyle="None", label="Mean"),
            Line2D([], [], color="#D55E00", linewidth=1.5, label="Median"),
        ],
        frameon=False, loc="upper left",
    )
    fig.tight_layout()
    save_figure(fig, directory, "02_workflow_duration")
    plt.close(fig)


def plot_failure_heatmap(datasets: list[dict], step_rows: list[dict], directory: Path) -> None:
    import matplotlib.pyplot as plt

    steps = list(datasets[0]["steps"])
    lookup = {(row["condition"], row["step_name"]): row for row in step_rows}
    matrix, annotations = [], []
    for item in datasets:
        values, labels = [], []
        for step in steps:
            row = lookup[(item["condition"], step)]
            if not row["attempted"]:
                values.append(math.nan)
                labels.append("—")
            else:
                values.append(row["failed"] / row["attempted"] * 100)
                labels.append("" if row["failed"] == 0 else f"{row['failed']}/{row['attempted']}")
        matrix.append(values)
        annotations.append(labels)
    cmap = plt.get_cmap("YlOrRd").copy()
    cmap.set_bad("#dddddd")
    fig, ax = plt.subplots(figsize=(7.16, 3.15))
    image = ax.imshow(matrix, aspect="auto", cmap=cmap, vmin=0, vmax=100)
    for row_index, row in enumerate(annotations):
        for column_index, label in enumerate(row):
            value = matrix[row_index][column_index]
            color = "white" if not math.isnan(value) and value >= 65 else "black"
            ax.text(column_index, row_index, label, ha="center", va="center", fontsize=5.5, color=color)
    ax.set_yticks(range(len(datasets)), short_labels(datasets))
    ax.set_xticks(range(len(steps)), step_axis_labels(steps), rotation=40, ha="right")
    ax.set_title("Step Failure Rates Across Network Conditions")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.022, pad=0.02)
    colorbar.set_label("Failure rate (%)")
    fig.tight_layout()
    save_figure(fig, directory, "03_step_failures")
    plt.close(fig)


def plot_step_slowdown(
    datasets: list[dict], step_rows: list[dict], directory: Path,
    reference_condition: str = "Average",
) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    steps = list(datasets[0]["steps"])
    columns = steps + ["Overall"]
    lookup = {(row["condition"], row["step_name"]): row for row in step_rows}
    reference = next(item for item in datasets if item["condition"] == reference_condition)
    reference_overall = reference["workflow_duration_ms"]["median"]
    matrix = []
    positive = []
    for item in datasets:
        row_values = []
        for step in steps:
            value = lookup[(item["condition"], step)]["median_slowdown_vs_reference"]
            numeric = math.nan if value is None or value <= 0 else float(value)
            row_values.append(numeric)
            if not math.isnan(numeric):
                positive.append(numeric)
        overall = ratio(item["workflow_duration_ms"]["median"], reference_overall)
        overall_numeric = math.nan if overall is None or overall <= 0 else float(overall)
        row_values.append(overall_numeric)
        if not math.isnan(overall_numeric):
            positive.append(overall_numeric)
        matrix.append(row_values)
    lower, upper = max(min(positive), 0.01), max(positive)
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("#dddddd")
    fig, ax = plt.subplots(figsize=(7.16, 3.15))
    image = ax.imshow(matrix, aspect="auto", cmap=cmap, norm=LogNorm(vmin=lower, vmax=upper))
    for row_index, row in enumerate(matrix):
        for column_index, value in enumerate(row):
            if math.isnan(value):
                label = "—"
            elif value < 1:
                label = f"{value:.2f}x"
            else:
                label = f"{value:.1f}x"
            color = "white" if not math.isnan(value) and image.norm(value) < 0.27 else "black"
            ax.text(column_index, row_index, label, ha="center", va="center", fontsize=5.2, color=color)
    ax.set_yticks(range(len(datasets)), short_labels(datasets))
    ax.set_xticks(
        range(len(columns)),
        step_axis_labels(steps) + ["Overall"],
        rotation=40,
        ha="right",
    )
    ax.axvline(len(columns) - 1.5, color="white", linewidth=1.4)
    ax.set_title("Median Timing Slowdown Across Network Conditions")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.022, pad=0.02)
    colorbar.set_label(f"Median / {reference_condition}")
    fig.tight_layout()
    save_figure(fig, directory, "04_step_slowdown")
    plt.close(fig)


def plot_navigation(
    datasets: list[dict], directory: Path, stem: str = "05_homepage_navigation"
) -> None:
    import matplotlib.pyplot as plt

    fields = [
        ("ttfb_ms", "TTFB", "o"),
        ("dom_content_loaded_ms", "DOMContentLoaded", "s"),
        ("page_load_ms", "Load", "^"),
    ]
    x = list(range(len(datasets)))
    fig, ax = plt.subplots(figsize=(7.16, 3.0))
    for field, label, marker in fields:
        values = []
        for item in datasets:
            sample = item["homepage_navigation_samples"][field]
            values.append(statistics.median(sample) / 1000 if sample else math.nan)
        color = {"TTFB": "#0072B2", "DOMContentLoaded": "#D55E00", "Load": "#009E73"}[label]
        ax.plot(x, values, color=color, marker=marker, markerfacecolor="white", label=label)
    ax.set_yscale("log")
    ax.set_ylabel("Median homepage timing (s, log scale)")
    ax.set_xticks(x, short_labels(datasets))
    ax.set_title("Homepage Navigation Across Network Conditions")
    ax.grid(axis="y", which="both", color="0.87")
    ax.legend(frameon=False, ncol=3, loc="upper left")
    fig.tight_layout()
    save_figure(fig, directory, stem)
    plt.close(fig)


def plot_timing_profile(
    datasets: list[dict],
    directory: Path,
    statistic: str,
    stem: str,
) -> None:
    import matplotlib.pyplot as plt

    steps = list(datasets[0]["steps"])
    x = list(range(len(steps) + 1))
    fig, ax = plt.subplots(figsize=(7.16, 3.6))
    markers = ["o", "s", "^", "D", "v", "P", "X"]
    for item, marker in zip(datasets, markers):
        values = [
            item["steps"].get(step, {}).get("duration_ms", {}).get(statistic)
            for step in steps
        ]
        values.append(item["workflow_duration_ms"].get(statistic))
        seconds = [value / 1000 if value is not None else math.nan for value in values]
        ax.plot(
            x, seconds,
            color=condition_color(item["condition"]),
            marker=marker,
            markersize=4,
            markerfacecolor="white",
            label=(item["condition"].replace(" baseline", "")
                   + (f" (early 0/{item['runs']['completed']})"
                      if item["early_stopping"]["stopped_early"] else "")),
        )
    ax.axvline(len(steps) - 0.5, color="0.6", linestyle="--", linewidth=0.8)
    ax.set_xticks(x, step_axis_labels(steps) + ["Overall"], rotation=40, ha="right")
    label = statistic.capitalize()
    ax.set_ylabel(f"{label} observed duration (s)")
    ax.set_title(f"{label} Timing Profile Across Network Conditions")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=4, loc="upper left")
    fig.tight_layout()
    save_figure(fig, directory, stem)
    plt.close(fig)


def plot_overall_workflow_timing(
    datasets: list[dict], directory: Path, *, separate_baseline: bool = True,
    stem: str = "08_overall_workflow_timing",
) -> None:
    import matplotlib.pyplot as plt

    x = list(range(len(datasets)))
    mean_seconds = [
        item["workflow_duration_ms"]["mean"] / 1000
        if item["workflow_duration_ms"]["mean"] is not None else math.nan
        for item in datasets
    ]
    median_seconds = [
        item["workflow_duration_ms"]["median"] / 1000
        if item["workflow_duration_ms"]["median"] is not None else math.nan
        for item in datasets
    ]
    fig, ax = plt.subplots(figsize=(7.16, 3.4))
    ax.plot(x, mean_seconds, color="#0072B2", marker="D", markersize=5,
            markerfacecolor="white", linewidth=1.6, label="Mean")
    ax.plot(x, median_seconds, color="#D55E00", marker="o", markersize=5,
            markerfacecolor="white", linewidth=1.6, label="Median")
    finite = [value for value in mean_seconds + median_seconds if not math.isnan(value)]
    offset = max(finite) * 0.025 if finite else 1
    for position, (mean_value, median_value) in enumerate(zip(mean_seconds, median_seconds)):
        if math.isnan(mean_value) and math.isnan(median_value):
            item = datasets[position]
            message = (f"Early stop\n0/{item['runs']['completed']} valid runs"
                       if item["early_stopping"]["stopped_early"] else
                       "No successful\nworkflows")
            ax.text(position, offset, message, ha="center", va="bottom", fontsize=6.5)
            continue
        ax.text(position, mean_value + offset, f"{mean_value:.1f}", color="#0072B2",
                ha="center", va="bottom", fontsize=6.3)
        ax.text(position, max(0, median_value - offset), f"{median_value:.1f}", color="#D55E00",
                ha="center", va="top", fontsize=6.3)
    if separate_baseline:
        ax.axvline(0.5, color="0.6", linestyle="--", linewidth=0.8)
    ax.set_xticks(x, short_labels(datasets))
    ax.set_ylabel("Successful workflow duration (s)")
    ax.set_title("Overall Workflow Timing Across Network Conditions")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=2, loc="upper left")
    fig.tight_layout()
    save_figure(fig, directory, stem)
    plt.close(fig)


def plot_overall_slowdown(
    condition_rows: list[dict], directory: Path, reference_condition: str = "Average"
) -> None:
    import matplotlib.pyplot as plt

    x = list(range(len(condition_rows)))
    means = [row["mean_slowdown_vs_reference"] or math.nan for row in condition_rows]
    medians = [row["median_slowdown_vs_reference"] or math.nan for row in condition_rows]
    fig, ax = plt.subplots(figsize=(7.16, 3.35))
    width = 0.34
    mean_bars = ax.bar(
        [value - width / 2 for value in x], means, width,
        color="#0072B2", edgecolor="black", linewidth=0.45, label=f"Mean / {reference_condition}",
    )
    median_bars = ax.bar(
        [value + width / 2 for value in x], medians, width,
        color="#E69F00", edgecolor="black", linewidth=0.45, label=f"Median / {reference_condition}",
    )
    for bars, values in ((mean_bars, means), (median_bars, medians)):
        for bar, value in zip(bars, values):
            if not math.isnan(value):
                ax.text(bar.get_x() + bar.get_width() / 2, value + 0.07, f"{value:.2f}x",
                        ha="center", va="bottom", fontsize=6.2)
    for position, (mean_value, median_value) in enumerate(zip(means, medians)):
        if math.isnan(mean_value) and math.isnan(median_value):
            ax.text(position, 0.08, "N/A", ha="center", va="bottom", fontsize=6.5)
    ax.axhline(1, color="0.35", linestyle="--", linewidth=0.9,
               label=f"{reference_condition} reference")
    ax.axvline(0.5, color="0.65", linestyle=":", linewidth=0.8)
    ax.set_xticks(x, condition_axis_labels(condition_rows))
    ax.set_ylabel(f"Slowdown relative to {reference_condition} (×)")
    ax.set_title("Overall Workflow Slowdown Across Network Conditions")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    fig.tight_layout()
    stem = ("09_overall_slowdown_vs_average" if reference_condition == "Average"
            else "09_overall_slowdown_vs_reference")
    save_figure(fig, directory, stem)
    plt.close(fig)


def condition_axis_labels(condition_rows: list[dict]) -> list[str]:
    labels = []
    for row in condition_rows:
        label = {"IIT baseline": "IIT", "Moderately degraded": "Moderately\ndegraded"}.get(
            row["condition"], row["condition"]
        )
        if row["stopped_early"]:
            label += f"\nEarly stop 0/{row['completed_runs']}"
        labels.append(label)
    return labels


def plot_request_activity(
    condition_rows: list[dict], directory: Path, *, separate_baseline: bool = True,
    stem: str = "10_request_activity",
) -> None:
    import matplotlib.pyplot as plt

    x = list(range(len(condition_rows)))
    initiated = [
        row["mean_requests"] if row["mean_requests"] is not None else math.nan
        for row in condition_rows
    ]
    completed = [
        row["mean_transport_completed_requests"]
        if row["mean_transport_completed_requests"] is not None else math.nan
        for row in condition_rows
    ]
    failed = [
        row["mean_failed_requests"]
        if row["mean_failed_requests"] is not None else math.nan
        for row in condition_rows
    ]
    http_errors = [
        row["mean_http_errors"]
        if row["mean_http_errors"] is not None else math.nan
        for row in condition_rows
    ]
    fig, (volume_ax, error_ax) = plt.subplots(
        2, 1, figsize=(7.16, 5.2), sharex=True, layout="constrained"
    )
    width = 0.34
    initiated_bars = volume_ax.bar(
        [value - width / 2 for value in x], initiated, width,
        color="#4E79A7", edgecolor="black", linewidth=0.45, label="Initiated",
    )
    completed_bars = volume_ax.bar(
        [value + width / 2 for value in x], completed, width,
        color="#59A14F", edgecolor="black", linewidth=0.45,
        label="Completion proxy (initiated − failed)",
    )
    volume_ax.set_ylabel("Mean requests per run")
    volume_ax.set_title("Request Volume and Outcomes Across Network Conditions")
    volume_ax.grid(axis="y", color="0.87")
    volume_ax.set_axisbelow(True)
    volume_ax.legend(frameon=False, ncol=2, loc="lower left")
    volume_offset = max(initiated) * 0.018
    for bars, values in ((initiated_bars, initiated), (completed_bars, completed)):
        for bar, value in zip(bars, values):
            if not math.isnan(value):
                volume_ax.text(
                    bar.get_x() + bar.get_width() / 2, value + volume_offset,
                    f"{value:.1f}", ha="center", va="bottom", fontsize=5.8,
                )
    failed_bars = error_ax.bar(
        [value - width / 2 for value in x], failed, width,
        color="#E15759", edgecolor="black", linewidth=0.45, label="Transport failures",
    )
    http_bars = error_ax.bar(
        [value + width / 2 for value in x], http_errors, width,
        color="#F28E2B", edgecolor="black", linewidth=0.45, label="HTTP error responses",
    )
    error_ax.set_ylabel("Mean errors per run")
    error_ax.set_xticks(x, condition_axis_labels(condition_rows))
    error_ax.grid(axis="y", color="0.87")
    error_ax.set_axisbelow(True)
    error_ax.legend(frameon=False, ncol=2, loc="upper left")
    error_values = [value for value in failed + http_errors if not math.isnan(value)]
    error_offset = max(error_values) * 0.025 if error_values and max(error_values) else 0.1
    for bars, values, rate_key in (
        (failed_bars, failed, "request_completion_rate"),
        (http_bars, http_errors, "http_non_error_rate"),
    ):
        for bar, value, row in zip(bars, values, condition_rows):
            if math.isnan(value):
                continue
            error_rate = 1 - row[rate_key] if row[rate_key] is not None else None
            label = f"{value:.1f}\n({fmt_percent(error_rate)})"
            error_ax.text(
                bar.get_x() + bar.get_width() / 2, value + error_offset,
                label, ha="center", va="bottom", fontsize=5.7,
            )
    if separate_baseline:
        for ax in (volume_ax, error_ax):
            ax.axvline(0.5, color="0.6", linestyle="--", linewidth=0.8)
    save_figure(fig, directory, stem)
    plt.close(fig)


def plot_request_duration(
    condition_rows: list[dict], directory: Path, *, separate_baseline: bool = True,
    stem: str = "11_request_duration",
) -> None:
    import matplotlib.pyplot as plt

    x = list(range(len(condition_rows)))
    latency = [
        row["mean_request_duration_ms"] / 1000
        if row["mean_request_duration_ms"] is not None else math.nan
        for row in condition_rows
    ]
    fig, ax = plt.subplots(figsize=(7.16, 3.4))
    ax.plot(
        x, latency, color="#0072B2", linewidth=1.6, marker="o", markersize=6,
        markerfacecolor="white",
    )
    finite = [value for value in latency if not math.isnan(value)]
    offset = max(finite) * 0.025 if finite else 1
    for position, (value, row) in enumerate(zip(latency, condition_rows)):
        if math.isnan(value):
            continue
        ax.scatter(position, value, color=condition_color(row["condition"]),
                   edgecolor="black", linewidth=0.45, s=36, zorder=3)
        ax.text(position, value + offset, f"{value:.2f} s", ha="center", va="bottom", fontsize=6.5)
    if separate_baseline:
        ax.axvline(0.5, color="0.6", linestyle="--", linewidth=0.8)
    ax.set_xticks(x, condition_axis_labels(condition_rows))
    ax.set_ylabel("Mean request duration (s)")
    ax.set_title("Mean Request Duration Across Network Conditions")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    fig.tight_layout()
    save_figure(fig, directory, stem)
    plt.close(fig)


def print_overview(
    portal: str, rows: list[dict], output: Path, reference_condition: str = "Average"
) -> None:
    print(f"\n{portal} portal study")
    print("=" * 120)
    print(
        f"{'Condition':<22} {'Success':>9} {'Rate':>8} {'Mean':>11} {'Median':>11} "
        f"{'Mean/IIT':>10} {'Med/IIT':>10} {'Mean/Ref':>10} {'Med/Ref':>10}"
    )
    print("-" * 120)
    for row in rows:
        success = f"{row['successful_runs']}/{row['completed_runs']}"
        if row["stopped_early"]:
            success += "†"
        print(
            f"{row['condition']:<22} {success:>9} {row['success_rate'] * 100:>7.0f}% "
            f"{fmt_seconds(row['mean_duration_ms']):>11} {fmt_seconds(row['median_duration_ms']):>11} "
            f"{fmt_ratio(row['mean_slowdown_vs_iit']):>10} {fmt_ratio(row['median_slowdown_vs_iit']):>10} "
            f"{fmt_ratio(row['mean_slowdown_vs_reference']):>10} {fmt_ratio(row['median_slowdown_vs_reference']):>10}"
        )
    print("=" * 120)
    if any(row["stopped_early"] for row in rows):
        print("† Early stopping after zero successes; denominator is the number of valid runs.")
    print(f"JSON: {output / 'study_summary.json'}")
    print(f"CSV: {output / 'study_summary.csv'}")
    print(f"Figures: {output / 'figures'}")


def print_peer_overview(portal: str, rows: list[dict], output: Path) -> None:
    print(f"\n{portal} K-means profile study")
    print("=" * 78)
    print(f"{'Profile':<12} {'Success':>10} {'Rate':>9} {'Mean':>14} {'Median':>14}")
    print("-" * 78)
    for row in rows:
        success = f"{row['successful_runs']}/{row['completed_runs']}"
        if row["stopped_early"]:
            success += "†"
        print(
            f"{row['condition']:<12} {success:>10} {row['success_rate'] * 100:>8.0f}% "
            f"{fmt_seconds(row['mean_duration_ms']):>14} "
            f"{fmt_seconds(row['median_duration_ms']):>14}"
        )
    print("=" * 78)
    if any(row["stopped_early"] for row in rows):
        print("† Early stopping after zero successes; denominator is the number of valid runs.")
    print(f"JSON: {output / 'study_summary.json'}")
    print(f"CSV: {output / 'study_summary.csv'}")
    print(f"Figures: {output / 'figures'}")


def analyze_controlled_profiles(
    controlled_directory: Path,
    output: Optional[Path] = None,
) -> Path:
    """Analyze controlled profiles as peers, without baseline/reference comparisons."""
    portal, datasets, verification = load_controlled_study(controlled_directory)
    output_directory = output or controlled_directory / "analysis"
    figures_directory = output_directory / "figures"
    figures_directory.mkdir(parents=True, exist_ok=True)
    for obsolete_pattern in ("*.png", "*.pdf"):
        for obsolete in figures_directory.glob(obsolete_pattern):
            obsolete.unlink()
    (output_directory / "study_report.md").unlink(missing_ok=True)

    condition_rows = build_condition_rows(datasets, reference_condition=None)
    step_rows = build_step_rows(datasets, reference_condition=None)
    for row in condition_rows:
        for key in (
            "mean_slowdown_vs_iit", "median_slowdown_vs_iit",
            "mean_slowdown_vs_average", "median_slowdown_vs_average",
            "mean_slowdown_vs_reference", "median_slowdown_vs_reference",
        ):
            row.pop(key, None)
    for row in step_rows:
        for key in (
            "median_slowdown_vs_iit", "median_slowdown_vs_average",
            "median_slowdown_vs_reference",
        ):
            row.pop(key, None)
    failures = failure_rows(datasets)

    plot_style()
    plot_reliability(datasets, figures_directory)
    plot_workflow_duration(datasets, figures_directory)
    plot_failure_heatmap(datasets, step_rows, figures_directory)
    plot_navigation(datasets, figures_directory, "04_homepage_navigation")
    plot_timing_profile(datasets, figures_directory, "median", "05_median_timing_profile")
    plot_timing_profile(datasets, figures_directory, "mean", "06_mean_timing_profile")
    plot_overall_workflow_timing(
        datasets, figures_directory, separate_baseline=False,
        stem="07_overall_workflow_timing",
    )
    plot_request_activity(
        condition_rows, figures_directory, separate_baseline=False,
        stem="08_request_activity",
    )
    plot_request_duration(
        condition_rows, figures_directory, separate_baseline=False,
        stem="09_request_duration",
    )

    write_csv(output_directory / "study_summary.csv", condition_rows)
    structured = {
        "portal": portal,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": {"controlled": str(controlled_directory.resolve())},
        "comparison_policy": {
            "profiles": "D1, D2, D3, U1, and U2 are reported as peer controlled profiles.",
            "baseline": "No IIT baseline is included.",
            "reference_condition": None,
            "relative_slowdown": "Not calculated because no profile is designated as a reference.",
            "duration_population": "Successful workflows and successful steps only.",
        },
        "integrity_audit": verification,
        "findings": peer_profile_findings(condition_rows, failures),
        "conditions": condition_rows,
        "failures": failures,
        "steps": step_rows,
        "homepage_navigation": [
            {"condition": item["condition"], **item["homepage_navigation"]}
            for item in datasets
        ],
    }
    (output_directory / "study_summary.json").write_text(json.dumps(structured, indent=2) + "\n")
    print_peer_overview(portal, condition_rows, output_directory)
    return output_directory


def analyze(
    baseline_directory: Path,
    controlled_directory: Path,
    output: Optional[Path],
    reference_condition: str = "Average",
) -> Path:
    portal, datasets, verification = load_study(
        baseline_directory, controlled_directory, reference_condition
    )
    output_directory = output or controlled_directory / "analysis"
    figures_directory = output_directory / "figures"
    figures_directory.mkdir(parents=True, exist_ok=True)
    for obsolete_pattern in ("*.png", "*.pdf"):
        for obsolete in figures_directory.glob(obsolete_pattern):
            obsolete.unlink()
    (output_directory / "study_report.md").unlink(missing_ok=True)

    condition_rows = build_condition_rows(datasets, reference_condition)
    step_rows = build_step_rows(datasets, reference_condition)
    failures = failure_rows(datasets)
    generated_findings = findings(condition_rows, failures, reference_condition)

    plot_style()
    plot_reliability(datasets, figures_directory)
    plot_workflow_duration(datasets, figures_directory)
    plot_failure_heatmap(datasets, step_rows, figures_directory)
    plot_step_slowdown(datasets, step_rows, figures_directory, reference_condition)
    plot_navigation(datasets, figures_directory)
    plot_timing_profile(datasets, figures_directory, "median", "06_median_timing_profile")
    plot_timing_profile(datasets, figures_directory, "mean", "07_mean_timing_profile")
    plot_overall_workflow_timing(datasets, figures_directory)
    plot_overall_slowdown(condition_rows, figures_directory, reference_condition)
    plot_request_activity(condition_rows, figures_directory)
    plot_request_duration(condition_rows, figures_directory)

    write_csv(output_directory / "study_summary.csv", condition_rows)
    structured = {
        "portal": portal,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": {
            "baseline": str(baseline_directory.resolve()),
            "controlled": str(controlled_directory.resolve()),
        },
        "reference_policy": {
            "iit_comparison": (
                f"Controlled {reference_condition} is compared with the unshaped IIT baseline."
            ),
            "controlled_comparison": (
                f"Controlled conditions are compared with controlled {reference_condition}."
            ),
            "controlled_reference_condition": reference_condition,
            "duration_population": "Successful workflows and successful steps only.",
            "early_stopping": (
                "Conditions with zero successes after 30 valid runs may stop early when the "
                "requested N exceeds 30; percentages always retain their observed denominator."
            ),
        },
        "integrity_audit": verification,
        "findings": generated_findings,
        "conditions": condition_rows,
        "failures": failures,
        "steps": step_rows,
        "homepage_navigation": [
            {"condition": item["condition"], **item["homepage_navigation"]}
            for item in datasets
        ],
    }
    (output_directory / "study_summary.json").write_text(json.dumps(structured, indent=2) + "\n")
    print_overview(portal, condition_rows, output_directory, reference_condition)
    return output_directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Completed baseline experiment directory")
    parser.add_argument("--controlled", type=Path, required=True, help="Completed controlled batch directory")
    parser.add_argument("--output", type=Path, help="Output directory (default: CONTROLLED/analysis)")
    parser.add_argument("--reference-condition", default="Average",
                        help="Controlled condition used as the within-study timing reference")
    args = parser.parse_args()
    try:
        analyze(args.baseline, args.controlled, args.output, args.reference_condition)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
