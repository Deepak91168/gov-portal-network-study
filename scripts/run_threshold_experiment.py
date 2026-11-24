"""Run Layer 1 throughput-threshold profiles for one or more portals."""

import argparse
import csv
import json
import math
import shutil
from datetime import datetime
from pathlib import Path

from framework.controlled import write_json
from framework.mahimahi import load_scenarios
from framework.portals import PORTALS
from scripts.analyze_controlled_experiment import analyze_batch
from scripts.run_controlled_experiment import (
    ROOT,
    close_logger,
    configure_logger,
    main as run_controlled,
)


CONDITIONS = ROOT / "config/threshold_network_profiles.csv"
FAMILIES = ROOT / "config/threshold_scenarios.csv"
DEFAULT_RESULTS = ROOT / "results_threshold_profiles"
FAMILY_DIRECTION = {"D-THRESH": "download", "U-THRESH": "upload"}
PROFILE_ORDER = ("P50", "P1", "P5", "P10", "P15", "P20", "P25")
RTT_AND_LOSS_POLICY = (
    "RTT is native live-network latency; download uses independent P50 "
    "packet drops; upload loss is not emulated"
)
SUMMARY_COLUMNS = (
    "portal", "profile", "direction", "scenario", "download_mbps", "upload_mbps",
    "rtt_ms", "download_loss_pct", "upload_loss_pct", "requested_runs", "completed_runs",
    "successful_runs", "failed_runs", "success_rate", "majority_outcome",
    "invalid_attempts", "mean_duration_ms", "median_duration_ms", "min_duration_ms",
    "max_duration_ms", "mean_failed_elapsed_ms", "median_failed_elapsed_ms", "status",
    "batch_directory", "relative_directory",
)
TRANSITION_COLUMNS = (
    "portal", "direction", "status", "profiles_expected", "profiles_complete",
    "runs_per_profile", "sample_size_warning",
    "failure_profile", "failure_throughput_mbps", "success_profile",
    "success_throughput_mbps", "candidate_interval_count", "reversal_count",
)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_summary_csv(path: Path, rows: list[dict]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        writer.writerows([{key: row.get(key) for key in SUMMARY_COLUMNS} for row in rows])
    temporary.replace(path)


def write_transition_csv(path: Path, rows: list[dict]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=TRANSITION_COLUMNS)
        writer.writeheader()
        writer.writerows([{key: row.get(key) for key in TRANSITION_COLUMNS} for row in rows])
    temporary.replace(path)


def choose_portals(args) -> list[str]:
    return list(PORTALS) if args.all_portals else list(dict.fromkeys(args.portal or ["myscheme"]))


def choose_families(directions: list[str]) -> list[str]:
    if not directions or "both" in directions:
        return list(FAMILY_DIRECTION)
    requested = set(directions)
    return [family for family, direction in FAMILY_DIRECTION.items() if direction in requested]


def create_study(args, portals: list[str], families: list[str]) -> tuple[Path, dict]:
    started = datetime.now().astimezone()
    portal_scope = "all-portals" if set(portals) == set(PORTALS) else "-".join(portals)
    direction_scope = "both" if len(families) == 2 else FAMILY_DIRECTION[families[0]]
    study_id = (
        f"threshold__{portal_scope}__{direction_scope}__n{args.runs:03d}__"
        f"{started.strftime('%Y-%m-%d_%H-%M-%S')}"
    )
    directory = (args.results_dir / study_id).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    inputs = directory / "inputs"
    inputs.mkdir()
    shutil.copyfile(CONDITIONS, inputs / CONDITIONS.name)
    shutil.copyfile(FAMILIES, inputs / FAMILIES.name)
    manifest = {
        "study_id": study_id,
        "study_design": "layer_1_independent_throughput_threshold",
        "status": "created",
        "started_at": started.isoformat(timespec="seconds"),
        "updated_at": now(),
        "ended_at": None,
        "runs_per_profile": args.runs,
        "profile_order": list(PROFILE_ORDER),
        "directions": [FAMILY_DIRECTION[family] for family in families],
        "families": families,
        "preflight_only": args.preflight,
        "headed": args.headed,
        "execution": "sequential_portals_and_profiles",
        "majority_rule": {
            "pass": f"at least {args.runs // 2 + 1}/{args.runs} workflows complete",
            "fail": f"at most {args.runs // 2}/{args.runs} workflows complete",
            "duration_is_not_a_failure_criterion": True,
        },
        "fixed_factors": {
            "download": {
                "upload_mbps": 7.113619,
                "rtt_ms": 0,
                "download_loss_pct": 0.760459,
                "upload_loss_pct": 0,
            },
            "upload": {
                "download_mbps": 31.995752,
                "rtt_ms": 0,
                "download_loss_pct": 0.760459,
                "upload_loss_pct": 0,
            },
        },
        "rtt_and_loss_policy": RTT_AND_LOSS_POLICY,
        "inputs": {
            "conditions": f"inputs/{CONDITIONS.name}",
            "families": f"inputs/{FAMILIES.name}",
        },
        "portals": [
            {"portal": portal, "status": "pending", "batch_directory": None}
            for portal in portals
        ],
    }
    write_json(directory / "study_manifest.json", manifest)
    return directory, manifest


def load_study(directory: Path) -> tuple[Path, dict]:
    directory = directory.resolve()
    path = directory / "study_manifest.json"
    if not path.exists():
        raise ValueError(f"Not a threshold study directory: {directory}")
    manifest = json.loads(path.read_text())
    if manifest.get("study_design") != "layer_1_independent_throughput_threshold":
        raise ValueError(f"Unsupported study manifest: {path}")
    if manifest.get("rtt_and_loss_policy") != RTT_AND_LOSS_POLICY:
        raise ValueError(
            "This study was created with different RTT/loss emulation settings; "
            "start a new study instead of resuming it"
        )
    return directory, manifest


def find_batch(study_directory: Path, portal: str) -> Path | None:
    parent = study_directory / "portals" / portal / "controlled"
    candidates = sorted(parent.glob("*/batch_manifest.json")) if parent.exists() else []
    if len(candidates) > 1:
        raise RuntimeError(f"Multiple batches found for {portal} inside one threshold study")
    return candidates[0].parent if candidates else None


def majority_outcome(row: dict) -> str | None:
    completed = row.get("completed_runs", 0)
    requested = row.get("requested_runs", 0)
    if completed != requested or requested % 2 == 0:
        return None
    return "pass" if row.get("successful_runs", 0) > requested // 2 else "fail"


def profile_identities(item: dict) -> list[tuple[str, str]]:
    aliases = item.get("aliases", [])
    if isinstance(aliases, str):
        aliases = aliases.split(";")
    identities = []
    for alias in aliases:
        parts = alias.strip().split("-", 1)
        if len(parts) == 2 and parts[1] in FAMILY_DIRECTION:
            identities.append((alias.strip(), parts[1]))
    return identities or [(item["scenario"], item["family"])]


def transition_interval(portal: str, direction: str, rows: list[dict]) -> dict:
    """Identify adjacent fail-to-pass bounds without hiding non-monotonic results."""
    throughput_key = "download_mbps" if direction == "download" else "upload_mbps"
    ordered = sorted(rows, key=lambda row: row[throughput_key])
    observations = [
        {
            "profile": row["profile"],
            "throughput_mbps": row[throughput_key],
            "successful_runs": row["successful_runs"],
            "completed_runs": row["completed_runs"],
            "requested_runs": row["requested_runs"],
            "majority_outcome": row["majority_outcome"],
        }
        for row in ordered
    ]
    complete = (
        len(ordered) == len(PROFILE_ORDER)
        and {row["profile"] for row in ordered} == set(PROFILE_ORDER)
        and all(row["majority_outcome"] in {"pass", "fail"} for row in ordered)
    )
    candidates = []
    reversals = []
    if complete:
        for lower, upper in zip(observations, observations[1:]):
            pair = (lower["majority_outcome"], upper["majority_outcome"])
            item = {
                "failure_profile": lower["profile"],
                "failure_throughput_mbps": lower["throughput_mbps"],
                "success_profile": upper["profile"],
                "success_throughput_mbps": upper["throughput_mbps"],
            }
            if pair == ("fail", "pass"):
                candidates.append(item)
            elif pair == ("pass", "fail"):
                reversals.append({
                    "lower_profile": lower["profile"],
                    "lower_throughput_mbps": lower["throughput_mbps"],
                    "upper_profile": upper["profile"],
                    "upper_throughput_mbps": upper["throughput_mbps"],
                })

    outcomes = [item["majority_outcome"] for item in observations]
    requested_counts = {item["requested_runs"] for item in observations}
    runs_per_profile = requested_counts.pop() if len(requested_counts) == 1 else None
    if not complete:
        status = "incomplete"
    elif len(candidates) == 1 and not reversals:
        status = "identified"
    elif outcomes and all(outcome == "pass" for outcome in outcomes):
        status = "below_tested_range"
    elif outcomes and all(outcome == "fail" for outcome in outcomes):
        status = "above_tested_range"
    else:
        status = "non_monotonic"
    primary = candidates[0] if status == "identified" else {}
    return {
        "portal": portal,
        "direction": direction,
        "status": status,
        "profiles_expected": len(PROFILE_ORDER),
        "profiles_complete": sum(
            item["majority_outcome"] in {"pass", "fail"} for item in observations
        ),
        "runs_per_profile": runs_per_profile,
        "sample_size_warning": (
            "N=1 is operational smoke-test evidence only; repeat before threshold inference"
            if runs_per_profile == 1 else None
        ),
        **primary,
        "candidate_interval_count": len(candidates),
        "reversal_count": len(reversals),
        "candidate_intervals": candidates,
        "reversals": reversals,
        "observations": observations,
    }


def audit_completed_batch(batch: Path, preflight_only: bool) -> dict | None:
    """Run the existing integrity audit; preflight batches contain no workflows."""
    if preflight_only:
        return None
    manifest = json.loads((batch / "batch_manifest.json").read_text())
    if manifest.get("status") != "completed":
        return None
    report = analyze_batch(batch)
    if not report["checks_passed"]:
        raise RuntimeError(f"Integrity audit failed for {batch}: {report['errors']}")
    return report


def consolidate(study_directory: Path, manifest: dict) -> dict:
    rows = []
    portal_summaries = []
    transitions = []
    for portal_record in manifest["portals"]:
        portal = portal_record["portal"]
        batch = find_batch(study_directory, portal)
        if batch is None:
            continue
        relative_batch = str(batch.relative_to(study_directory))
        portal_record["batch_directory"] = relative_batch
        summary_path = batch / "overall_summary.json"
        if not summary_path.exists():
            continue
        source = json.loads(summary_path.read_text())
        portal_record["status"] = source.get("status", portal_record["status"])
        portal_rows = []
        for item in source.get("scenarios", []):
            for scenario, family in profile_identities(item):
                row = {
                    "portal": portal,
                    "profile": item["condition"],
                    "direction": FAMILY_DIRECTION[family],
                    "scenario": scenario,
                    "download_mbps": item["download_mbps"],
                    "upload_mbps": item["upload_mbps"],
                    "rtt_ms": item["rtt_ms"],
                    "download_loss_pct": item["download_loss_pct"],
                    "upload_loss_pct": item.get("upload_loss_pct", 0),
                    "requested_runs": item["requested_runs"],
                    "completed_runs": item["completed_runs"],
                    "successful_runs": item["successful_runs"],
                    "failed_runs": item["failed_runs"],
                    "success_rate": item["success_rate"],
                    "invalid_attempts": item["invalid_attempts"],
                    "mean_duration_ms": item["mean_duration_ms"],
                    "median_duration_ms": item["median_duration_ms"],
                    "min_duration_ms": item["min_duration_ms"],
                    "max_duration_ms": item["max_duration_ms"],
                    "mean_failed_elapsed_ms": item.get("mean_failed_elapsed_ms"),
                    "median_failed_elapsed_ms": item.get("median_failed_elapsed_ms"),
                    "status": item["status"],
                    "batch_directory": relative_batch,
                    "relative_directory": item["relative_directory"],
                }
                row["majority_outcome"] = majority_outcome(row)
                rows.append(row)
                portal_rows.append(row)
        portal_summary = {
            "portal": portal,
            "status": source.get("status"),
            "batch_directory": relative_batch,
            "planned_workflows": source.get("planned_workflows", 0),
            "completed_workflows": source.get("completed_workflows", 0),
            "successful_workflows": source.get("successful_workflows", 0),
            "failed_workflows": source.get("failed_workflows", 0),
            "invalid_attempts": source.get("invalid_attempts", 0),
            "verification_checks_passed": (
                json.loads((batch / "verification_report.json").read_text()).get("checks_passed")
                if (batch / "verification_report.json").exists()
                else None
            ),
            "profiles": portal_rows,
        }
        portal_transitions = [
            transition_interval(
                portal, direction,
                [row for row in portal_rows if row["direction"] == direction],
            )
            for direction in manifest["directions"]
        ]
        transitions.extend(portal_transitions)
        portal_summary["transition_intervals"] = portal_transitions
        portal_summaries.append(portal_summary)
        portal_directory = study_directory / "portals" / portal
        write_json(portal_directory / "portal_summary.json", portal_summary)
        write_summary_csv(portal_directory / "portal_summary.csv", portal_rows)
        write_json(
            portal_directory / "transition_intervals.json",
            {
                "portal": portal,
                "majority_definition": manifest["majority_rule"],
                "transition_intervals": portal_transitions,
            },
        )
        write_transition_csv(
            portal_directory / "transition_intervals.csv", portal_transitions
        )

    aggregate = {
        "study_id": manifest["study_id"],
        "status": manifest["status"],
        "runs_per_profile": manifest["runs_per_profile"],
        "portal_count": len(manifest["portals"]),
        "portals_with_results": len(portal_summaries),
        "planned_workflows": sum(item["planned_workflows"] for item in portal_summaries),
        "completed_workflows": sum(item["completed_workflows"] for item in portal_summaries),
        "successful_workflows": sum(item["successful_workflows"] for item in portal_summaries),
        "failed_workflows": sum(item["failed_workflows"] for item in portal_summaries),
        "invalid_attempts": sum(item["invalid_attempts"] for item in portal_summaries),
        "portals": portal_summaries,
        "profiles": rows,
        "transition_intervals": transitions,
    }
    write_json(study_directory / "consolidated_summary.json", aggregate)
    write_summary_csv(study_directory / "consolidated_summary.csv", rows)
    write_json(
        study_directory / "transition_intervals.json",
        {
            "study_id": manifest["study_id"],
            "majority_definition": manifest["majority_rule"],
            "transition_intervals": transitions,
        },
    )
    write_transition_csv(study_directory / "transition_intervals.csv", transitions)
    manifest["updated_at"] = now()
    write_json(study_directory / "study_manifest.json", manifest)
    return aggregate


def print_profiles(families: list[str]) -> None:
    scenarios = load_scenarios(CONDITIONS, FAMILIES)
    profiles = [
        (scenario, alias, family)
        for scenario in scenarios
        for alias, family in profile_identities({
            "aliases": scenario.aliases,
            "scenario": scenario.name,
            "family": scenario.family,
        })
        if family in families
    ]
    profiles.sort(
        key=lambda item: (
            families.index(item[2]),
            PROFILE_ORDER.index(item[0].condition),
        )
    )
    print("Profile  Direction  Download Mbps  Upload Mbps  RTT ms  Down loss %")
    for scenario, _, family in profiles:
        print(
            f"{scenario.condition:<7}  {FAMILY_DIRECTION[family]:<9}  "
            f"{scenario.download_mbps:13.6f}  {scenario.upload_mbps:11.6f}  "
            f"{scenario.rtt_ms:6.4f}  {scenario.download_loss_pct:11.6f}"
        )


def main(argv=None) -> Path | None:
    parser = argparse.ArgumentParser(description=__doc__)
    portals = parser.add_mutually_exclusive_group()
    portals.add_argument("--portal", action="append", choices=PORTALS,
                         help="Portal to run; repeatable (default: myscheme)")
    portals.add_argument("--all-portals", action="store_true")
    parser.add_argument("--direction", action="append", choices=("download", "upload", "both"),
                        help="Direction to vary; repeatable (default: both)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument(
        "--headed", action="store_true",
        help="Show each browser for this new study; saved and reused on resume",
    )
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--resume", type=Path, help="Resume an existing Layer 1 study directory")
    args = parser.parse_args(argv)

    if args.runs < 1 or args.runs % 2 == 0:
        parser.error("--runs must be a positive odd number so the majority outcome cannot tie")
    families = choose_families(args.direction or [])
    if args.list:
        print_profiles(families)
        return None

    if args.resume:
        if args.portal or args.all_portals or args.direction or args.headed:
            parser.error(
                "--resume uses the portal, direction, and browser mode saved in the study"
            )
        try:
            study_directory, manifest = load_study(args.resume)
        except ValueError as exc:
            parser.error(str(exc))
        families = manifest["families"]
    else:
        study_directory, manifest = create_study(args, choose_portals(args), families)

    logger = configure_logger(
        f"threshold.{manifest['study_id']}", study_directory / "experiment.log", console=True
    )
    logger.info("Study %s | portals=%s | directions=%s | N=%s", manifest["study_id"],
                ",".join(item["portal"] for item in manifest["portals"]),
                ",".join(manifest["directions"]), manifest["runs_per_profile"])
    try:
        manifest.pop("error", None)
        manifest["status"] = "running"
        consolidate(study_directory, manifest)
        for portal_record in manifest["portals"]:
            portal = portal_record["portal"]
            expected = "preflight_passed" if manifest["preflight_only"] else "completed"
            if portal_record["status"] == expected:
                batch = find_batch(study_directory, portal)
                audit_completed_batch(batch, manifest["preflight_only"])
                logger.info("Skipping completed portal %s", portal)
                continue
            batch = find_batch(study_directory, portal)
            if batch:
                forwarded = ["--resume", str(batch)]
                logger.info("Resuming portal %s from %s", portal, batch)
            else:
                forwarded = [
                    "--portal", portal,
                    "--conditions", str(study_directory / manifest["inputs"]["conditions"]),
                    "--families", str(study_directory / manifest["inputs"]["families"]),
                    "--results-dir", str(study_directory / "portals"),
                    "--study-design", "threshold",
                    "--runs", str(manifest["runs_per_profile"]),
                ]
                for family in families:
                    forwarded += ["--family", family]
                if manifest["preflight_only"]:
                    forwarded.append("--preflight")
                if manifest.get("headed", False):
                    forwarded.append("--headed")
                logger.info("Starting portal %s", portal)
            try:
                run_controlled(forwarded)
            finally:
                consolidate(study_directory, manifest)
            batch = find_batch(study_directory, portal)
            batch_manifest = json.loads((batch / "batch_manifest.json").read_text())
            portal_record["status"] = batch_manifest["status"]
            audit_completed_batch(batch, manifest["preflight_only"])
            consolidate(study_directory, manifest)
            logger.info("Portal %s status=%s", portal, portal_record["status"])
        expected = "preflight_passed" if manifest["preflight_only"] else "completed"
        manifest["status"] = (
            expected if all(item["status"] == expected for item in manifest["portals"])
            else "incomplete"
        )
    except BaseException as exc:
        manifest["status"] = "interrupted" if isinstance(exc, KeyboardInterrupt) else "aborted"
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        logger.exception("Study stopped")
        raise
    finally:
        manifest["ended_at"] = now()
        aggregate = consolidate(study_directory, manifest)
        logger.info("Study status=%s | portals=%s/%s | workflows=%s/%s | success=%s | "
                    "failed=%s | invalid=%s", manifest["status"],
                    aggregate["portals_with_results"], aggregate["portal_count"],
                    aggregate["completed_workflows"], aggregate["planned_workflows"],
                    aggregate["successful_workflows"], aggregate["failed_workflows"],
                    aggregate["invalid_attempts"])
        logger.info("Results: %s", study_directory)
        close_logger(logger)
    return study_directory


if __name__ == "__main__":
    main()
