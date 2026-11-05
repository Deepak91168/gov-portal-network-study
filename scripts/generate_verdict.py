"""Summarize every registered portal's latest K-means study into one verdict.

Reads each portal's existing results_kmean_profiles/<portal>/controlled/<batch>/
directory (building analysis/study_summary.json first only if it is missing;
never re-runs an experiment) and writes a cross-portal comparison to verdict/
at the repository root.

Portals have different numbers of steps and different requests-per-step, so
raw workflow duration is not directly comparable across portals. This report
leads with metrics that ARE comparable across portals despite that:
  - slowdown relative to each portal's own D1 (mildest profile),
  - average time per step (median workflow duration / step count),
  - homepage load time (the one step, open_homepage, every portal shares).
Raw durations, per-portal complexity, and each portal's own analysis
findings are kept as supporting context. All durations come from successful
workflows only (the same rule scripts/analyze_portal_study.py already
applies) - failed runs never enter a duration statistic, so a fast median
next to a low success rate must be read as "the runs that finished were
fast", not "the profile was easy".
"""

import argparse
import csv
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock

from framework.portals import PORTALS
from scripts.analyze_controlled_experiment import analyze_batch
from scripts.analyze_portal_study import analyze_controlled_profiles, plot_style
from scripts.run_experiment import load_profile


ROOT = Path(__file__).resolve().parents[1]
PROFILE_ORDER = ["D1", "D2", "D3", "U1", "U2"]
BASELINE_PROFILE = "D1"
SLOWDOWN_KEY = f"slowdown_vs_own_{BASELINE_PROFILE}"


