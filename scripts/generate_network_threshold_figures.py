"""Generate threshold plots and workflow-step documentation from a saved study."""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import tempfile
from datetime import datetime
from pathlib import Path
from textwrap import shorten


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STUDY = (
    ROOT / "results_threshold_profiles"
    / "adaptive-threshold__all-portals__both__n005__2026-11-06_10-46-56"
)
DEFAULT_OUTPUT = ROOT / "ntw_thr"
DEFAULT_KMEANS_RESULTS = ROOT / "results_kmean_profiles"
PORTALS = (
    "myscheme", "agmarknet", "jjm_citizen_corner",
    "pmfby", "janaushadhi", "diksha",
)
PORTAL_NAMES = {
    "myscheme": "myScheme",
    "agmarknet": "Agmarknet",
    "jjm_citizen_corner": "JJM",
    "pmfby": "PMFBY",
    "janaushadhi": "Janaushadhi",
    "diksha": "DIKSHA",
}
PORTAL_COLORS = {
    "myscheme": "#D55E00",
    "agmarknet": "#0072B2",
    "jjm_citizen_corner": "#CC79A7",
    "pmfby": "#56B4E9",
    "janaushadhi": "#009E73",
    "diksha": "#E69F00",
}
PROFILES = ("P50", "P25", "P20", "P10", "P5", "P1")
KMEANS_PROFILES = ("D1", "D2", "D3", "U1", "U2")
KMEANS_PROFILE_NAMES = {
    "D1": "Higher-performing download",
    "D2": "Throughput-constrained download",
    "D3": "Loss-affected download",
    "U1": "Higher-performing upload",
    "U2": "Throughput-constrained upload",
}

STEP_DUTIES = {
    "myscheme": [
        ("open_homepage", "Open myScheme and wait for the Find Schemes entry point.", "Find Schemes For You button is visible."),
        ("start_discovery", "Start the recommendation questionnaire; allow bounded client hydration/retries.", "Gender answer option becomes visible."),
        ("select_gender", "Choose the configured gender.", "Age combobox becomes available."),
        ("select_age", "Choose the configured age and advance the questionnaire.", "Next combobox/question is available."),
        ("select_state", "Choose the configured state and advance.", "Configured location option is visible."),
        ("select_location", "Choose the configured district/location and advance.", "Category option is visible."),
        ("select_category", "Choose the configured category/caste and advance.", "Disability question is visible."),
        ("select_disability", "Answer the disability question.", "Minority question is visible."),
        ("select_minority", "Answer the minority question and advance.", "Student question is visible."),
        ("select_student", "Answer the student question and advance.", "Below-poverty-line (BPL) question is visible."),
        ("select_bpl", "Answer the BPL question.", "Family-income field is visible."),
        ("submit_answers", "Enter configured family and guardian incomes, then submit the questionnaire.", "First recommended scheme is visible."),
        ("open_recommended_scheme", "Open the first recommended scheme.", "Navigation completes and the destination page is available."),
    ],
    "agmarknet": [
        ("open_homepage", "Open AGMARKNET and wait for the state-filter control.", "State-filter button is visible."),
        ("open_state_filter", "Open the state filter.", "All States option is visible."),
        ("clear_all_states", "Choose All States to clear the preselected state set.", "State checkbox is available."),
        ("select_state", "Select the first state checkbox after clearing the defaults.", "Fetch button is visible."),
        ("submit_query", "Submit the state query.", "Expected CAPTCHA/error-boundary response is visible."),
    ],
    "jjm_citizen_corner": [
        ("open_homepage", "Open JJM Citizen Corner.", "State selector is visible."),
        ("select_state", "Select the configured state and wait for its district option to load.", "Configured district option is attached."),
        ("select_district", "Select the configured district.", "Village autocomplete input is available."),
        ("search_village", "Type the configured village query with sequential key events.", "Village autocomplete table appears."),
        ("select_village_suggestion", "Click the first visible autocomplete suggestion.", "Village input is populated and Show button is available."),
        ("submit_show", "Submit the selected village with Show.", "Show action completes."),
    ],
    "pmfby": [
        ("open_homepage", "Open PMFBY and wait for Calculate Now.", "Calculate Now button is visible."),
        ("open_calculator", "Open the premium calculator.", "Season selector is visible."),
        ("select_season", "Select the configured season.", "Year selector is available."),
        ("select_year", "Select the configured crop year.", "Scheme selector is available."),
        ("select_scheme", "Select the configured insurance scheme.", "State selector is available."),
        ("select_state", "Select the configured state.", "District selector is available."),
        ("select_district", "Select the configured district.", "Crop selector is available."),
        ("select_crop", "Select the configured crop.", "Area input is available."),
        ("enter_area", "Enter the configured cultivated area in hectares.", "Check Premium button is available."),
        ("calculate_premium", "Submit the premium calculation.", "Farmer premium result is visible."),
    ],
    "janaushadhi": [
        ("open_homepage", "Open the Jan Aushadhi portal.", "Locate Kendra button is visible."),
        ("open_locate_kendra", "Dismiss the optional alert if present, then open Locate Kendra.", "State selector is available."),
        ("select_state", "Select the configured state.", "District selector is available."),
        ("select_district", "Select the configured district.", "PIN-code input is available."),
        ("enter_pin_code", "Enter the configured PIN code.", "Search button is available."),
        ("search", "Submit the Kendra search and allow results to settle.", "Search completes; page body remains available."),
    ],
    "diksha": [
        ("open_homepage", "Open DIKSHA using the configured persistent Chromium profile.", "Login / Register link is visible."),
        ("click_login_register", "Click Login / Register to enter the saved-session learning portal.", "Board selector is expected to appear; this is where recent runs failed when the login page appeared."),
        ("open_board_select", "Open the board selector.", "CBSE option is visible."),
        ("select_board", "Choose CBSE.", "Medium selector is available."),
        ("open_medium_select", "Open the medium selector.", "English option is visible."),
        ("select_medium", "Choose English.", "Class selector is available."),
        ("open_class_select", "Open the class selector.", "Configured class option is visible."),
        ("select_class", "Choose the configured class.", "Subject selector is available."),
        ("open_subject_select", "Open the subject selector.", "Configured subject option is visible."),
        ("select_subject", "Choose the configured subject.", "Content-type selector is available; current measured workflow ends at this state."),
    ],
}


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Required analysis input is missing: {path}")
    return json.loads(path.read_text())


def configure_matplotlib() -> None:
    cache = Path(tempfile.gettempdir()) / "gov-portal-network-study-matplotlib"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(cache))
    import matplotlib as mpl

    mpl.use("Agg")
    mpl.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.fontsize": 9,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    })


def save_figure(fig, path: Path) -> None:
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def scenario_summary(study: Path, result: dict) -> tuple[dict, dict]:
    batch = study / result["relative_directory"]
    manifest = load_json(batch / "batch_manifest.json")
    if len(manifest["scenarios"]) != 1:
        raise ValueError(f"Expected one scenario batch: {batch}")
    record = manifest["scenarios"][0]
    summary = load_json(batch / record["relative_directory"] / "summary.json")
    return summary, manifest


def load_threshold_inputs(study: Path, output: Path) -> tuple[dict, dict, dict]:
    consolidated = load_json(study / "consolidated_results.json")
    if consolidated.get("status") != "completed":
        raise ValueError("Source threshold study is not completed")
    metadata = load_json(study / "study_manifest.json")
    results = [row for row in consolidated["profiles"] if row["status"] == "completed"]
    ranges = load_json(study / "threshold_bounds.json")["bounds"]
    output.mkdir(parents=True, exist_ok=True)
    return {
        "results": results,
        "ranges": ranges,
        "metadata": metadata,
    }, consolidated, metadata


def outcome_grid(results: list[dict]) -> tuple[list[str], list[list[float]], list[list[str]]]:
    usable = [row for row in results if row["layer"] == 1 and row["profile"] in PROFILES]
    grid, annotations = [], []
    for portal in PORTALS:
        for direction in ("download", "upload"):
            values, labels = [], []
            for profile in PROFILES:
                row = next((item for item in usable
                            if item["portal"] == portal
                            and item["direction"] == direction
                            and item["profile"] == profile), None)
                if row is None:
                    values.append(float("nan"))
                    labels.append("—")
                else:
                    completed = int(row["completed_runs"])
                    values.append(float(row["successful_runs"]) / max(1, completed))
                    labels.append(f"{int(row['successful_runs'])}/{completed}")
            grid.append(values)
            annotations.append(labels)
    labels = [f"{PORTAL_NAMES[portal]} {direction}"
              for portal in PORTALS for direction in ("download", "upload")]
    return labels, grid, annotations


