"""Build a usability-threshold plot from the existing myscheme percentile study.

Reads the already-completed results/myscheme/controlled/<batch>/ percentile
batch (no new experiment is run) and plots success rate + median duration
across the six percentile conditions, ordered worst to best, to show where
the workflow stops being usable. Writes into verdict/ alongside the K-means
cross-portal figures.
"""

import argparse
import json
from pathlib import Path

from scripts.analyze_portal_study import CONDITION_ORDER, plot_style


ROOT = Path(__file__).resolve().parents[1]


def latest_percentile_batch(portal: str, results_dir: Path) -> Path:
    batches = sorted(
        (p for p in (results_dir / portal / "controlled").glob("*")
         if p.is_dir() and "kmeans" not in p.name),
        key=lambda p: p.stat().st_mtime,
    )
    if not batches:
        raise FileNotFoundError(f"No percentile controlled batch found for {portal} under {results_dir}")
    return batches[-1]


def load_conditions(batch_directory: Path) -> list[dict]:
    manifest = json.loads((batch_directory / "batch_manifest.json").read_text())
    rows = []
    for record in manifest["scenarios"]:
        summary = json.loads((batch_directory / record["relative_directory"] / "summary.json").read_text())
        duration = summary["workflow"]["duration_ms"]
        rows.append({
            "condition": summary["condition"],
            "requested": summary["runs"]["requested"],
            "completed": summary["runs"]["completed"],
            "successful": summary["runs"]["successful"],
            "success_rate": summary["runs"]["success_rate"],
            "median_duration_ms": duration.get("median"),
            "download_mbps": summary["network"]["download_mbps"],
            "download_loss_pct": summary["network"]["download_loss_pct"],
            "rtt_ms": summary["network"]["rtt_ms"],
        })
    rows.sort(key=lambda row: CONDITION_ORDER.get(row["condition"], 999), reverse=True)
    return rows


def plot_threshold(rows: list[dict], portal: str, directory: Path) -> None:
    plot_style()
    import matplotlib.pyplot as plt

    labels = [f"{row['condition']}\n({row['download_loss_pct']:.1f}% loss)" for row in rows]
    success = [row["success_rate"] * 100 for row in rows]
    durations = [row["median_duration_ms"] / 1000 if row["median_duration_ms"] is not None else None
                 for row in rows]

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(7.16, 4.6), sharex=True)

    colors = ["#D55E00" if rate < 50 else "#2F9E44" for rate in success]
    top.bar(labels, success, color=colors)
    top.axhline(50, color="black", linewidth=0.6, linestyle="--")
    top.set_ylabel("Success rate (%)")
    top.set_title(f"{portal}: usability threshold across percentile network conditions")
    top.set_ylim(0, 105)
    for x, rate in enumerate(success):
        top.text(x, rate + 2, f"{rate:.0f}%", ha="center", fontsize=7)

    plotted_x = [i for i, value in enumerate(durations) if value is not None]
    plotted_y = [durations[i] for i in plotted_x]
    bottom.plot(plotted_x, plotted_y, marker="o", color="#4E79A7")
    bottom.set_ylabel("Median duration,\nsuccessful runs (s)")
    bottom.set_xticks(range(len(labels)))
    bottom.set_xticklabels(labels, fontsize=6.5)
    bottom.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    fig.savefig(directory / "05_threshold_myscheme.png", dpi=300)
    plt.close(fig)


def write_markdown(rows: list[dict], portal: str, path: Path) -> None:
    lines = [f"# {portal} usability threshold (percentile network study)", "",
             "Conditions ordered worst to best. Duration is successful runs only.", "",
             "| Condition | Download loss | Download Mbps | Requested | Successful | Success rate | Median duration (successful) |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        duration = "N/A" if row["median_duration_ms"] is None else f"{row['median_duration_ms']/1000:.1f}s"
        lines.append(
            f"| {row['condition']} | {row['download_loss_pct']:.1f}% | {row['download_mbps']:.2f} | "
            f"{row['requested']} | {row['successful']} | {row['success_rate']*100:.0f}% | {duration} |"
        )
    below = [r for r in rows if r["success_rate"] < 0.5]
    above = [r for r in rows if r["success_rate"] >= 0.5]
    if below and above:
        worst_above = min(above, key=lambda r: r["success_rate"])
        best_below = max(below, key=lambda r: r["success_rate"])
        lines += ["", (
            f"**Threshold**: success rate collapses between **{best_below['condition']}** "
            f"({best_below['download_loss_pct']:.1f}% loss, {best_below['success_rate']*100:.0f}% success) and "
            f"**{worst_above['condition']}** ({worst_above['download_loss_pct']:.1f}% loss, "
            f"{worst_above['success_rate']*100:.0f}% success)."
        )]
    lines += ["", "![Threshold](05_threshold_myscheme.png)", ""]
    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", default="myscheme")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--output", type=Path, default=ROOT / "verdict")
    args = parser.parse_args()

    batch = latest_percentile_batch(args.portal, args.results_dir)
    rows = load_conditions(batch)
    args.output.mkdir(parents=True, exist_ok=True)
    plot_threshold(rows, args.portal, args.output)
    write_markdown(rows, args.portal, args.output / "THRESHOLD_myscheme.md")
    print(f"Source batch: {batch}")
    print(f"Threshold figure + summary written to {args.output}")
    for row in rows:
        print(f"  {row['condition']:<22} loss={row['download_loss_pct']:>5.1f}%  "
              f"success={row['success_rate']*100:>5.0f}%")


if __name__ == "__main__":
    main()