def latest_batch(portal: str, results_dir: Path) -> Optional[Path]:
    batches = sorted(
        (p for p in (results_dir / portal / "controlled").glob("*") if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
    )
    return batches[-1] if batches else None


def load_or_build_summary(batch_directory: Path) -> dict:
    summary_path = batch_directory / "analysis" / "study_summary.json"
    if not summary_path.exists():
        audit = analyze_batch(batch_directory)
        if not audit["checks_passed"]:
            raise ValueError(f"Integrity audit failed for {batch_directory}: {audit['errors']}")
        analyze_controlled_profiles(batch_directory)
    return json.loads(summary_path.read_text())


def portal_metadata(portal: str, summary: dict) -> dict:
    definition = PORTALS[portal]
    probe = MagicMock()
    definition.flow(MagicMock(), load_profile(str(ROOT / definition.profile)), probe)
    baseline = next((row for row in summary["conditions"] if row["condition"] == BASELINE_PROFILE), {})
    return {
        "portal": portal,
        "url": definition.url,
        "steps": probe.measure_step.call_count,
        "engine": definition.engine,
        "headless": definition.headless,
        f"mean_requests_{BASELINE_PROFILE}": baseline.get("mean_requests"),
        f"mean_downlink_mb_{BASELINE_PROFILE}": (
            round(baseline["mean_downlink_bytes"] / 1_000_000, 2)
            if baseline.get("mean_downlink_bytes") is not None else None
        ),
    }


def build_rows(portal_summaries: dict[str, dict], metadata: dict[str, dict]) -> list[dict]:
    rows = []
    for portal, summary in portal_summaries.items():
        steps = metadata[portal]["steps"]
        by_condition = {row["condition"]: row for row in summary["conditions"]}
        baseline_median = by_condition.get(BASELINE_PROFILE, {}).get("median_duration_ms")
        for profile in PROFILE_ORDER:
            row = by_condition.get(profile, {})
            median = row.get("median_duration_ms")
            rows.append({
                "portal": portal,
                "profile": profile,
                "requested_runs": row.get("requested_runs"),
                "completed_runs": row.get("completed_runs"),
                "successful_runs": row.get("successful_runs"),
                "success_rate": row.get("success_rate"),
                "median_duration_ms": median,
                "mean_duration_ms": row.get("mean_duration_ms"),
                "avg_step_duration_ms": round(median / steps, 1) if median is not None else None,
                SLOWDOWN_KEY: (
                    round(median / baseline_median, 2)
                    if median is not None and baseline_median else None
                ),
                "download_mbps": row.get("download_mbps"),
                "download_loss_pct": row.get("download_loss_pct"),
            })
    return rows


def build_navigation_rows(portal_summaries: dict[str, dict]) -> list[dict]:
    rows = []
    for portal, summary in portal_summaries.items():
        for item in summary["homepage_navigation"]:
            rows.append({
                "portal": portal,
                "profile": item["condition"],
                "ttfb_median_ms": item["ttfb_ms"]["median_ms"],
                "dom_content_loaded_median_ms": item["dom_content_loaded_ms"]["median_ms"],
            })
    return rows


def slowest_step(summary: dict, profile: str) -> Optional[dict]:
    candidates = [
        row for row in summary["steps"]
        if row["condition"] == profile and row["successful"] > 0
    ]
    return max(candidates, key=lambda row: row["median_duration_ms"]) if candidates else None


def portal_overview(rows: list[dict], metadata: dict[str, dict], summaries: dict[str, dict]) -> list[dict]:
    overview = []
    for portal in dict.fromkeys(row["portal"] for row in rows):
        portal_rows = [row for row in rows if row["portal"] == portal]
        completed = sum(row["completed_runs"] or 0 for row in portal_rows)
        successful = sum(row["successful_runs"] or 0 for row in portal_rows)
        slowdowns = [row[SLOWDOWN_KEY] for row in portal_rows if row[SLOWDOWN_KEY] is not None]
        worst = max(portal_rows, key=lambda row: row[SLOWDOWN_KEY] or -1)
        worst_step = slowest_step(summaries[portal], worst["profile"]) if slowdowns else None
        overview.append({
            "portal": portal,
            "steps": metadata[portal]["steps"],
            "profiles_tested": sum(1 for row in portal_rows if row["completed_runs"]),
            "completed_workflows": completed,
            "successful_workflows": successful,
            "overall_success_rate": successful / completed if completed else None,
            "worst_profile": worst["profile"] if slowdowns else None,
            "worst_slowdown_vs_own_baseline": worst[SLOWDOWN_KEY] if slowdowns else None,
            "worst_profile_slowest_step": worst_step["step_name"] if worst_step else None,
            "worst_profile_slowest_step_median_ms": worst_step["median_duration_ms"] if worst_step else None,
        })
    return overview


def _grouped_bar(rows: list[dict], key: str, ylabel: str, title: str, filename: str, directory: Path,
                 *, reference_line: Optional[float] = None) -> None:
    import matplotlib.pyplot as plt
    import numpy as np

    portals = list(dict.fromkeys(row["portal"] for row in rows))
    x = np.arange(len(PROFILE_ORDER))
    width = 0.8 / max(1, len(portals))
    fig, ax = plt.subplots(figsize=(7.16, 3.6))
    for i, portal in enumerate(portals):
        values = [
            next((row[key] for row in rows
                  if row["portal"] == portal and row["profile"] == profile), None) or 0
            for profile in PROFILE_ORDER
        ]
        ax.bar(x + i * width, values, width, label=portal)
    if reference_line is not None:
        ax.axhline(reference_line, color="black", linewidth=0.6, linestyle="--")
    ax.set_xticks(x + width * (len(portals) - 1) / 2)
    ax.set_xticklabels(PROFILE_ORDER)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(fontsize=6)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(directory / filename, dpi=300)
    plt.close(fig)


def plot_slowdown(rows: list[dict], directory: Path) -> None:
    _grouped_bar(
        rows, SLOWDOWN_KEY, f"Slowdown vs. own {BASELINE_PROFILE} (x)",
        f"Slowdown vs. each portal's own {BASELINE_PROFILE}",
        "01_portal_slowdown.png", directory, reference_line=1.0,
    )


def plot_avg_step_duration(rows: list[dict], directory: Path) -> None:
    _grouped_bar(
        rows, "avg_step_duration_ms", "Avg. time per step (ms)",
        "Average time per workflow step, by portal",
        "02_avg_step_duration.png", directory,
    )


def plot_homepage_load(navigation_rows: list[dict], directory: Path) -> None:
    import matplotlib.pyplot as plt
    import numpy as np

    plot_style()
    portals = list(dict.fromkeys(row["portal"] for row in navigation_rows))
    x = np.arange(len(PROFILE_ORDER))
    width = 0.8 / max(1, len(portals))
    fig, ax = plt.subplots(figsize=(7.16, 3.6))
    for i, portal in enumerate(portals):
        values = [
            (next((row["dom_content_loaded_median_ms"] for row in navigation_rows
                   if row["portal"] == portal and row["profile"] == profile), None) or 0) / 1000
            for profile in PROFILE_ORDER
        ]
        ax.bar(x + i * width, values, width, label=portal)
    ax.set_xticks(x + width * (len(portals) - 1) / 2)
    ax.set_xticklabels(PROFILE_ORDER)
    ax.set_ylabel("Homepage DOMContentLoaded, median (s)")
    ax.set_title("Homepage load time across portals (open_homepage)")
    ax.legend(fontsize=6)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(directory / "03_homepage_load.png", dpi=300)
    plt.close(fig)


def plot_reliability_heatmap(rows: list[dict], directory: Path) -> None:
    plot_style()
    import matplotlib.pyplot as plt

    portals = list(dict.fromkeys(row["portal"] for row in rows))
    matrix, annotations = [], []
    for portal in portals:
        values, labels = [], []
        for profile in PROFILE_ORDER:
            row = next((r for r in rows if r["portal"] == portal and r["profile"] == profile), None)
            rate = row["success_rate"] if row else None
            if rate is None:
                values.append(math.nan)
                labels.append("—")
            else:
                values.append(rate * 100)
                labels.append(f"{row['successful_runs']}/{row['completed_runs']}")
        matrix.append(values)
        annotations.append(labels)
    cmap = plt.get_cmap("RdYlGn").copy()
    cmap.set_bad("#dddddd")
    fig, ax = plt.subplots(figsize=(7.16, 3.15))
    image = ax.imshow(matrix, aspect="auto", cmap=cmap, vmin=0, vmax=100)
    for row_index, row_labels in enumerate(annotations):
        for column_index, label in enumerate(row_labels):
            value = matrix[row_index][column_index]
            color = "white" if not math.isnan(value) and value <= 35 else "black"
            ax.text(column_index, row_index, label, ha="center", va="center", fontsize=6.5, color=color)
    ax.set_yticks(range(len(portals)), portals)
    ax.set_xticks(range(len(PROFILE_ORDER)), PROFILE_ORDER)
    ax.set_title("Success rate by portal and K-means profile")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02)
    colorbar.set_label("Success rate (%)")
    fig.tight_layout()
    fig.savefig(directory / "04_reliability_heatmap.png", dpi=300)
    plt.close(fig)