def plot_coarse_reliability(results: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    labels, grid, annotations = outcome_grid(results)
    values = np.asarray(grid)
    fig, ax = plt.subplots(figsize=(12.0, 7.0))
    image = ax.imshow(values, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    for row in range(values.shape[0]):
        for col in range(values.shape[1]):
            if np.isfinite(values[row, col]):
                color = "white" if values[row, col] < 0.25 or values[row, col] > 0.8 else "black"
                ax.text(col, row, annotations[row][col], ha="center", va="center",
                        fontsize=9, color=color)
    ax.set_xticks(range(len(PROFILES)), PROFILES, fontsize=10)
    ax.set_yticks(range(len(labels)), labels, fontsize=10)
    ax.set_xlabel("Coarse profile (P50 best to P1 worst)")
    ax.set_title("Coarse-Profile Workflow Success by Portal and Direction")
    colorbar = fig.colorbar(image, ax=ax, pad=0.015)
    colorbar.set_label("Successful workflows / completed workflows")
    ax.text(0.995, -0.13,
            "Cell labels are successful/completed workflows; empty cells were not tested.",
            transform=ax.transAxes, ha="right", va="top", fontsize=9)
    fig.tight_layout()
    path = output / "01_coarse_profile_success_heatmap.png"
    save_figure(fig, path)
    return path


def _summary_cache(study: Path, results: list[dict]) -> dict[str, dict]:
    summaries = {}
    for result in results:
        relative_directory = result["relative_directory"]
        if relative_directory not in summaries:
            summaries[relative_directory] = scenario_summary(study, result)[0]
    return summaries


def _workflow_stat_ms(
    summary: dict, metric: str = "duration_ms", statistic: str = "mean",
) -> float | None:
    value = summary.get("workflow", {}).get(metric, {}).get(statistic)
    return float(value) if value is not None else None


def _profile_runtime_records(study: Path, results: list[dict]) -> list[dict]:
    summaries = _summary_cache(study, results)
    records = []
    for result in results:
        summary = summaries[result["relative_directory"]]
        runs = summary.get("runs", {})
        records.append({
            **result,
            "attempts": int(runs.get("completed", result.get("completed_runs", 0))),
            "successful_workflows": int(runs.get("successful", result.get("successful_runs", 0))),
            "failed_workflows": int(runs.get("failed", 0)),
            "successful_mean_ms": _workflow_stat_ms(summary),
            "successful_median_ms": _workflow_stat_ms(summary, statistic="median"),
            "failed_elapsed_mean_ms": _workflow_stat_ms(summary, "failed_elapsed_ms"),
        })
    return records


def write_flow_completion_table(
    records: list[dict], output: Path,
) -> tuple[Path, Path, Path]:
    profile_order = (*PROFILES, "R1", "R2", "R3")
    rows = []
    for record in records:
        rows.append({
            "portal": record["portal"],
            "direction": record["direction"],
            "layer": record["layer"],
            "profile": record["profile"],
            "throughput_mbps": record["throughput_mbps"],
            "successful_workflows": record["successful_workflows"],
            "completed_workflows": record["attempts"],
            "mean_successful_flow_seconds": (
                record["successful_mean_ms"] / 1000
                if record["successful_mean_ms"] is not None else None
            ),
            "median_successful_flow_seconds": (
                record["successful_median_ms"] / 1000
                if record["successful_median_ms"] is not None else None
            ),
        })
    csv_path = output / "flow_completion_times.csv"
    with csv_path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    markdown_path = output / "flow_completion_times.md"
    lines = [
        "# Mean end-to-end flow completion time",
        "",
        "Each cell is mean seconds among successful workflows (successful/completed). "
        "Failed attempts are not included in the mean; N/A means no successful workflow. "
        "P profiles are the coarse scan; R profiles are adaptive refinements.",
        "",
        "| Portal | Direction | " + " | ".join(profile_order) + " |",
        "| --- | --- | " + " | ".join("---:" for _ in profile_order) + " |",
    ]
    for portal in PORTALS:
        for direction in ("download", "upload"):
            cells = []
            for profile in profile_order:
                record = next((
                    row for row in rows
                    if row["portal"] == portal
                    and row["direction"] == direction
                    and row["profile"] == profile
                ), None)
                if record is None:
                    cells.append("—")
                elif record["mean_successful_flow_seconds"] is None:
                    cells.append(
                        f"N/A ({record['successful_workflows']}/{record['completed_workflows']})"
                    )
                else:
                    cells.append(
                        f"{record['mean_successful_flow_seconds']:.1f} "
                        f"({record['successful_workflows']}/{record['completed_workflows']})"
                    )
            lines.append(
                f"| {PORTAL_NAMES[portal]} | {direction.title()} | "
                + " | ".join(cells) + " |"
            )
    markdown_path.write_text("\n".join(lines) + "\n")
    text_path = output / "flow_completion_times.txt"
    text_lines = [
        "MEAN END-TO-END FLOW COMPLETION TIME (SECONDS)",
        "Each cell: mean among successful workflows (successful/completed).",
        "Failed attempts are excluded; N/A means no successful workflow; -- means not tested.",
        "",
        f"{'Portal':<14} {'Direction':<9}" + "".join(f"{profile:>18}" for profile in profile_order),
        "-" * (23 + 18 * len(profile_order)),
    ]
    for line in lines[5:]:
        columns = [cell.strip() for cell in line.strip("|").split("|")]
        if columns[0] in {"Portal", "myScheme", "Agmarknet", "JJM", "PMFBY", "Janaushadhi", "DIKSHA"}:
            if columns[0] == "Portal":
                continue
            text_lines.append(
                f"{columns[0]:<14} {columns[1]:<9}"
                + "".join(f"{cell:>18}" for cell in columns[2:])
            )
    text_path.write_text("\n".join(text_lines) + "\n")
    return csv_path, markdown_path, text_path


def plot_adaptive_flow_profiles(records: list[dict], output: Path) -> list[Path]:
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    output.mkdir(parents=True, exist_ok=True)
    paths = []
    for portal in PORTALS:
        fig, axes = plt.subplots(1, 2, figsize=(14.0, 6.4), squeeze=False)
        for column, direction in enumerate(("download", "upload")):
            ax = axes[0, column]
            profile_rows = [
                row for row in records
                if row["portal"] == portal and row["direction"] == direction
            ]
            profile_rows.sort(key=lambda row: float(row["throughput_mbps"]))
            valid = [row for row in profile_rows if row["successful_mean_ms"] is not None]
            if not valid:
                ax.text(
                    0.5, 0.5, "No successful workflows",
                    ha="center", va="center", transform=ax.transAxes,
                )
                ax.set_axis_off()
                continue
            x_by_profile = {
                (row["layer"], row["profile"]): index
                for index, row in enumerate(profile_rows)
            }
            x = [x_by_profile[(row["layer"], row["profile"])] for row in valid]
            means = [float(row["successful_mean_ms"]) / 1000 for row in valid]
            medians = [float(row["successful_median_ms"]) / 1000 for row in valid]
            ax.plot(x, means, marker="o", linewidth=2.0, markersize=6,
                    color="#0072B2", label="Mean")
            ax.plot(x, medians, marker="s", linewidth=1.8, markersize=5,
                    linestyle="--", color="#D55E00", label="Median")
            for index, row in enumerate(valid):
                offset = 8 if index % 2 == 0 else -15
                ax.annotate(
                    f"n={row['successful_workflows']}",
                    (x[index], means[index]),
                    xytext=(0, offset), textcoords="offset points",
                    ha="center", va="bottom" if offset > 0 else "top",
                    fontsize=8,
                )
            ax.set_xticks(
                range(len(profile_rows)),
                [row["profile"] for row in profile_rows],
                fontsize=8.5,
            )
            ax.set_xlabel(f"Network profile (ordered by {direction} throughput, high to low)")
            ax.set_ylabel("End-to-end successful flow time (s)")
            ax.set_title(direction.title())
            ax.yaxis.set_major_locator(MaxNLocator(nbins=7))
            ax.grid(color="0.86", linewidth=0.8)
            ax.set_axisbelow(True)
            ax.legend(frameon=False, loc="best")
        fig.suptitle(
            f"{PORTAL_NAMES[portal]}: End-to-End Flow Time Across Tested Network Profiles",
            fontsize=15,
        )
        fig.text(
            0.5, 0.015,
            "Each point uses successful workflows only; n labels show successful counts. "
            "Throughput values are in flow_completion_times.csv; P50–P1 are coarse and R1–R3 are refinements.",
            ha="center", fontsize=9,
        )
        fig.tight_layout(rect=(0, 0.06, 1, 0.92))
        path = output / f"flow_time_by_network_profile_{portal}.png"
        save_figure(fig, path)
        paths.append(path)
    return paths


def _aggregate_runtime(records: list[dict], *, portal: str, direction: str) -> dict:
    attempts = sum(row["attempts"] for row in records)
    successes = sum(row["successful_workflows"] for row in records)
    failures = sum(row["failed_workflows"] for row in records)
    successful_elapsed_ms = sum(
        row["successful_mean_ms"] * row["successful_workflows"]
        for row in records if row["successful_mean_ms"] is not None
    )
    failed_elapsed_ms = sum(
        row["failed_elapsed_mean_ms"] * row["failed_workflows"]
        for row in records if row["failed_elapsed_mean_ms"] is not None
    )
    total_elapsed_ms = successful_elapsed_ms + failed_elapsed_ms
    p50_rows = [row for row in records if row["layer"] == 1 and row["profile"] == "P50"]
    p50_successes = sum(row["successful_workflows"] for row in p50_rows)
    p50_elapsed_ms = sum(
        row["successful_mean_ms"] * row["successful_workflows"]
        for row in p50_rows if row["successful_mean_ms"] is not None
    )
    return {
        "portal": portal,
        "direction": direction,
        "profile_conditions": len(records),
        "attempts": attempts,
        "successful_workflows": successes,
        "failed_workflows": failures,
        "average_successful_flow_seconds": successful_elapsed_ms / successes / 1000 if successes else None,
        "average_elapsed_per_attempt_seconds": total_elapsed_ms / attempts / 1000 if attempts else None,
        "total_recorded_flow_elapsed_seconds": total_elapsed_ms / 1000,
        "p50_average_successful_flow_seconds": p50_elapsed_ms / p50_successes / 1000 if p50_successes else None,
        "p50_successful_workflows": p50_successes,
        "p50_attempts": sum(row["attempts"] for row in p50_rows),
    }


def collect_runtime_summary(study: Path, results: list[dict]) -> list[dict]:
    records = _profile_runtime_records(study, results)
    output = []
    for portal in PORTALS:
        for direction in ("download", "upload"):
            subset = [row for row in records if row["portal"] == portal and row["direction"] == direction]
            output.append(_aggregate_runtime(subset, portal=portal, direction=direction))
        subset = [row for row in records if row["portal"] == portal]
        output.append(_aggregate_runtime(subset, portal=portal, direction="both"))
    for direction in ("download", "upload"):
        subset = [row for row in records if row["direction"] == direction]
        output.append(_aggregate_runtime(subset, portal="ALL PORTALS", direction=direction))
    output.append(_aggregate_runtime(records, portal="ALL PORTALS", direction="both"))
    return output


def write_runtime_summary(rows: list[dict], output: Path) -> tuple[Path, Path]:
    csv_path = output / "portal_runtime_summary.csv"
    fields = list(rows[0])
    with csv_path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    both_rows = [row for row in rows if row["direction"] == "both"]
    text_path = output / "portal_runtime_summary.txt"
    lines = [
        "END-TO-END PORTAL WORKFLOW RUNTIME",
        "Average total flow time is measured from workflow start to workflow completion.",
        "P50 columns use successful flows only. All-profile elapsed includes failed attempts",
        "using their recorded elapsed time; totals exclude setup, pauses, and inter-run overhead.",
        "",
        f"{'Portal':<18} {'P50 DL s (n)':>15} {'P50 UL s (n)':>15} {'Attempts / pass':>18} "
        f"{'Mean attempt s':>16} {'Total flow min':>16}",
        "-" * 104,
    ]
    for row in both_rows:
        portal = row["portal"]
        down = next(item for item in rows if item["portal"] == portal and item["direction"] == "download")
        up = next(item for item in rows if item["portal"] == portal and item["direction"] == "upload")
        display_portal = PORTAL_NAMES.get(portal, portal)

        def display_p50(record: dict) -> str:
            mean = record["p50_average_successful_flow_seconds"]
            return f"{mean:.2f} ({record['p50_successful_workflows']})" if mean is not None else "N/A (0)"

        lines.append(
            f"{display_portal:<18} {display_p50(down):>15} {display_p50(up):>15} "
            f"{row['attempts']:>7} / {row['successful_workflows']:<9} "
            f"{row['average_elapsed_per_attempt_seconds']:>16.2f} "
            f"{row['total_recorded_flow_elapsed_seconds'] / 60:>16.2f}"
        )
    text_path.write_text("\n".join(lines) + "\n")
    return csv_path, text_path


def plot_p50_runtime_comparison(study: Path, results: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    summaries = _summary_cache(study, results)
    fig, ax = plt.subplots(figsize=(11.5, 5.5))
    y = list(range(len(PORTALS)))
    offsets = {"download": -0.16, "upload": 0.16}
    largest_value = 0.0
    for direction, marker in (("download", "o"), ("upload", "s")):
        for index, portal in enumerate(PORTALS):
            result = next((row for row in results if row["portal"] == portal
                           and row["direction"] == direction and row["layer"] == 1
                           and row["profile"] == "P50"), None)
            if result is None:
                continue
            summary = summaries[result["relative_directory"]]
            value = _workflow_stat_ms(summary)
            count = int(summary.get("runs", {}).get("successful", 0))
            if value is None:
                continue
            seconds = value / 1000
            largest_value = max(largest_value, seconds)
            ax.scatter(seconds, index + offsets[direction], marker=marker, s=45,
                       color=PORTAL_COLORS[portal], edgecolor="black", linewidth=0.4,
                       label=direction.title() if index == 0 else None, zorder=3)
            ax.annotate(f"{seconds:.1f}s (n={count})",
                        (seconds, index + offsets[direction]),
                        xytext=(7, 0), textcoords="offset points", va="center", fontsize=9)
    ax.set_xlim(0, largest_value * 1.18)
    ax.set_yticks(y, [PORTAL_NAMES[portal] for portal in PORTALS])
    ax.set_xlabel("Mean end-to-end workflow duration among successful P50 runs (seconds)")
    ax.set_ylabel("Portal")
    ax.set_title("Comparable P50 End-to-End Workflow Runtime")
    ax.grid(axis="x", color="0.88")
    ax.set_axisbelow(True)
    ax.legend(title="Direction")
    fig.tight_layout()
    path = output / "02_p50_total_flow_runtime.png"
    save_figure(fig, path)
    return path


def plot_threshold_brackets(ranges: list[dict], results: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, LogLocator

    portal_order = [portal for portal in PORTALS if portal != "diksha"]
    y_by_portal = {
        portal: len(portal_order) - index - 1
        for index, portal in enumerate(portal_order)
    }
    fig = plt.figure(figsize=(17.5, 12.5))
    grid = fig.add_gridspec(
        2, 2, height_ratios=(2.0, 1.3), hspace=0.34, wspace=0.20,
        left=0.075, right=0.985, top=0.875, bottom=0.07,
    )
    axes = [fig.add_subplot(grid[0, index]) for index in range(2)]
    table_axes = [fig.add_subplot(grid[1, index]) for index in range(2)]
    range_by_key = {
        (row["portal"], row["direction"]): row for row in ranges
    }
    refinement_by_key = {
        (row["portal"], row["direction"], row["profile"]): row
        for row in results
        if row["layer"] == 2
    }

    for ax, table_ax, direction in zip(
        axes, table_axes, ("download", "upload")
    ):
        direction_ranges = [
            range_by_key[(portal, direction)]
            for portal in portal_order
            if (portal, direction) in range_by_key
        ]
        positive_rates = [
            float(value)
            for row in direction_ranges
            for value in (
                row.get("failure_throughput_mbps"),
                row.get("success_throughput_mbps"),
            )
            if value is not None and float(value) > 0
        ]
        if not positive_rates:
            raise ValueError(f"No positive threshold endpoints for {direction}")

        for portal in portal_order:
            row = range_by_key.get((portal, direction))
            if row is None:
                continue
            y = y_by_portal[portal]
            fail = row.get("failure_throughput_mbps")
            passed = row.get("success_throughput_mbps")
            if fail is not None and passed is not None:
                fail, passed = float(fail), float(passed)
                ax.plot(
                    [fail, passed], [y, y], color="#0072B2", linewidth=6,
                    solid_capstyle="round", zorder=2,
                )
                ax.scatter(
                    [fail], [y], marker="X", s=92, color="#D55E00",
                    edgecolor="white", linewidth=0.8, zorder=3,
                )
                ax.scatter(
                    [passed], [y], marker="o", s=78, color="#009E73",
                    edgecolor="white", linewidth=0.8, zorder=3,
                )
            elif passed is not None:
                ax.scatter(
                    [float(passed)], [y], marker="<", s=105,
                    color="#0072B2", edgecolor="white", linewidth=0.8,
                    zorder=3,
                )

        ax.text(
            0.5, y_by_portal["janaushadhi"] - 0.86,
            "DIKSHA: no valid network boundary (UI/auth-confounded)",
            ha="center", va="center", fontsize=9, color="#A45A00",
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "#FFF4DF",
                  "edgecolor": "#E6B566"},
        )
        ax.set_xscale("log")
        ax.set_xlim(min(positive_rates) * 0.72, max(positive_rates) * 1.45)
        ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
        ax.xaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"{value:g}")
        )
        ax.set_ylim(-1.15, len(portal_order) - 0.35)
        ax.set_yticks(
            [y_by_portal[portal] for portal in portal_order],
            [PORTAL_NAMES[portal] for portal in portal_order],
        )
        ax.grid(axis="x", which="major", color="#D7DEE5", linewidth=0.8)
        ax.grid(axis="x", which="minor", color="#EEF1F4", linewidth=0.5)
        ax.grid(axis="y", color="#F1F3F5", linewidth=0.7)
        ax.set_axisbelow(True)
        ax.set_xlabel(f"{direction.title()} throughput (Mbps; log scale)")
        ax.set_title(
            f"{direction.title()} varied; "
            f"{'upload' if direction == 'download' else 'download'} held at P50",
            loc="left", fontsize=11, pad=9,
        )
        ax.spines[["top", "right"]].set_visible(False)

        table_rows = []
        row_colors = []
        for portal in portal_order:
            bounds = range_by_key.get((portal, direction), {})
            fail = bounds.get("failure_throughput_mbps")
            passed = bounds.get("success_throughput_mbps")
            if fail is None:
                fail_text = "—"
            else:
                fail_text = (
                    f"{float(fail):.6f}\nFAIL "
                    f"{bounds.get('failure_successful_runs', '—')}/"
                    f"{bounds.get('failure_completed_runs', '—')}"
                )
            if passed is None:
                pass_text = "—"
            else:
                pass_text = (
                    f"{float(passed):.6f}\nPASS "
                    f"{bounds.get('pass_successful_runs', '—')}/"
                    f"{bounds.get('pass_completed_runs', '—')}"
                )
            refinement_cells = []
            cell_outcomes = []
            for profile in ("R1", "R2", "R3"):
                item = refinement_by_key.get((portal, direction, profile))
                if item is None:
                    refinement_cells.append("—")
                    cell_outcomes.append(None)
                else:
                    outcome = item["majority_outcome"]
                    refinement_cells.append(
                        f"{float(item['throughput_mbps']):.6f}\n"
                        f"{outcome.upper()} {item['successful_runs']}/"
                        f"{item['completed_runs']}"
                    )
                    cell_outcomes.append(outcome)
            table_rows.append([
                PORTAL_NAMES[portal], fail_text, pass_text, *refinement_cells,
            ])
            row_colors.append((fail, passed, cell_outcomes))

        table_ax.axis("off")
        table = table_ax.table(
            cellText=table_rows,
            colLabels=[
                "Portal", "Fail bound\n(Mbps)", "Pass bound\n(Mbps)",
                "R1 (Mbps)", "R2 (Mbps)", "R3 (Mbps)",
            ],
            cellLoc="center", colLoc="center", loc="center",
            colWidths=(0.19, 0.16, 0.16, 0.16, 0.16, 0.17),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(8.3)
        table.scale(1.0, 1.68)
        for (row_index, col_index), cell in table.get_celld().items():
            cell.set_edgecolor("#D5DCE3")
            cell.set_linewidth(0.6)
            if row_index == 0:
                cell.set_facecolor("#17324D")
                cell.get_text().set_color("white")
                cell.get_text().set_weight("bold")
            elif col_index == 0:
                cell.set_facecolor("#F1F5F8")
                cell.get_text().set_weight("bold")
            elif col_index == 1:
                cell.set_facecolor("#FCE9E4")
            elif col_index == 2:
                cell.set_facecolor("#E4F3EC")
            else:
                outcome = row_colors[row_index - 1][2][col_index - 3]
                if outcome == "pass":
                    cell.set_facecolor("#EAF5EF")
                    cell.get_text().set_color("#176B45")
                elif outcome == "fail":
                    cell.set_facecolor("#FBECE8")
                    cell.get_text().set_color("#A83B24")
                else:
                    cell.set_facecolor("#F7F8F9")

    handles = [
        plt.Line2D([0], [0], color="#0072B2", linewidth=5,
                   label="Observed fail-to-pass bracket"),
        plt.Line2D([0], [0], color="#D55E00", marker="X", linestyle="None",
                   markersize=8, label="Fail endpoint"),
        plt.Line2D([0], [0], color="#009E73", marker="o", linestyle="None",
                   markersize=8, label="Pass endpoint"),
        plt.Line2D([0], [0], color="#0072B2", marker="<", linestyle="None",
                   markersize=8, label="P1 passed; no fail endpoint observed"),
    ]
    fig.legend(
        handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.925),
        ncol=4, frameon=False, fontsize=9,
    )
    fig.suptitle(
        "Observed web-portal throughput threshold brackets",
        fontsize=17, fontweight="bold", y=0.985,
    )
    fig.text(
        0.5, 0.945,
        "N=5 per profile: pass ≥3/5; fail ≤2/5. Tables show tested endpoints "
        "and each adaptive refinement candidate.",
        ha="center", fontsize=10, color="#394B59",
    )
    fig.text(
        0.5, 0.025,
        "Rates are Mbps. A dash means not applicable/not run. Brackets summarize "
        "tested outcomes; they are not a guarantee for every rate in between.",
        ha="center", fontsize=9, color="#394B59",
    )
    path = output / "03_observed_threshold_brackets.png"
    save_figure(fig, path)
    return path


def collect_step_timings(study: Path, results: list[dict]) -> list[dict]:
    cache = _summary_cache(study, results)
    rows = []
    for result in results:
        summary = cache[result["relative_directory"]]
        for name, step in summary.get("steps", {}).items():
            rows.append({
                "portal": result["portal"],
                "direction": result["direction"],
                "layer": result["layer"],
                "profile": result["profile"],
                "throughput_mbps": result["throughput_mbps"],
                "step_name": name,
                "successful_samples": step.get("successful_samples", 0),
                "attempted_samples": step.get("attempted_samples", 0),
                "mean_duration_ms": step.get("duration_ms", {}).get("mean"),
                "step_slowdown_vs_p50": None,
            })
    baselines = {
        (row["portal"], row["direction"], row["step_name"]): row["mean_duration_ms"]
        for row in rows
        if row["layer"] == 1 and row["profile"] == "P50" and row["mean_duration_ms"] is not None
    }
    for row in rows:
        baseline = baselines.get((row["portal"], row["direction"], row["step_name"]))
        if row["mean_duration_ms"] is not None and baseline is not None and baseline > 0:
            row["step_slowdown_vs_p50"] = row["mean_duration_ms"] / baseline
    return rows


def write_step_timing_data(rows: list[dict], output: Path) -> Path:
    path = output / "step_profile_averages_and_slowdown.csv"
    fields = [
        "portal", "direction", "layer", "profile", "throughput_mbps",
        "step_name", "successful_samples", "attempted_samples",
        "mean_duration_ms", "step_slowdown_vs_p50",
    ]
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return path


def plot_portal_step_analysis(portal: str, results: list[dict],
                              timing_rows: list[dict], output: Path) -> list[Path]:
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import Normalize, TwoSlopeNorm

    step_names = [step[0] for step in STEP_DUTIES[portal]]
    step_labels = [
        f"{index:02d}\n{shorten(name.replace('_', ' '), width=17, placeholder='…')}"
        for index, name in enumerate(step_names, start=1)
    ]
    paths = []
    for direction in ("download", "upload"):
        profiles = sorted(
            (row for row in results if row["portal"] == portal and row["direction"] == direction),
            key=lambda row: float(row["throughput_mbps"]),
            reverse=True,
        )
        index_by_profile = {
            (row["layer"], row["profile"], float(row["throughput_mbps"])): index
            for index, row in enumerate(profiles)
        }
        duration = np.full((len(profiles), len(step_names)), np.nan)
        slowdown = np.full_like(duration, np.nan)
        for row in timing_rows:
            if row["portal"] != portal or row["direction"] != direction:
                continue
            profile_key = (row["layer"], row["profile"], float(row["throughput_mbps"]))
            row_index = index_by_profile.get(profile_key)
            if row_index is None or row["step_name"] not in step_names:
                continue
            step_index = step_names.index(row["step_name"])
            if row["mean_duration_ms"] is not None:
                duration[row_index, step_index] = float(row["mean_duration_ms"]) / 1000
            if row["step_slowdown_vs_p50"] is not None:
                slowdown[row_index, step_index] = float(row["step_slowdown_vs_p50"])
        y_labels = [
            f"{row['profile']} ({float(row['throughput_mbps']):g} Mbps)"
            for row in profiles
        ]
        max_duration = max(
            float(np.nanmax(duration)) if np.isfinite(duration).any() else 0.0,
            0.1,
        )
        fig, axes = plt.subplots(2, 1, figsize=(14.0, 8.6), squeeze=False)
        for row_index, (matrix, mode) in enumerate(((duration, "mean"), (slowdown, "slowdown"))):
            ax = axes[row_index, 0]
            if mode == "mean":
                image = ax.imshow(
                    matrix, aspect="auto", interpolation="nearest",
                    cmap="YlGnBu", norm=Normalize(vmin=0, vmax=max_duration),
                )
                title = "Mean measured step duration"
                colorbar_label = "Seconds"
            else:
                capped = np.where(np.isfinite(matrix), np.minimum(matrix, 4), np.nan)
                image = ax.imshow(
                    capped, aspect="auto", interpolation="nearest",
                    cmap="RdYlBu_r", norm=TwoSlopeNorm(vmin=0, vcenter=1, vmax=4),
                )
                title = "Per-step slowdown relative to the same step at P50"
                colorbar_label = "Ratio (color capped at 4×)"
            ax.set_title(title, loc="left")
            ax.set_xticks(range(len(step_names)), step_labels, fontsize=9, rotation=28, ha="right")
            ax.set_yticks(range(len(y_labels)), y_labels, fontsize=9)
            ax.set_xlabel("Workflow step (number and name)")
            ax.set_ylabel("Network profile (throughput)")
            for i in range(matrix.shape[0]):
                for j in range(matrix.shape[1]):
                    value = matrix[i, j]
                    if not np.isfinite(value):
                        label, color = "—", "0.35"
                    elif mode == "mean":
                        label = f"{value:.2f}"
                        color = "white" if value > max_duration * 0.58 else "black"
                    else:
                        label = f">{4:g}×" if value > 4 else f"{value:.2f}×"
                        color = "white" if value > 2.8 else "black"
                    ax.text(j, i, label, ha="center", va="center", fontsize=8.5, color=color)
            colorbar = fig.colorbar(image, ax=ax, pad=0.012, fraction=0.025)
            colorbar.set_label(colorbar_label, fontsize=9)
        fig.suptitle(
            f"{PORTAL_NAMES[portal]} {direction.title()}: Measured Step Timing by Network Profile",
            fontsize=15,
        )
        fig.text(
            0.5, 0.015,
            "Cell values are arithmetic means of successful step samples. "
            "Slowdown = profile step mean / same portal-direction-step P50 mean; "
            "— means unavailable. Exact sample counts are in step_profile_averages_and_slowdown.csv.",
            ha="center", fontsize=9,
        )
        fig.tight_layout(rect=(0, 0.06, 1, 0.94))
        path = output / f"step_profile_{portal}_{direction}.png"
        save_figure(fig, path)
        paths.append(path)
    return paths


def plot_portal_step_analysis_combined(
    portal: str, results: list[dict], timing_rows: list[dict], output: Path,
) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import Normalize, TwoSlopeNorm

    step_names = [step[0] for step in STEP_DUTIES[portal]]
    step_labels = [
        f"{index:02d}\n{shorten(name.replace('_', ' '), width=17, placeholder='…')}"
        for index, name in enumerate(step_names, start=1)
    ]
    fig, axes = plt.subplots(2, 2, figsize=(18.0, 11.5), squeeze=False)
    all_durations = [
        float(row["mean_duration_ms"]) / 1000 for row in timing_rows
        if row["portal"] == portal and row["mean_duration_ms"] is not None
    ]
    max_duration = max(all_durations, default=1.0)
    for column, direction in enumerate(("download", "upload")):
        profiles = sorted(
            (row for row in results if row["portal"] == portal and row["direction"] == direction),
            key=lambda row: float(row["throughput_mbps"]),
            reverse=True,
        )
        index_by_profile = {
            (row["layer"], row["profile"], float(row["throughput_mbps"])): index
            for index, row in enumerate(profiles)
        }
        duration = np.full((len(profiles), len(step_names)), np.nan)
        slowdown = np.full_like(duration, np.nan)
        for record in timing_rows:
            if record["portal"] != portal or record["direction"] != direction:
                continue
            key = (record["layer"], record["profile"], float(record["throughput_mbps"]))
            row_index = index_by_profile.get(key)
            if row_index is None or record["step_name"] not in step_names:
                continue
            step_index = step_names.index(record["step_name"])
            if record["mean_duration_ms"] is not None:
                duration[row_index, step_index] = float(record["mean_duration_ms"]) / 1000
            if record["step_slowdown_vs_p50"] is not None:
                slowdown[row_index, step_index] = float(record["step_slowdown_vs_p50"])
        y_labels = [
            f"{row['profile']} ({float(row['throughput_mbps']):.4g} Mbps)"
            for row in profiles
        ]
        for row_index, (matrix, mode) in enumerate(((duration, "mean"), (slowdown, "slowdown"))):
            ax = axes[row_index, column]
            if mode == "mean":
                image = ax.imshow(
                    matrix, aspect="auto", interpolation="nearest", cmap="YlGnBu",
                    norm=Normalize(vmin=0, vmax=max_duration),
                )
                title, bar_label = f"{direction.title()} mean step time", "Seconds"
            else:
                image = ax.imshow(
                    np.where(np.isfinite(matrix), np.minimum(matrix, 4), np.nan),
                    aspect="auto", interpolation="nearest", cmap="RdYlBu_r",
                    norm=TwoSlopeNorm(vmin=0, vcenter=1, vmax=4),
                )
                title, bar_label = f"{direction.title()} slowdown vs. P50", "Ratio (color capped at 4×)"
            ax.set_title(title, loc="left")
            ax.set_xticks(
                range(len(step_names)), step_labels, rotation=28, ha="right", fontsize=8.5,
            )
            ax.set_yticks(range(len(y_labels)), y_labels, fontsize=9)
            ax.set_xlabel("Workflow step (number and name)")
            ax.set_ylabel("Profile (throughput shown)")
            for i in range(matrix.shape[0]):
                for j in range(matrix.shape[1]):
                    value = matrix[i, j]
                    if not np.isfinite(value):
                        label, color = "—", "0.35"
                    elif mode == "mean":
                        label = f"{value:.2f}"
                        color = "white" if value > max_duration * 0.58 else "black"
                    else:
                        label = f">{4:g}×" if value > 4 else f"{value:.2f}×"
                        color = "white" if value > 2.8 else "black"
                    ax.text(j, i, label, ha="center", va="center", fontsize=8, color=color)
            fig.colorbar(image, ax=ax, pad=0.012, fraction=0.03).set_label(bar_label)
    fig.suptitle(
        f"{PORTAL_NAMES[portal]}: Download and Upload Step Time / P50 Slowdown",
        fontsize=16,
    )
    fig.text(
        0.5, 0.015,
        "Cell means use successful step samples only. Slowdown compares each step with the same step's P50 mean. "
        "Missing values are unavailable, never zero; exact sample counts are in the CSV.",
        ha="center", fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.055, 1, 0.94))
    path = output / f"step_average_and_slowdown_{portal}.png"
    save_figure(fig, path)
    return path


