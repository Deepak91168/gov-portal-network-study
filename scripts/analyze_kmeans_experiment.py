"""Audit and analyze a portal's K-means profiles as peer conditions."""

import argparse
import json
from pathlib import Path

from scripts.analyze_controlled_experiment import analyze_batch
from scripts.analyze_portal_study import analyze_controlled_profiles


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controlled", type=Path, required=True,
                        help="Completed directory under results_kmean_profiles/<portal>/controlled/")
    parser.add_argument("--output", type=Path,
                        help="Output directory (default: CONTROLLED/analysis)")
    args = parser.parse_args()

    try:
        audit = analyze_batch(args.controlled)
        if not audit["checks_passed"]:
            parser.error("integrity audit failed:\n" + json.dumps(audit["errors"], indent=2))
        analyze_controlled_profiles(args.controlled, args.output)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