def _table(headers: list[str], body_rows: list[list[str]]) -> list[str]:
    return (
        ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
        + ["| " + " | ".join(row) + " |" for row in body_rows]
    )


def write_markdown(
    overview: list[dict], rows: list[dict], navigation_rows: list[dict], metadata: dict[str, dict],
    findings: dict[str, list[str]], missing: list[str], path: Path,
) -> None:
    portals = list(metadata)
    lines = ["# Cross-portal K-means verdict", ""]
    lines.append(f"Generated: {datetime.now().astimezone().isoformat(timespec='seconds')}")
    lines.append(
        "Durations are computed from successful workflows only; a failed run never "
        "contributes to a duration figure, so success rate and duration must be read together."
    )
    if missing:
        lines.append(f"Missing (no completed K-means batch found): {', '.join(missing)}")

    lines += ["", "## Portal details and complexity", "",
              "Step count and per-request volume explain why raw durations differ even before "
              "any network shaping is applied; the normalized metrics below control for this.", ""]
    lines += _table(
        ["Portal", "Steps", "Engine", "Headless", f"Requests ({BASELINE_PROFILE})",
         f"Downlink MB ({BASELINE_PROFILE})", "URL"],
        [[p, str(metadata[p]["steps"]), metadata[p]["engine"], str(metadata[p]["headless"]),
          str(metadata[p].get(f"mean_requests_{BASELINE_PROFILE}") or "N/A"),
          str(metadata[p].get(f"mean_downlink_mb_{BASELINE_PROFILE}") or "N/A"),
          metadata[p]["url"]] for p in portals],
    )

    lines += ["", "## Reliability", "",
              "| Portal | Profiles tested | Workflows (successful/completed) | Overall success rate |",
              "| --- | --- | --- | --- |"]
    for item in overview:
        rate = "N/A" if item["overall_success_rate"] is None else f"{item['overall_success_rate']*100:.0f}%"
        lines.append(
            f"| {item['portal']} | {item['profiles_tested']}/5 | "
            f"{item['successful_workflows']}/{item['completed_workflows']} | {rate} |"
        )
    lines += ["", "![Reliability heatmap](04_reliability_heatmap.png)", ""]

    lines += ["## Slowdown relative to each portal's own D1 (comparable across portals)", "",
              "Each portal is compared only against its own D1 result, so a 3.0x here means the "
              "same portal got 3x slower under that profile - regardless of how many steps its flow has.",
              ""]
    lines += _table(
        ["Portal"] + PROFILE_ORDER,
        [[p] + ["N/A" if (r := next((x for x in rows if x["portal"] == p and x["profile"] == prof), None)) is None
                or r[SLOWDOWN_KEY] is None else f"{r[SLOWDOWN_KEY]:.1f}x" for prof in PROFILE_ORDER]
         for p in portals],
    )
    lines += ["", "![Portal slowdown](01_portal_slowdown.png)", ""]

    lines += ["## Average time per step (median workflow duration / step count, comparable across portals)", ""]
    lines += _table(
        ["Portal"] + PROFILE_ORDER,
        [[p] + ["N/A" if (r := next((x for x in rows if x["portal"] == p and x["profile"] == prof), None)) is None
                or r["avg_step_duration_ms"] is None else f"{r['avg_step_duration_ms']/1000:.2f}s"
                for prof in PROFILE_ORDER]
         for p in portals],
    )
    lines += ["", "![Average time per step](02_avg_step_duration.png)", ""]

    lines += ["## Homepage load time (open_homepage - the one step every portal shares)", "",
              "DOMContentLoaded, median, in seconds:", ""]
    lines += _table(
        ["Portal"] + PROFILE_ORDER,
        [[p] + ["N/A" if (r := next((x for x in navigation_rows
                                     if x["portal"] == p and x["profile"] == prof), None)) is None
                or r["dom_content_loaded_median_ms"] is None
                else f"{r['dom_content_loaded_median_ms']/1000:.2f}"
                for prof in PROFILE_ORDER]
         for p in portals],
    )
    lines += ["", "![Homepage load time](03_homepage_load.png)", ""]

    lines += ["## Raw median workflow duration (seconds, successful runs only)", ""]
    lines += _table(
        ["Portal"] + PROFILE_ORDER,
        [[p] + ["N/A" if (r := next((x for x in rows if x["portal"] == p and x["profile"] == prof), None)) is None
                or r["median_duration_ms"] is None else f"{r['median_duration_ms']/1000:.1f}"
                for prof in PROFILE_ORDER]
         for p in portals],
    )

    lines += ["", "## Worst-profile deep dive", "",
              "For each portal's own worst (highest-slowdown) profile, the single slowest "
              "successful step and its share of that profile's total workflow time.", "",
              "| Portal | Worst profile | Slowdown | Slowest step | Slowest step median |",
              "| --- | --- | --- | --- | --- |"]
    for item in overview:
        if item["worst_profile"] is None:
            lines.append(f"| {item['portal']} | N/A | N/A | N/A | N/A |")
            continue
        lines.append(
            f"| {item['portal']} | {item['worst_profile']} | "
            f"{item['worst_slowdown_vs_own_baseline']:.1f}x | {item['worst_profile_slowest_step']} | "
            f"{item['worst_profile_slowest_step_median_ms']/1000:.2f}s |"
        )

    lines += ["", "## Per-portal findings (from each portal's own analysis)", ""]
    for portal, items in findings.items():
        lines.append(f"**{portal}**")
        lines.extend(f"- {item}" for item in items)
        lines.append("")

    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results_kmean_profiles")
    parser.add_argument("--output", type=Path, default=ROOT / "verdict")
    parser.add_argument("--portal", action="append", choices=PORTALS,
                        help="Restrict to specific portals (default: all registered)")
    args = parser.parse_args()

    portals = args.portal or list(PORTALS)
    summaries, missing = {}, []
    for portal in portals:
        batch = latest_batch(portal, args.results_dir)
        if batch is None:
            missing.append(portal)
            continue
        summaries[portal] = load_or_build_summary(batch)

    if not summaries:
        parser.error("No completed batches found for any requested portal")

    metadata = {portal: portal_metadata(portal, summary) for portal, summary in summaries.items()}
    findings = {portal: summary["findings"] for portal, summary in summaries.items()}
    rows = build_rows(summaries, metadata)
    navigation_rows = build_navigation_rows(summaries)
    overview = portal_overview(rows, metadata, summaries)
    args.output.mkdir(parents=True, exist_ok=True)

    (args.output / "verdict.json").write_text(json.dumps({
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "duration_population": "Successful workflows only; failed runs are excluded from every duration figure.",
        "baseline_profile_for_slowdown": BASELINE_PROFILE,
        "portals": list(summaries),
        "missing_portals": missing,
        "metadata": metadata,
        "overview": overview,
        "findings": findings,
        "rows": rows,
        "homepage_navigation": navigation_rows,
    }, indent=2) + "\n")

    with (args.output / "verdict.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    for obsolete in args.output.glob("*.png"):
        obsolete.unlink()
    plot_slowdown(rows, args.output)
    plot_avg_step_duration(rows, args.output)
    plot_homepage_load(navigation_rows, args.output)
    plot_reliability_heatmap(rows, args.output)
    write_markdown(overview, rows, navigation_rows, metadata, findings, missing, args.output / "VERDICT.md")

    print(f"Verdict written to {args.output}")
    for item in overview:
        rate = "N/A" if item["overall_success_rate"] is None else f"{item['overall_success_rate']*100:.0f}%"
        print(f"  {item['portal']:<20} steps={item['steps']:<3} "
              f"{item['successful_workflows']}/{item['completed_workflows']} ({rate})")


if __name__ == "__main__":
    main()