def load_kmeans_profile_summaries(results_root: Path) -> tuple[dict[str, dict], dict[str, str]]:
    summaries = {}
    batches = {}
    for portal in PORTALS:
        candidates = sorted(
            (path for path in (results_root / portal / "controlled").glob("*")
             if (path / "analysis" / "study_summary.json").is_file()),
            key=lambda path: path.stat().st_mtime,
        )
        selected = None
        summary = None
        for batch in reversed(candidates):
            candidate = load_json(batch / "analysis" / "study_summary.json")
            conditions = {row["condition"] for row in candidate.get("conditions", [])}
            if set(KMEANS_PROFILES).issubset(conditions):
                selected, summary = batch, candidate
                break
        if selected is None or summary is None:
            raise FileNotFoundError(
                f"No cached five-condition K-means summary for {portal} under {results_root}"
            )
        summaries[portal] = summary
        batches[portal] = selected.name
    return summaries, batches


def collect_kmeans_profile_rows(summaries: dict[str, dict]) -> list[dict]:
    rows = []
    for portal in PORTALS:
        summary = summaries[portal]
        conditions = {row["condition"]: row for row in summary["conditions"]}
        navigation = {row["condition"]: row for row in summary.get("homepage_navigation", [])}
        for profile in KMEANS_PROFILES:
            condition = conditions[profile]
            home = navigation.get(profile, {}).get("dom_content_loaded_ms", {})
            step_records = [
                row for row in summary.get("steps", [])
                if row["condition"] == profile and row.get("successful", 0) > 0
                and row.get("mean_duration_ms") is not None
            ]
            sample_count = sum(int(row["successful"]) for row in step_records)
            weighted_step_ms = (
                sum(float(row["mean_duration_ms"]) * int(row["successful"])
                    for row in step_records) / sample_count
                if sample_count else None
            )
            rows.append({
                "portal": portal,
                "portal_name": PORTAL_NAMES[portal],
                "profile": profile,
                "profile_name": KMEANS_PROFILE_NAMES[profile],
                "requested_runs": condition.get("requested_runs"),
                "completed_runs": condition.get("completed_runs"),
                "successful_runs": condition.get("successful_runs"),
                "mean_workflow_ms": condition.get("mean_duration_ms"),
                "median_workflow_ms": condition.get("median_duration_ms"),
                "median_homepage_dom_ms": home.get("median_ms"),
                "average_step_sample_ms": weighted_step_ms,
                "successful_step_samples": sample_count,
                "steps_timed": len(step_records),
            })

    baseline = {
        row["portal"]: row
        for row in rows if row["profile"] == "D1"
    }
    for row in rows:
        base = baseline[row["portal"]]
        row["mean_slowdown_vs_d1"] = (
            float(row["mean_workflow_ms"]) / float(base["mean_workflow_ms"])
            if row["mean_workflow_ms"] is not None and base["mean_workflow_ms"] else None
        )
        row["median_slowdown_vs_d1"] = (
            float(row["median_workflow_ms"]) / float(base["median_workflow_ms"])
            if row["median_workflow_ms"] is not None and base["median_workflow_ms"] else None
        )
    return rows


