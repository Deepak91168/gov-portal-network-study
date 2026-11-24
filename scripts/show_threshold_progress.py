"""Print a compact status view for an adaptive threshold study."""

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    args = parser.parse_args()
    study = args.study.resolve()
    progress_path = study / "progress.json"
    if not progress_path.exists():
        parser.error(f"No progress.json in {study}")
    progress = json.loads(progress_path.read_text())
    print(f"Study     : {progress.get('study_id', study.name)}")
    print(f"Status    : {progress.get('status', 'unknown')}")
    print(
        "Profiles  : "
        f"{progress.get('completed_profiles', 0)}/{progress.get('maximum_profiles', '?')} "
        "(maximum; early stopping usually lowers the final total)"
    )
    current = progress.get("current")
    if current:
        print(
            "Current   : "
            f"{current['portal']} · {current['direction']} · "
            f"Layer {current['layer']} · {current['profile']} · "
            f"{current['throughput_mbps']:.6f} Mbps"
        )
    else:
        print("Current   : none")
    print(f"Last event: {progress.get('last_event', '-')}")
    print(f"Updated   : {progress.get('updated_at', '-')}")
    bounds_path = study / "threshold_bounds.json"
    if bounds_path.exists():
        bounds = json.loads(bounds_path.read_text()).get("bounds", [])
        if bounds:
            print("\nThreshold decisions:")
            for item in bounds:
                print(
                    f"  {item['portal']:<20} {item['direction']:<8} "
                    f"{item.get('status', 'unknown')}"
                )


if __name__ == "__main__":
    main()
