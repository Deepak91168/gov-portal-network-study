"""Run all five K-means network profiles with one command."""

import argparse
import json
from pathlib import Path

from framework.portals import PORTALS
from scripts.analyze_controlled_experiment import analyze_batch
from scripts.analyze_portal_study import analyze_controlled_profiles
from scripts.run_controlled_experiment import ROOT, main as controlled_main
from scripts.run_experiment import NUM_RUNS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", choices=PORTALS, default="myscheme")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--runs", type=int, default=NUM_RUNS,
                        help="Maximum valid workflows per K-means profile (default: NUM_RUNS or 10)")
    parser.add_argument("--base-rtt-ms", type=float,
                        help="Measured unshaped RTT reference; omitted means profile RTT is added")
    parser.add_argument("--preflight", action="store_true",
                        help="Validate every Mahimahi profile without portal traffic")
    parser.add_argument("--list", action="store_true", help="List the five profiles and exit")
    parser.add_argument("--resume", type=Path, help="Resume an incomplete K-means batch")
    args = parser.parse_args()

    forwarded = [
        "--portal", args.portal,
        "--conditions", str(ROOT / "config/kmeans_network_profiles.csv"),
        "--families", str(ROOT / "config/kmeans_profile_scenario.csv"),
        "--results-dir", str(ROOT / "results_kmean_profiles"),
        "--study-design", "kmeans",
        "--runs", str(args.runs),
    ]
    if args.profile:
        forwarded += ["--profile", str(args.profile)]
    if args.base_rtt_ms is not None:
        forwarded += ["--base-rtt-ms", str(args.base_rtt_ms)]
    if args.preflight:
        forwarded.append("--preflight")
    if args.list:
        forwarded.append("--list")
    elif args.resume:
        forwarded += ["--resume", str(args.resume)]
    else:
        forwarded.append("--all")
    batch_directory = controlled_main(forwarded)

    if batch_directory and not args.preflight and not args.list:
        manifest = json.loads((batch_directory / "batch_manifest.json").read_text())
        if manifest.get("status") == "completed":
            audit = analyze_batch(batch_directory)
            if audit["checks_passed"]:
                analyze_controlled_profiles(batch_directory)
            else:
                print(f"Integrity audit failed; skipping insights: {audit['errors']}")


if __name__ == "__main__":
    main()