def plot_kmeans_overall_slowdown(rows: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    mean_values, median_values, coverage = [], [], []
    for profile in KMEANS_PROFILES:
        profile_rows = [row for row in rows if row["profile"] == profile]
        means = [row["mean_slowdown_vs_d1"] for row in profile_rows
                 if row["mean_slowdown_vs_d1"] is not None]
        medians = [row["median_slowdown_vs_d1"] for row in profile_rows
                   if row["median_slowdown_vs_d1"] is not None]
        mean_values.append(statistics.fmean(means) if means else np.nan)
        median_values.append(statistics.median(medians) if medians else np.nan)
        coverage.append(f"{min(len(means), len(medians))}/6")

    fig, ax = plt.subplots(figsize=(14.0, 7.6))
    x = np.arange(len(KMEANS_PROFILES))
    width = 0.34
    bars = [
        ax.bar(x - width / 2, mean_values, width, color="#0072B2",
               edgecolor="black", linewidth=0.4, label="Mean / each portal's D1 mean"),
        ax.bar(x + width / 2, median_values, width, color="#E69F00",
               edgecolor="black", linewidth=0.4, label="Median / each portal's D1 median"),
    ]
    for bar_set, values in zip(bars, (mean_values, median_values)):
        for bar, value in zip(bar_set, values):
            if np.isfinite(value):
                ax.annotate(f"{value:.2f}×",
                            (bar.get_x() + bar.get_width() / 2, value),
                            xytext=(0, 3), textcoords="offset points",
                            ha="center", va="bottom", fontsize=9)
    for i, count in enumerate(coverage):
        ax.text(i, 0.03, f"n={count}", ha="center", va="bottom", fontsize=8.5)
    ax.axhline(1, color="0.35", linestyle="--", linewidth=0.9, label="D1 baseline")
    ax.set_xticks(x, KMEANS_PROFILES)
    ax.set_ylabel("Slowdown relative to each portal's own D1 (×)")
    ax.set_title("Cross-Portal Workflow Slowdown Across K-means Conditions")
    ax.grid(axis="y", color="0.88")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    fig.text(
        0.5, 0.015,
        "D1 is the within-portal baseline; bars summarize per-portal ratios. "
        "D1/D2/D3 are download conditions and U1/U2 are upload conditions.",
        ha="center", fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.tight_layout()
    path = output / "kmeans_overall_workflow_slowdown.png"
    save_figure(fig, path)
    return path


def _plot_kmeans_grouped_metric(
    rows: list[dict], metric: str, title: str, ylabel: str, filename: str, output: Path,
) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    fig, ax = plt.subplots(figsize=(16.0, 8.0))
    x = np.arange(len(KMEANS_PROFILES))
    width = 0.8 / len(PORTALS)
    maximum = 0.0
    for portal_index, portal in enumerate(PORTALS):
        values = []
        profile_rows = []
        for profile in KMEANS_PROFILES:
            row = next(item for item in rows
                       if item["portal"] == portal and item["profile"] == profile)
            profile_rows.append(row)
            value = row[metric]
            values.append(float(value) / 1000 if value is not None else np.nan)
            if value is not None:
                maximum = max(maximum, float(value) / 1000)
        positions = x - 0.4 + (portal_index + 0.5) * width
        bars = ax.bar(positions, values, width, color=PORTAL_COLORS[portal],
                      label=PORTAL_NAMES[portal], edgecolor="white", linewidth=0.25)
        for bar, value, row in zip(bars, values, profile_rows):
            if np.isnan(value):
                ax.text(bar.get_x() + bar.get_width() / 2, 0.03, "N/A",
                        ha="center", va="bottom", rotation=90, fontsize=8)
            elif metric == "average_step_sample_ms":
                ax.annotate(
                    f"n={row['successful_step_samples']}",
                    (bar.get_x() + bar.get_width() / 2, value),
                    xytext=(0, 2), textcoords="offset points",
                    ha="center", va="bottom", rotation=90, fontsize=7.5,
                )
    if metric == "average_step_sample_ms" and maximum:
        ax.set_ylim(top=maximum * 1.18)
    ax.set_xticks(x, KMEANS_PROFILES)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(ncol=3, fontsize=9, frameon=False, loc="upper left")
    ax.grid(axis="y", color="0.88")
    ax.set_axisbelow(True)
    fig.text(
        0.5, 0.015,
        "D1/D2/D3 are download conditions; U1/U2 are upload conditions. "
        "n labels count successful step invocations for the mean-step chart.",
        ha="center", fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    path = output / filename
    save_figure(fig, path)
    return path


def write_kmeans_runtime_table(rows: list[dict], output: Path) -> tuple[Path, Path, Path]:
    csv_path = output / "kmeans_profile_runtime_summary.csv"
    fields = list(rows[0])
    with csv_path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    markdown_path = output / "kmeans_profile_flow_times.md"
    markdown_lines = [
        "# Mean and median end-to-end workflow duration",
        "",
        "Saved K-means profile experiments; durations include successful workflows only. "
        "Each cell shows mean / median seconds (successful/completed runs).",
        "",
        "| Portal | " + " | ".join(KMEANS_PROFILES) + " |",
        "| --- | " + " | ".join("---:" for _ in KMEANS_PROFILES) + " |",
    ]
    text_lines = [
        "MEAN / MEDIAN END-TO-END WORKFLOW DURATION",
        "Each cell: mean / median seconds (successful/completed runs); failed runs are excluded.",
        "",
        f"{'Portal':<18}" + "".join(f"{p:>20}" for p in KMEANS_PROFILES),
        "-" * 118,
    ]
    for portal in PORTALS:
        cells = []
        for profile in KMEANS_PROFILES:
            row = next(item for item in rows
                       if item["portal"] == portal and item["profile"] == profile)
            mean = row["mean_workflow_ms"]
            median = row["median_workflow_ms"]
            cell = (
                f"{float(mean) / 1000:.1f}/{float(median) / 1000:.1f}s "
                f"({row['successful_runs']}/{row['completed_runs']})"
                if mean is not None and median is not None
                else f"N/A ({row['successful_runs']}/{row['completed_runs']})"
            )
            cells.append(cell)
        markdown_lines.append(f"| {PORTAL_NAMES[portal]} | " + " | ".join(cells) + " |")
        text_lines.append(f"{PORTAL_NAMES[portal]:<18}" + "".join(f"{cell:>20}" for cell in cells))
    markdown_path.write_text("\n".join(markdown_lines) + "\n")
    text_path = output / "kmeans_profile_flow_times.txt"
    text_path.write_text("\n".join(text_lines) + "\n")
    return csv_path, markdown_path, text_path


def plot_kmeans_step_profiles(
    portal: str, summary: dict, output: Path,
) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import Normalize

    ordered_steps = [step[0] for step in STEP_DUTIES[portal]]
    step_records = [row for row in summary.get("steps", []) if row["condition"] in KMEANS_PROFILES]
    additional_steps = list(dict.fromkeys(
        row["step_name"] for row in step_records if row["step_name"] not in ordered_steps
    ))
    step_names = [name for name in ordered_steps if any(
        row["step_name"] == name for row in step_records
    )] + additional_steps
    columns = [*step_names, "overall_workflow"]
    values = np.full((len(KMEANS_PROFILES), len(columns)), np.nan)
    sample_counts = np.zeros_like(values)
    for row_index, profile in enumerate(KMEANS_PROFILES):
        condition = next(
            row for row in summary["conditions"] if row["condition"] == profile
        )
        for column_index, step_name in enumerate(step_names):
            step = next((
                item for item in step_records
                if item["condition"] == profile and item["step_name"] == step_name
            ), None)
            if step and step.get("median_duration_ms") is not None:
                values[row_index, column_index] = float(step["median_duration_ms"]) / 1000
                sample_counts[row_index, column_index] = int(step.get("successful", 0))
        if condition.get("median_duration_ms") is not None:
            values[row_index, -1] = float(condition["median_duration_ms"]) / 1000
            sample_counts[row_index, -1] = int(condition.get("successful_runs", 0))

    vmax = max(float(np.nanmax(values)) if np.isfinite(values).any() else 0.0, 0.1)
    width = max(12.0, min(18.0, 0.58 * len(columns)))
    fig, ax = plt.subplots(figsize=(width, 6.4))
    image = ax.imshow(
        values, aspect="auto", interpolation="nearest",
        cmap="YlGnBu", norm=Normalize(vmin=0, vmax=vmax),
    )
    labels = [
        f"{index:02d}\n{shorten(name.replace('_', ' '), width=18, placeholder='…')}"
        for index, name in enumerate(step_names, start=1)
    ] + ["Overall\nworkflow"]
    ax.set_xticks(range(len(columns)), labels, rotation=35, ha="right", fontsize=9)
    ax.set_yticks(range(len(KMEANS_PROFILES)), KMEANS_PROFILES, fontsize=10)
    ax.set_xlabel("Workflow step and end-to-end workflow")
    ax.set_ylabel("Measured network profile")
    ax.set_title(
        f"{PORTAL_NAMES[portal]}: Median Step and Workflow Time by D1/D2/D3/U1/U2 Profile",
        loc="left", fontsize=14,
    )
    for row_index in range(values.shape[0]):
        for column_index in range(values.shape[1]):
            value = values[row_index, column_index]
            if not np.isfinite(value):
                label, color = "N/A", "0.35"
            else:
                time_label = f"{value:.2f}" if value < 1 else f"{value:.1f}"
                label = f"{time_label}\nn={int(sample_counts[row_index, column_index])}"
                color = "white" if value > vmax * 0.58 else "black"
            ax.text(
                column_index, row_index, label,
                ha="center", va="center", fontsize=8.5, color=color,
            )
    colorbar = fig.colorbar(image, ax=ax, pad=0.012, fraction=0.03)
    colorbar.set_label("Median elapsed time (seconds)")
    fig.text(
        0.5, 0.015,
        "Step medians use successful invocations; the final column is median end-to-end workflow duration. "
        "Cell n is the successful sample count; failed workflows are not assigned durations.",
        ha="center", fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.06, 1, 0.94))
    path = output / f"kmeans_step_timing_{portal}.png"
    save_figure(fig, path)
    return path


def plot_kmeans_workflow_profiles(
    portal: str, rows: list[dict], output: Path,
) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    profile_rows = [
        next(row for row in rows if row["portal"] == portal and row["profile"] == profile)
        for profile in KMEANS_PROFILES
    ]
    x = np.arange(len(KMEANS_PROFILES))
    means = [
        float(row["mean_workflow_ms"]) / 1000 if row["mean_workflow_ms"] is not None else np.nan
        for row in profile_rows
    ]
    medians = [
        float(row["median_workflow_ms"]) / 1000 if row["median_workflow_ms"] is not None else np.nan
        for row in profile_rows
    ]
    fig, ax = plt.subplots(figsize=(10.5, 5.8))
    ax.plot(x, means, marker="o", linewidth=2.2, markersize=7,
            color="#0072B2", label="Mean")
    ax.plot(x, medians, marker="s", linewidth=2.0, markersize=6,
            linestyle="--", color="#D55E00", label="Median")
    for index, row in enumerate(profile_rows):
        if np.isfinite(means[index]):
            ax.annotate(
                f"n={row['successful_runs']}/{row['completed_runs']}",
                (x[index], means[index]), xytext=(0, 9), textcoords="offset points",
                ha="center", fontsize=8.5,
            )
    ax.axvspan(0.5, 2.5, color="#0072B2", alpha=0.06, zorder=0)
    ax.axvspan(2.5, 4.5, color="#D55E00", alpha=0.05, zorder=0)
    ax.set_xticks(
        x,
        [row["profile"] for row in profile_rows],
    )
    ax.set_ylabel("Successful end-to-end workflow time (seconds)")
    ax.set_xlabel("Profile (D1/D2/D3: download; U1/U2: upload)")
    ax.set_title(f"{PORTAL_NAMES[portal]}: Overall Workflow Time by D/U Profile", loc="left")
    ax.grid(axis="y", color="0.86")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="best")
    fig.text(
        0.5, 0.015,
        "D1/D2/D3 are download conditions; U1/U2 are upload conditions. "
        "Mean and median include successful workflows only; labels show successful/completed counts.",
        ha="center", fontsize=9,
    )
    fig.tight_layout(rect=(0, 0.06, 1, 0.96))
    path = output / f"kmeans_workflow_time_{portal}.png"
    save_figure(fig, path)
    return path


def generate_kmeans_comparison(results_root: Path, output: Path) -> tuple[list[Path], list[Path], dict]:
    figure_root = output.parent / "plots" / "kmeans_profiles"
    overview_figures = figure_root / "overview"
    workflow_figures = figure_root / "workflow_time"
    step_figures = figure_root / "step_timing"
    overview_figures.mkdir(parents=True, exist_ok=True)
    workflow_figures.mkdir(parents=True, exist_ok=True)
    step_figures.mkdir(parents=True, exist_ok=True)
    summaries, batches = load_kmeans_profile_summaries(results_root)
    rows = collect_kmeans_profile_rows(summaries)
    figure_paths = [
        plot_kmeans_overall_slowdown(rows, overview_figures),
        _plot_kmeans_grouped_metric(
            rows, "median_homepage_dom_ms",
            "Median Homepage DOMContentLoaded by Portal and Profile",
            "Median homepage DOMContentLoaded (seconds)",
            "kmeans_homepage_by_portal.png", overview_figures,
        ),
        _plot_kmeans_grouped_metric(
            rows, "average_step_sample_ms",
            "Mean Time per Successful Step Invocation by Portal and Profile",
            "Mean step duration across successful step samples (seconds)",
            "kmeans_mean_step_time_by_portal.png", overview_figures,
        ),
    ]
    for portal in PORTALS:
        figure_paths.append(plot_kmeans_workflow_profiles(portal, rows, workflow_figures))
        figure_paths.append(plot_kmeans_step_profiles(portal, summaries[portal], step_figures))
    table_paths = list(write_kmeans_runtime_table(rows, output))
    return figure_paths, table_paths, {
        "source_results": str(results_root),
        "profile_order": list(KMEANS_PROFILES),
        "profile_names": KMEANS_PROFILE_NAMES,
        "portal_batches": batches,
        "rows": len(rows),
        "mean_step_method": "Sample-weighted mean of successful per-step mean durations within each portal/profile.",
        "slowdown_method": "Mean and median of per-portal workflow duration ratios against each portal's own D1; reports number of portals contributing.",
        "duration_method": "Saved mean and median end-to-end workflow duration among successful runs; table cells show successful/completed counts.",
        "step_profile_method": "Per-step and overall workflow medians from saved summaries; no synthetic timings.",
    }


def write_step_duties(output: Path) -> tuple[Path, Path]:
    csv_path = output / "workflow_step_duties.csv"
    fields = ["portal", "step_number", "step_name", "precise_duty", "expected_completion_check"]
    rows = []
    for portal in PORTALS:
        for number, (name, duty, check) in enumerate(STEP_DUTIES[portal], start=1):
            rows.append({
                "portal": PORTAL_NAMES[portal],
                "step_number": number,
                "step_name": name,
                "precise_duty": duty,
                "expected_completion_check": check,
            })
    with csv_path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    text_path = output / "workflow_step_duties.txt"
    lines = [
        "PORTAL WORKFLOW STEP DUTIES",
        "Duties and completion checks are derived from the registered Playwright flows.",
        "A step is recorded successful only after its action and expected-state check complete.",
        "",
    ]
    for portal in PORTALS:
        lines.extend([f"{PORTAL_NAMES[portal].upper()} ({len(STEP_DUTIES[portal])} steps)",
                      "-" * (len(PORTAL_NAMES[portal]) + 15)])
        for number, (name, duty, check) in enumerate(STEP_DUTIES[portal], start=1):
            lines.extend([
                f"Step {number}: {name}",
                f"  Duty: {duty}",
                f"  Success check: {check}",
            ])
        lines.append("")
    text_path.write_text("\n".join(lines))
    return csv_path, text_path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=DEFAULT_STUDY)
    parser.add_argument("--kmeans-results", type=Path, default=DEFAULT_KMEANS_RESULTS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--skip-kmeans",
        action="store_true",
        help="Generate only the current adaptive-threshold study outputs.",
    )
    args = parser.parse_args(argv)
    study = args.study.resolve()
    output = args.output.resolve()
    figures = output / "plots" / "adaptive_threshold"
    overview_figures = figures / "overview"
    flow_figures = figures / "flow_time"
    combined_step_figures = figures / "step_timing" / "combined"
    download_step_figures = figures / "step_timing" / "download"
    upload_step_figures = figures / "step_timing" / "upload"
    for folder in (
        overview_figures, flow_figures, combined_step_figures,
        download_step_figures, upload_step_figures,
    ):
        folder.mkdir(parents=True, exist_ok=True)
    configure_matplotlib()
    source, _, manifest = load_threshold_inputs(study, output)
    results = source["results"]
    paths = [
        plot_coarse_reliability(results, overview_figures),
        plot_p50_runtime_comparison(study, results, overview_figures),
        plot_threshold_brackets(source["ranges"], results, overview_figures),
    ]
    runtime_records = _profile_runtime_records(study, results)
    paths.extend(plot_adaptive_flow_profiles(runtime_records, flow_figures))
    flow_table_paths = write_flow_completion_table(runtime_records, output)
    step_rows = collect_step_timings(study, results)
    step_data_path = write_step_timing_data(step_rows, output)
    for portal in PORTALS:
        paths.append(plot_portal_step_analysis_combined(
            portal, results, step_rows, combined_step_figures
        ))
        for path in plot_portal_step_analysis(portal, results, step_rows, figures):
            target = download_step_figures if path.name.endswith("_download.png") else upload_step_figures
            target_path = target / path.name
            path.replace(target_path)
            pdf_path = path.with_suffix(".pdf")
            pdf_path.replace(target_path.with_suffix(".pdf"))
            paths.append(target_path)
    runtime_rows = collect_runtime_summary(study, results)
    runtime_paths = write_runtime_summary(runtime_rows, output)
    step_paths = write_step_duties(output)
    if args.skip_kmeans:
        kmeans_figure_paths = []
        kmeans_table_paths = []
        kmeans_metadata = {
            "included": False,
            "reason": "Excluded to keep this output limited to the selected recent study.",
        }
    else:
        kmeans_figure_paths, kmeans_table_paths, kmeans_metadata = generate_kmeans_comparison(
            args.kmeans_results.resolve(), output / "kmeans_profile_comparison"
        )
    paths.extend(kmeans_figure_paths)
    metadata = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_study_id": manifest["study_id"],
        "source_study_status": manifest["status"],
        "source_study": str(study),
        "data_basis": "Saved experimental outcomes and summaries only; all six portals are plotted as observed.",
        "profile_results_count": len(results),
        "figures": [str(path.relative_to(output)) for path in paths],
        "vector_pdf_figures": [
            str(path.with_suffix(".pdf").relative_to(output)) for path in paths
        ],
        "figure_dpi": 300,
        "figure_font_policy": "Readable large labels; each PNG has a matching vector PDF.",
        "step_duty_files": [path.name for path in step_paths],
        "runtime_summary_files": [path.name for path in runtime_paths],
        "flow_completion_table_files": [
            str(path.relative_to(output)) for path in flow_table_paths
        ],
        "kmeans_profile_comparison": kmeans_metadata,
        "kmeans_profile_table_files": [
            str(path.relative_to(output)) for path in kmeans_table_paths
        ],
        "step_timing_data_file": step_data_path.name,
        "step_timing_rows": len(step_rows),
        "step_duration_basis": "Arithmetic mean duration of successful step samples within each profile; missing values are not imputed.",
        "slowdown_basis": "Profile mean duration for a step divided by the same portal/direction/step P50 mean; step timing is independent of whole-workflow success.",
        "runtime_basis": "Profile summary means weighted by successful or failed run counts. Total recorded workflow elapsed includes failed attempts but excludes setup, pauses, and inter-run overhead.",
        "flow_completion_time_basis": "Per-profile mean and median workflow duration among successful workflows only; per-cell counts show successful/completed workflows. Failed attempts are not assigned completion times.",
        "threshold_plot_basis": "Shaded per-portal failure-side region ends at the adaptive fail bound; R1/R2/R3 outcomes and successful/completed counts are individually labeled. The shading is an observed experimental bracket, not a guarantee of monotonic failure.",
    }
    (output / "threshold_figure_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Figures and workflow-step duties written to {output}")
    for path in paths:
        print(path)
        print(path.with_suffix(".pdf"))
    print(step_paths[1])


if __name__ == "__main__":
    main()
