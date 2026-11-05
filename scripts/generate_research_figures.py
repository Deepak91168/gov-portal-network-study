"""Generate paper-oriented overview figures from completed study outputs."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path


PROFILE_COLORS = {
    "D1": "#009E73",
    "D2": "#E69F00",
    "D3": "#D55E00",
    "U1": "#56B4E9",
    "U2": "#CC79A7",
}

PROFILE_NAMES = {
    "D1": "Higher-performing download",
    "D2": "Throughput-constrained download",
    "D3": "Loss-affected download",
    "U1": "Higher-performing upload",
    "U2": "Throughput-constrained upload",
}

SHORT_PROFILE_NAMES = {
    "D1": "D1\nHigher DL",
    "D2": "D2\nConstrained DL",
    "D3": "D3\nLoss-affected DL",
    "U1": "U1\nHigher UL",
    "U2": "U2\nConstrained UL",
}

PORTAL_NAMES = {
    "agmarknet": "AGMARKNET",
    "diksha": "DIKSHA",
    "janaushadhi": "Jan Aushadhi",
    "jjm_citizen_corner": "JJM Citizen Corner",
    "myscheme": "myScheme",
    "pmfby": "PMFBY",
}

PORTAL_COLORS = {
    "agmarknet": "#0072B2",
    "diksha": "#E69F00",
    "janaushadhi": "#009E73",
    "jjm_citizen_corner": "#CC79A7",
    "myscheme": "#D55E00",
    "pmfby": "#56B4E9",
}


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"Required file does not exist: {path}")
    return json.loads(path.read_text())


def configure_matplotlib() -> None:
    cache = Path(tempfile.gettempdir()) / "gov-portal-network-study-matplotlib"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(cache))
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
        "lines.linewidth": 1.3,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
    })


def save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300, bbox_inches="tight")


def percentile_degradation_figure(analysis_directory: Path) -> Path:
    import matplotlib.pyplot as plt

    summary = load_json(analysis_directory / "study_summary.json")
    rows = [row for row in summary["conditions"] if row["condition"] != "IIT baseline"]
    average = next(row for row in rows if row["condition"] == "Average")
    labels = [row["condition"].replace("Moderately degraded", "Moderately\ndegraded") for row in rows]

    def efficiency(row: dict, statistic: str) -> float:
        value = row[f"{statistic}_duration_ms"]
        reference = average[f"{statistic}_duration_ms"]
        return math.nan if value in (None, 0) else 100 * reference / value

    median_efficiency = [efficiency(row, "median") for row in rows]
    median_slowdown = [
        (row["median_duration_ms"] / average["median_duration_ms"]
         if row["median_duration_ms"] else math.nan)
        for row in rows
    ]
    x = list(range(len(rows)))
    fig, ax = plt.subplots(figsize=(7.16, 3.4))
    ax.plot(x, median_efficiency, color="#0072B2", marker="o", markerfacecolor="white",
            markersize=6, linewidth=1.8, label="Median latency efficiency")
    ax.fill_between(
        x[:4], median_efficiency[:4], 0, color="#56B4E9", alpha=0.12,
    )
    for position, (efficiency_value, slowdown, row) in enumerate(
        zip(median_efficiency, median_slowdown, rows)
    ):
        if math.isnan(efficiency_value):
            ax.scatter(position, 0, marker="x", s=45, linewidth=1.4, color="#B22222", zorder=4)
            ax.annotate(
                f"0/{row['completed_runs']}\ncompleted",
                (position, 0), xytext=(0, 9), textcoords="offset points",
                ha="center", va="bottom", fontsize=6.4, color="#7F0000",
            )
            continue
        ax.annotate(
            f"{slowdown:.2f}× duration\n({efficiency_value:.0f}% remaining)",
            (position, efficiency_value), xytext=(0, 8), textcoords="offset points",
            ha="center", va="bottom", color="#004C6D", fontsize=6.5,
        )
    ax.axhline(100, color="0.45", linestyle="--", linewidth=0.8, label="Average = 100%")
    ax.set_xticks(x, labels)
    ax.set_ylim(-4, 124)
    ax.set_ylabel("Latency efficiency relative to Average (%)")
    ax.set_title("myScheme Workflow Degradation Under Constrained Networks")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=2, loc="upper right")
    ax.text(
        0, -0.21,
        "Labels report median slowdown versus Average. Red × denotes no successful workflow; latency is unavailable.",
        transform=ax.transAxes, ha="left", va="top", fontsize=6.3,
    )
    fig.tight_layout()
    figures = analysis_directory / "figures"
    path = figures / "12_workflow_degradation_downward.png"
    save(fig, path)
    plt.close(fig)
    return path


def percentile_slowdown_curve(analysis_directory: Path) -> Path:
    """Plot direct slowdown factors downward while retaining mean and median."""
    import matplotlib.pyplot as plt

    summary = load_json(analysis_directory / "study_summary.json")
    rows = [row for row in summary["conditions"] if row["condition"] != "IIT baseline"]
    labels = [row["condition"].replace("Moderately degraded", "Moderately\ndegraded") for row in rows]
    mean_slowdown = [row.get("mean_slowdown_vs_average") for row in rows]
    median_slowdown = [row.get("median_slowdown_vs_average") for row in rows]
    x = list(range(len(rows)))

    mean_values = [value if value is not None else math.nan for value in mean_slowdown]
    median_values = [value if value is not None else math.nan for value in median_slowdown]
    fig, ax = plt.subplots(figsize=(7.16, 3.5))
    ax.plot(x, mean_values, color="#0072B2", marker="D", markerfacecolor="white",
            markersize=5, linewidth=1.6, label="Mean slowdown")
    ax.plot(x, median_values, color="#D55E00", marker="o", markerfacecolor="white",
            markersize=5, linewidth=1.6, label="Median slowdown")
    for position, (mean_value, median_value, row) in enumerate(
        zip(mean_values, median_values, rows)
    ):
        if math.isnan(mean_value) and math.isnan(median_value):
            ax.scatter(position, 6.15, marker="x", s=45, linewidth=1.4,
                       color="#B22222", zorder=4)
            ax.annotate(
                f"0/{row['completed_runs']} completed\nslowdown unavailable",
                (position, 6.15), xytext=(0, 8), textcoords="offset points",
                ha="center", va="bottom", fontsize=6.2, color="#7F0000",
            )
            continue
        ax.annotate(f"{mean_value:.2f}×", (position, mean_value), xytext=(-7, -13),
                    textcoords="offset points", ha="right", fontsize=6.3,
                    color="#0072B2")
        ax.annotate(f"{median_value:.2f}×", (position, median_value), xytext=(7, 7),
                    textcoords="offset points", ha="left", fontsize=6.3,
                    color="#D55E00")
    ax.axhline(1, color="0.45", linestyle="--", linewidth=0.8, label="Average = 1.00×")
    ax.set_xticks(x, labels)
    ax.set_ylim(6.55, 0.70)
    ax.set_ylabel("Slowdown relative to Average (×; larger is worse ↓)")
    ax.set_title("myScheme Workflow Slowdown Under Constrained Networks")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="lower left")
    ax.text(
        0, -0.21,
        "Slowdown = condition duration / Average duration. Red × is a status marker, not a numeric slowdown value.",
        transform=ax.transAxes, ha="left", va="top", fontsize=6.3,
    )
    fig.tight_layout()
    path = analysis_directory / "figures" / "13_workflow_slowdown_downward.png"
    save(fig, path)
    plt.close(fig)
    return path


def load_kmeans_batch(batch_directory: Path) -> tuple[list[dict], dict]:
    manifest = load_json(batch_directory / "batch_manifest.json")
    if manifest.get("status") != "completed":
        raise ValueError(f"K-means batch is not complete: {manifest.get('status')}")
    profiles = []
    for record in manifest["scenarios"]:
        directory = batch_directory / record["relative_directory"]
        summary = load_json(directory / "summary.json")
        measurements = load_json(directory / "measurements.json")
        durations = [
            run["workflow_summary"]["duration_ms"] / 1000
            for run in measurements["runs"] if run["workflow_summary"]["success"]
        ]
        profiles.append({
            "id": record["condition"],
            "network": record["network"],
            "summary": summary,
            "measurements": measurements,
            "durations_s": durations,
        })
    return profiles, manifest


def workflow_ecdf(profiles: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.16, 3.25))
    markers = ["o", "s", "^", "D", "v"]
    for profile, marker in zip(profiles, markers):
        values = sorted(profile["durations_s"])
        y = [(index + 1) / len(values) for index in range(len(values))]
        ax.step(values, y, where="post", color=PROFILE_COLORS[profile["id"]],
                marker=marker, markersize=3.8,
                label=f"{profile['id']}: {PROFILE_NAMES[profile['id']]} (n={len(values)})")
    ax.set_xlabel("Successful workflow duration (s)")
    ax.set_ylabel("Empirical cumulative probability")
    ax.set_ylim(0, 1.04)
    ax.set_title("myScheme Workflow Duration Under K-means Network Profiles")
    ax.grid(color="0.87")
    ax.legend(frameon=False, ncol=2, loc="lower right")
    fig.tight_layout()
    path = output / "01_workflow_duration_ecdf.png"
    save(fig, path)
    plt.close(fig)
    return path


def step_latency_profiles(profiles: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    steps = list(profiles[0]["summary"]["steps"])
    x = list(range(1, len(steps) + 1))
    markers = ["o", "s", "^", "D", "v"]
    fig, ax = plt.subplots(figsize=(7.16, 3.35))
    for profile, marker in zip(profiles, markers):
        values = [
            profile["summary"]["steps"].get(step, {}).get("duration_ms", {}).get("median")
            for step in steps
        ]
        seconds = [value / 1000 if value is not None else math.nan for value in values]
        ax.plot(x, seconds, color=PROFILE_COLORS[profile["id"]], marker=marker,
                markersize=3.7, markerfacecolor="white", label=profile["id"])
    ax.set_yscale("log")
    ax.set_xticks(x, ["Step 1:\nOpen Home Page"] + [f"Step {i}" for i in x[1:]],
                  rotation=38, ha="right")
    ax.set_ylabel("Median step duration (s, log scale)")
    ax.set_title("myScheme Step Latency Under K-means Network Profiles (n=5/profile)")
    ax.grid(axis="y", which="both", color="0.87")
    ax.legend(frameon=False, ncol=5, loc="upper right")
    fig.tight_layout()
    path = output / "02_step_latency_profiles.png"
    save(fig, path)
    plt.close(fig)
    return path


def request_workflow_response(profiles: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.16, 3.25))
    for profile in profiles:
        summary = profile["summary"]
        request_ms = summary["workflow"]["requests"]["mean_request_duration_ms"]
        workflow_ms = summary["workflow"]["duration_ms"]["median"]
        loss = profile["network"]["download_loss_pct"]
        size = 28 + 7 * math.sqrt(loss)
        ax.scatter(request_ms / 1000, workflow_ms / 1000, s=size,
                   color=PROFILE_COLORS[profile["id"]], edgecolor="black", linewidth=0.5)
        ax.annotate(profile["id"], (request_ms / 1000, workflow_ms / 1000),
                    xytext=(5, 4), textcoords="offset points", fontsize=7)
    ax.set_xlabel("Mean request duration (s)")
    ax.set_ylabel("Median workflow duration (s)")
    ax.set_title("myScheme Request Delay and End-to-End Workflow Cost")
    ax.margins(x=0.10, y=0.10)
    ax.grid(color="0.87")
    mapping = (
        "D1: Higher DL  ·  D2: Constrained DL  ·  D3: Loss-affected DL\n"
        "U1: Higher UL  ·  U2: Constrained UL"
    )
    ax.text(0, -0.20, "Marker area increases with configured downlink loss.",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.3)
    ax.text(0, -0.28, mapping, transform=ax.transAxes, ha="left", va="top", fontsize=6.0)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    path = output / "03_request_vs_workflow_latency.png"
    save(fig, path)
    plt.close(fig)
    return path


def profile_outcomes(profiles: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    labels = [profile["id"] for profile in profiles]
    x = list(range(len(profiles)))
    download = [profile["network"]["download_mbps"] for profile in profiles]
    upload = [profile["network"]["upload_mbps"] for profile in profiles]
    rtt = [profile["network"]["rtt_ms"] for profile in profiles]
    loss = [profile["network"]["download_loss_pct"] for profile in profiles]
    median = [profile["summary"]["workflow"]["duration_ms"]["median"] / 1000 for profile in profiles]

    fig, axes = plt.subplots(2, 2, figsize=(7.16, 5.0), sharex=True, layout="constrained")
    throughput, latency, loss_ax, outcome = axes.flat
    width = 0.34
    throughput.bar([value - width / 2 for value in x], download, width,
                   color="#0072B2", edgecolor="black", linewidth=0.4, label="Download")
    throughput.bar([value + width / 2 for value in x], upload, width,
                   color="#E69F00", edgecolor="black", linewidth=0.4, label="Upload")
    throughput.set_yscale("log")
    throughput.set_ylabel("Throughput (Mbps, log)")
    throughput.set_title("Configured Throughput")
    throughput.legend(frameon=False, ncol=2)

    latency.bar(x, rtt, color=[PROFILE_COLORS[p["id"]] for p in profiles],
                edgecolor="black", linewidth=0.4)
    latency.set_ylabel("RTT setting (ms)")
    latency.set_title("Configured RTT")

    loss_ax.bar(x, loss, color=[PROFILE_COLORS[p["id"]] for p in profiles],
                edgecolor="black", linewidth=0.4)
    loss_ax.set_ylabel("Downlink loss (%)")
    loss_ax.set_title("Configured Loss")

    outcome.bar(x, median, color=[PROFILE_COLORS[p["id"]] for p in profiles],
                edgecolor="black", linewidth=0.4)
    for position, value in enumerate(median):
        outcome.annotate(f"{value:.1f}", (position, value), xytext=(0, 5),
                         textcoords="offset points", ha="center", fontsize=6.3)
    outcome.set_ylabel("Median workflow duration (s)")
    outcome.set_title("Observed myScheme Outcome (n=5/profile)")

    for ax in axes.flat:
        ax.set_xticks(x, labels)
        ax.grid(axis="y", color="0.87")
        ax.set_axisbelow(True)
    fig.suptitle("myScheme K-means Profiles: Network Settings and Workflow Outcome", fontsize=9.5)
    path = output / "04_profile_settings_and_outcomes.png"
    save(fig, path)
    plt.close(fig)
    return path


def homepage_workflow_cost(profiles: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    labels = [profile["id"] for profile in profiles]
    x = list(range(len(profiles)))
    homepage = [
        profile["summary"]["steps"]["open_homepage"]["duration_ms"]["median"] / 1000
        for profile in profiles
    ]
    overall = [
        profile["summary"]["workflow"]["duration_ms"]["median"] / 1000
        for profile in profiles
    ]
    share = [100 * page / total for page, total in zip(homepage, overall)]
    fig, (duration_ax, share_ax) = plt.subplots(
        1, 2, figsize=(7.16, 3.2), gridspec_kw={"width_ratios": [1.45, 1]},
        layout="constrained",
    )
    for position, profile, page, total in zip(x, profiles, homepage, overall):
        color = PROFILE_COLORS[profile["id"]]
        duration_ax.plot([position, position], [page, total], color=color, linewidth=2)
        duration_ax.scatter(position, page, marker="o", s=30, facecolor="white",
                            edgecolor=color, linewidth=1.2, zorder=3)
        duration_ax.scatter(position, total, marker="D", s=28, color=color,
                            edgecolor="black", linewidth=0.35, zorder=3)
    duration_ax.scatter([], [], marker="o", facecolor="white", edgecolor="black",
                        label="Homepage median")
    duration_ax.scatter([], [], marker="D", color="0.35", label="Workflow median")
    duration_ax.set_ylabel("Duration (s)")
    duration_ax.set_title("Homepage and Complete Workflow")
    duration_ax.legend(frameon=False, loc="upper left")

    bars = share_ax.bar(x, share, color=[PROFILE_COLORS[p["id"]] for p in profiles],
                        edgecolor="black", linewidth=0.4)
    for bar, value in zip(bars, share):
        share_ax.text(bar.get_x() + bar.get_width() / 2, value + 1, f"{value:.0f}%",
                      ha="center", va="bottom", fontsize=6.4)
    share_ax.set_ylim(0, max(share) * 1.18)
    share_ax.set_ylabel("Homepage / workflow median (%)")
    share_ax.set_title("Homepage Share of Workflow Cost")
    for ax in (duration_ax, share_ax):
        ax.set_xticks(x, labels)
        ax.grid(axis="y", color="0.87")
        ax.set_axisbelow(True)
    fig.suptitle("myScheme Loading Cost Under K-means Network Profiles", fontsize=9.5)
    path = output / "05_homepage_workflow_cost.png"
    save(fig, path)
    plt.close(fig)
    return path


def discover_kmeans_batches(root: Path) -> list[Path]:
    """Select the largest latest completed batch for every portal."""
    selected = []
    for portal_directory in sorted(path for path in root.iterdir() if path.is_dir()):
        controlled = portal_directory / "controlled"
        candidates = []
        for manifest_path in controlled.glob("*/batch_manifest.json"):
            manifest = load_json(manifest_path)
            if manifest.get("status") == "completed":
                candidates.append((int(manifest.get("runs", 0)), manifest_path.parent.name,
                                   manifest_path.parent))
        if candidates:
            selected.append(max(candidates)[2])
    if not selected:
        raise ValueError(f"No completed K-means batches found below {root}")
    return selected


def load_cross_portal_data(root: Path) -> tuple[list[dict], list[dict]]:
    datasets = []
    rows = []
    for batch in discover_kmeans_batches(root):
        profiles, manifest = load_kmeans_batch(batch)
        portal = manifest["portal"]
        profile_by_id = {profile["id"]: profile for profile in profiles}
        missing = set(PROFILE_NAMES) - set(profile_by_id)
        if missing:
            raise ValueError(f"{batch} is missing profiles: {', '.join(sorted(missing))}")
        datasets.append({
            "portal": portal,
            "portal_name": PORTAL_NAMES.get(portal, portal.replace("_", " ").title()),
            "batch": batch,
            "manifest": manifest,
            "profiles": profile_by_id,
        })
        for profile_id in PROFILE_NAMES:
            profile = profile_by_id[profile_id]
            summary = profile["summary"]
            runs = summary["runs"]
            workflow = summary["workflow"]
            homepage = summary["steps"].get("open_homepage", {}).get("duration_ms", {})
            median_ms = workflow["duration_ms"]["median"]
            rows.append({
                "portal": portal,
                "portal_name": PORTAL_NAMES.get(portal, portal),
                "profile": profile_id,
                "profile_name": PROFILE_NAMES[profile_id],
                "requested_runs": runs["requested"],
                "completed_runs": runs["completed"],
                "successful_runs": runs["successful"],
                "success_rate": runs["success_rate"],
                "mean_workflow_s": workflow["duration_ms"]["mean"] / 1000,
                "median_workflow_s": median_ms / 1000,
                "median_homepage_s": homepage.get("median") / 1000,
                "homepage_share_pct": 100 * homepage.get("median") / median_ms,
                "mean_request_duration_s": workflow["requests"]["mean_request_duration_ms"] / 1000,
                "mean_downlink_mb_per_run": (
                    workflow["activity"]["transfer"]["mean_downlink_bytes_per_run"] / 1_000_000
                ),
            })
    return datasets, rows


def _matrix(datasets: list[dict], value_getter) -> list[list[float]]:
    return [
        [value_getter(dataset["profiles"][profile_id]) for profile_id in PROFILE_NAMES]
        for dataset in datasets
    ]


def cross_portal_duration_heatmap(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    values = np.array(_matrix(
        datasets, lambda profile: profile["summary"]["workflow"]["duration_ms"]["median"] / 1000,
    ))
    fig, ax = plt.subplots(figsize=(7.16, 3.6))
    image = ax.imshow(values, cmap="YlOrRd", aspect="auto", vmin=0)
    for row, dataset in enumerate(datasets):
        for column, profile_id in enumerate(PROFILE_NAMES):
            runs = dataset["profiles"][profile_id]["summary"]["runs"]
            ax.text(column, row, f"{values[row, column]:.1f} s\n{runs['successful']}/{runs['requested']} success",
                    ha="center", va="center", fontsize=6.5,
                    color="white" if values[row, column] > values.max() * 0.55 else "black")
    ax.set_xticks(range(len(PROFILE_NAMES)), [SHORT_PROFILE_NAMES[key] for key in PROFILE_NAMES])
    ax.set_yticks(range(len(datasets)), [dataset["portal_name"] for dataset in datasets])
    ax.set_title("Workflow Time Across Portals and K-means Network Profiles")
    colorbar = fig.colorbar(image, ax=ax, pad=0.02)
    colorbar.set_label("Median successful workflow duration (s)")
    ax.text(0, -0.22, "Each cell reports median duration and successful/requested runs; N=5 per profile.",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.4)
    fig.tight_layout()
    path = output / "01_cross_portal_workflow_heatmap.png"
    save(fig, path)
    plt.close(fig)
    return path


def cross_portal_penalty_heatmap(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    durations = np.array(_matrix(
        datasets, lambda profile: profile["summary"]["workflow"]["duration_ms"]["median"] / 1000,
    ))
    penalties = durations / durations.min(axis=1, keepdims=True)
    fig, ax = plt.subplots(figsize=(7.16, 3.55))
    image = ax.imshow(penalties, cmap="Blues", aspect="auto", vmin=1, vmax=max(2, penalties.max()))
    for row in range(len(datasets)):
        for column in range(len(PROFILE_NAMES)):
            value = penalties[row, column]
            ax.text(column, row, f"{value:.2f}×", ha="center", va="center", fontsize=7,
                    color="white" if value > penalties.max() * 0.62 else "black")
    ax.set_xticks(range(len(PROFILE_NAMES)), list(PROFILE_NAMES))
    ax.set_yticks(range(len(datasets)), [dataset["portal_name"] for dataset in datasets])
    ax.set_title("Within-Portal Performance Penalty Under Each Network Profile")
    colorbar = fig.colorbar(image, ax=ax, pad=0.02)
    colorbar.set_label("Duration / portal's fastest observed profile (×)")
    ax.text(
        0, -0.18,
        "1.00× marks each portal's fastest observed profile; this normalization is descriptive, not a baseline.",
        transform=ax.transAxes, ha="left", va="top", fontsize=6.4,
    )
    fig.tight_layout()
    path = output / "02_cross_portal_performance_penalty.png"
    save(fig, path)
    plt.close(fig)
    return path


def cross_portal_response_curves(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    x = list(range(len(PROFILE_NAMES)))
    markers = ["o", "s", "^", "D", "v", "P", "X"]
    fig, ax = plt.subplots(figsize=(7.16, 3.65))
    for dataset, marker in zip(datasets, markers):
        durations = [
            dataset["profiles"][profile_id]["summary"]["workflow"]["duration_ms"]["median"] / 1000
            for profile_id in PROFILE_NAMES
        ]
        ax.plot(x, durations, marker=marker, markersize=5, markerfacecolor="white",
                color=PORTAL_COLORS.get(dataset["portal"]), label=dataset["portal_name"])
    ax.set_xticks(x, [SHORT_PROFILE_NAMES[key] for key in PROFILE_NAMES])
    ax.set_ylabel("Median successful workflow duration (s)")
    ax.set_title("How Each Portal Responds to the Same Network Profiles")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    ax.text(0, -0.23, "Lines connect peer profiles to reveal response shape; they do not imply an ordered scale.",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.4)
    fig.tight_layout()
    path = output / "03_cross_portal_response_curves.png"
    save(fig, path)
    plt.close(fig)
    return path


def cross_portal_reliability(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    rates = np.array(_matrix(datasets, lambda profile: profile["summary"]["runs"]["success_rate"] * 100))
    fig, ax = plt.subplots(figsize=(7.16, 3.45))
    image = ax.imshow(rates, cmap="RdYlGn", aspect="auto", vmin=0, vmax=100)
    for row, dataset in enumerate(datasets):
        for column, profile_id in enumerate(PROFILE_NAMES):
            runs = dataset["profiles"][profile_id]["summary"]["runs"]
            ax.text(column, row, f"{runs['successful']}/{runs['requested']}\n({rates[row, column]:.0f}%)",
                    ha="center", va="center", fontsize=6.8)
    ax.set_xticks(range(len(PROFILE_NAMES)), list(PROFILE_NAMES))
    ax.set_yticks(range(len(datasets)), [dataset["portal_name"] for dataset in datasets])
    ax.set_title("Workflow Completion Reliability Across Portals")
    colorbar = fig.colorbar(image, ax=ax, pad=0.02)
    colorbar.set_label("Successful workflows (%)")
    ax.text(0, -0.16, "Cells show successful/requested runs and observed success percentage (N=5/profile).",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.4)
    fig.tight_layout()
    path = output / "04_cross_portal_completion_reliability.png"
    save(fig, path)
    plt.close(fig)
    return path


def profile_duration_distribution(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt

    profile_values = []
    for profile_id in PROFILE_NAMES:
        profile_values.append([
            dataset["profiles"][profile_id]["summary"]["workflow"]["duration_ms"]["median"] / 1000
            for dataset in datasets
        ])
    fig, ax = plt.subplots(figsize=(7.16, 3.6))
    boxes = ax.boxplot(profile_values, patch_artist=True, widths=0.55, showfliers=False,
                       medianprops={"color": "black", "linewidth": 1.2})
    for box, profile_id in zip(boxes["boxes"], PROFILE_NAMES):
        box.set_facecolor(PROFILE_COLORS[profile_id])
        box.set_alpha(0.55)
    for portal_index, dataset in enumerate(datasets):
        values = [profile_values[index][portal_index] for index in range(len(PROFILE_NAMES))]
        ax.plot(range(1, len(PROFILE_NAMES) + 1), values, linestyle="none", marker="o", markersize=3.6,
                color=PORTAL_COLORS.get(dataset["portal"]), label=dataset["portal_name"])
    ax.set_xticks(range(1, len(PROFILE_NAMES) + 1), [SHORT_PROFILE_NAMES[key] for key in PROFILE_NAMES])
    ax.set_ylabel("Portal median workflow duration (s)")
    ax.set_title("Cross-Portal Distribution of Workflow Time by Network Profile")
    ax.grid(axis="y", color="0.87")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=3, loc="upper left")
    ax.text(0, -0.23, "Boxes summarize six portal-level medians; colored points identify individual portals.",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.4)
    fig.tight_layout()
    path = output / "05_profile_duration_distribution.png"
    save(fig, path)
    plt.close(fig)
    return path


def homepage_share_heatmap(datasets: list[dict], output: Path) -> Path:
    import matplotlib.pyplot as plt
    import numpy as np

    shares = np.array(_matrix(datasets, lambda profile: (
        100 * profile["summary"]["steps"]["open_homepage"]["duration_ms"]["median"]
        / profile["summary"]["workflow"]["duration_ms"]["median"]
    )))
    fig, ax = plt.subplots(figsize=(7.16, 3.45))
    image = ax.imshow(shares, cmap="PuBuGn", aspect="auto", vmin=0, vmax=100)
    for row in range(len(datasets)):
        for column in range(len(PROFILE_NAMES)):
            ax.text(column, row, f"{shares[row, column]:.0f}%", ha="center", va="center", fontsize=7,
                    color="white" if shares[row, column] > 62 else "black")
    ax.set_xticks(range(len(PROFILE_NAMES)), list(PROFILE_NAMES))
    ax.set_yticks(range(len(datasets)), [dataset["portal_name"] for dataset in datasets])
    ax.set_title("Homepage Loading Share of End-to-End Workflow Time")
    colorbar = fig.colorbar(image, ax=ax, pad=0.02)
    colorbar.set_label("Homepage median / workflow median (%)")
    ax.text(0, -0.16, "Higher values indicate that initial page loading dominates the measured workflow.",
            transform=ax.transAxes, ha="left", va="top", fontsize=6.4)
    fig.tight_layout()
    path = output / "06_homepage_share_heatmap.png"
    save(fig, path)
    plt.close(fig)
    return path


def write_cross_portal_tables(rows: list[dict], output: Path) -> tuple[Path, Path]:
    csv_path = output / "cross_portal_summary.csv"
    json_path = output / "cross_portal_summary.json"
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps(rows, indent=2) + "\n")
    return csv_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--percentile-analysis", type=Path)
    parser.add_argument("--kmeans-controlled", type=Path,
                        help="Legacy single-batch argument; its results_kmean_profiles root is discovered")
    parser.add_argument("--kmeans-root", type=Path, default=Path("results_kmean_profiles"))
    parser.add_argument("--kmeans-output", type=Path,
                        default=Path("results_kmean_profiles/figures_overall"))
    args = parser.parse_args()
    configure_matplotlib()
    percentile_path = None
    percentile_slowdown_path = None
    if args.percentile_analysis:
        from scripts.analyze_portal_study import plot_overall_slowdown

        percentile_summary = load_json(args.percentile_analysis / "study_summary.json")
        percentile_figures = args.percentile_analysis / "figures"
        percentile_rows = [dict(row) for row in percentile_summary["conditions"]]
        for row in percentile_rows:
            row.setdefault("mean_slowdown_vs_reference", row.get("mean_slowdown_vs_average"))
            row.setdefault("median_slowdown_vs_reference", row.get("median_slowdown_vs_average"))
        plot_overall_slowdown(percentile_rows, percentile_figures, "Average")
        (percentile_figures / "09_workflow_performance_degradation.png").unlink(missing_ok=True)
        percentile_path = percentile_degradation_figure(args.percentile_analysis)
        percentile_slowdown_path = percentile_slowdown_curve(args.percentile_analysis)

    kmeans_root = args.kmeans_root
    if args.kmeans_controlled:
        for candidate in [args.kmeans_controlled, *args.kmeans_controlled.parents]:
            if candidate.name == "results_kmean_profiles":
                kmeans_root = candidate
                break
    datasets, rows = load_cross_portal_data(kmeans_root)
    args.kmeans_output.mkdir(parents=True, exist_ok=True)
    for old in args.kmeans_output.glob("*.png"):
        old.unlink()
    paths = [
        cross_portal_duration_heatmap(datasets, args.kmeans_output),
        cross_portal_penalty_heatmap(datasets, args.kmeans_output),
        cross_portal_response_curves(datasets, args.kmeans_output),
        cross_portal_reliability(datasets, args.kmeans_output),
        profile_duration_distribution(datasets, args.kmeans_output),
        homepage_share_heatmap(datasets, args.kmeans_output),
    ]
    table_paths = write_cross_portal_tables(rows, args.kmeans_output)
    metadata = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "percentile_source": str(args.percentile_analysis.resolve()) if args.percentile_analysis else None,
        "percentile_figure": str(percentile_path.resolve()) if percentile_path else None,
        "percentile_slowdown_figure": str(percentile_slowdown_path.resolve()) if percentile_slowdown_path else None,
        "kmeans_root": str(kmeans_root.resolve()),
        "portals": [dataset["portal"] for dataset in datasets],
        "batches": {dataset["portal"]: str(dataset["batch"].resolve()) for dataset in datasets},
        "runs_per_profile": {dataset["portal"]: dataset["manifest"]["runs"] for dataset in datasets},
        "profile_names": PROFILE_NAMES,
        "figures": [path.name for path in paths],
        "tables": [path.name for path in table_paths],
        "selection_policy": "Largest latest completed K-means batch for each portal.",
        "interpretation_limit": "Cross-portal K-means figures are descriptive; N=5 per profile is not an inferential sample.",
    }
    (args.kmeans_output / "figure_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    if percentile_path:
        print(f"Percentile figure: {percentile_path}")
    print(f"Cross-portal K-means figures: {args.kmeans_output}")
    print(f"Portals included: {', '.join(dataset['portal_name'] for dataset in datasets)}")


if __name__ == "__main__":
    main()
