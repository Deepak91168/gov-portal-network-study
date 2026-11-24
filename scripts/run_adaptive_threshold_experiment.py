"""Run a resumable two-layer adaptive throughput-threshold study."""

import argparse
import csv
import json
import logging
import math
import shutil
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from framework.controlled import write_json
from framework.portals import PORTALS
from scripts.analyze_controlled_experiment import analyze_batch
from scripts.run_controlled_experiment import ROOT


BASE_CONDITIONS = ROOT / "config/threshold_network_profiles.csv"
FAMILIES = ROOT / "config/threshold_scenarios.csv"
DEFAULT_RESULTS = ROOT / "results_threshold_profiles"
COARSE_PROFILES = ("P50", "P25", "P20", "P10", "P5", "P1")
ASCENDING_PROFILES = tuple(reversed(COARSE_PROFILES))
FAMILY_BY_DIRECTION = {"download": "D-THRESH", "upload": "U-THRESH"}
THROUGHPUT_KEY = {"download": "download_mbps", "upload": "upload_mbps"}
NETWORK_CONSTRAINTS = {
    "throughput": "profiled",
    "rtt": "native_live_network",
    "download_packet_loss": "P50 independent packet-drop probability",
    "upload_packet_loss": "not emulated",
}
RESULT_COLUMNS = (
    "portal", "direction", "layer", "profile", "throughput_mbps",
    "download_mbps", "upload_mbps", "rtt_ms", "download_loss_pct",
    "upload_loss_pct", "requested_runs", "completed_runs", "successful_runs",
    "failed_runs", "success_rate", "majority_outcome", "mean_duration_ms",
    "median_duration_ms", "verification_checks_passed", "status", "relative_directory",
)
BOUND_COLUMNS = (
    "portal", "direction", "status", "runs_per_profile", "layer1_profiles_tested",
    "layer2_profiles_tested", "failure_profile", "failure_throughput_mbps",
    "success_profile", "success_throughput_mbps", "interval_ratio",
)


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def update_progress(study: Path, **changes) -> dict:
    path = study / "progress.json"
    progress = json.loads(path.read_text()) if path.exists() else {}
    progress.update(changes)
    progress["updated_at"] = timestamp()
    write_json(path, progress)
    return progress


def worker_progress_message(line: str) -> str | None:
    """Keep terminal/root logs concise while launcher.log retains every line."""
    if not any(token in line for token in (
        "] Starting", "] SUCCESS |", "] FAILED |", "ERROR",
    )):
        return None
    fields = line.strip().split(" | ", 3)
    return fields[-1] if fields else line.strip()


def read_profiles(path: Path) -> dict[str, dict]:
    with path.open(newline="") as source:
        return {row["condition"].upper(): row for row in csv.DictReader(source)}


def outcome(
    successful: int, completed: int, requested: int, *, stopped_early: bool = False
) -> str:
    if stopped_early:
        if completed < 2 or completed >= requested:
            raise RuntimeError(
                f"Invalid early-stopped profile: completed {completed}/{requested} workflows"
            )
        return "pass" if successful > completed - successful else "fail"
    if completed != requested:
        raise RuntimeError(
            f"Incomplete profile: completed {completed}/{requested} valid workflows"
        )
    if requested < 1 or requested % 2 == 0:
        raise ValueError("Adaptive majority decisions require a positive odd N")
    return "pass" if successful > requested // 2 else "fail"


def profile_run_policy(manifest: dict, portal: str) -> tuple[int, int | None]:
    override = manifest.get("portal_run_policies", {}).get(portal, {})
    runs = override.get("runs_per_profile", manifest["runs_per_profile"])
    stop_after = override.get("stop_after_consecutive")
    if not isinstance(runs, int) or runs < 1 or runs % 2 == 0:
        raise ValueError(f"Invalid runs_per_profile policy for {portal}: {runs}")
    if stop_after is not None and (
        not isinstance(stop_after, int) or stop_after < 2 or stop_after >= runs
    ):
        raise ValueError(f"Invalid stop_after_consecutive policy for {portal}: {stop_after}")
    return runs, stop_after


def next_coarse_profile(tested: dict[str, str]) -> str | None:
    """Scan best-to-worst and stop immediately after the first majority failure."""
    for profile in COARSE_PROFILES:
        if tested.get(profile) == "fail":
            return None
        if profile not in tested:
            return profile
    return None


def layer1_bounds(tested: dict[str, str], profiles: dict[str, dict], direction: str) -> dict:
    key = THROUGHPUT_KEY[direction]
    if tested.get("P50") == "fail":
        return {"status": "reference_failed"}
    failed_profile = next(
        (profile for profile in COARSE_PROFILES if tested.get(profile) == "fail"),
        None,
    )
    if failed_profile is None and all(profile in tested for profile in COARSE_PROFILES):
        return {
            "status": "below_tested_range",
            "success_profile": "P1",
            "success_throughput_mbps": float(profiles["P1"][key]),
        }
    if failed_profile is None:
        return {"status": "incomplete"}
    failure_index = COARSE_PROFILES.index(failed_profile)
    if failure_index == 0:
        return {"status": "reference_failed"}
    success_profile = COARSE_PROFILES[failure_index - 1]
    if tested.get(success_profile) != "pass":
        return {"status": "incomplete"}
    return {
        "status": "identified",
        "failure_profile": failed_profile,
        "failure_throughput_mbps": float(profiles[failed_profile][key]),
        "success_profile": success_profile,
        "success_throughput_mbps": float(profiles[success_profile][key]),
    }


def geometric_midpoint(lower: float, upper: float) -> float:
    if not 0 < lower < upper:
        raise ValueError(f"Invalid positive refinement interval: {lower}, {upper}")
    return math.sqrt(lower * upper)


def bounds_message(bounds: dict) -> str:
    status = bounds.get("status", "unknown")
    if status in {"identified", "refined"}:
        return (
            f"{status}: {bounds['failure_profile']}="
            f"{float(bounds['failure_throughput_mbps']):.6f} Mbps (fail) -> "
            f"{bounds['success_profile']}="
            f"{float(bounds['success_throughput_mbps']):.6f} Mbps (pass)"
        )
    if status == "below_tested_range":
        return "below_tested_range: P1 passed"
    if status == "reference_failed":
        return "reference_failed: P50 failed"
    return status


def write_csv(path: Path, rows: list[dict], columns: tuple[str, ...]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows([{key: row.get(key) for key in columns} for row in rows])
    temporary.replace(path)


def create_study(args) -> tuple[Path, dict]:
    started = datetime.now().astimezone()
    portals = list(PORTALS) if args.all_portals else list(dict.fromkeys(args.portal or ["myscheme"]))
    directions = list(dict.fromkeys(args.direction or ["download", "upload"]))
    scope = "all-portals" if set(portals) == set(PORTALS) else "-".join(portals)
    direction_scope = "both" if len(directions) == 2 else directions[0]
    study_id = (
        f"adaptive-threshold__{scope}__{direction_scope}__n{args.runs:03d}__"
        f"{started.strftime('%Y-%m-%d_%H-%M-%S')}"
    )
    directory = (args.results_dir / study_id).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    inputs = directory / "inputs"
    inputs.mkdir()
    shutil.copyfile(BASE_CONDITIONS, inputs / BASE_CONDITIONS.name)
    shutil.copyfile(FAMILIES, inputs / FAMILIES.name)
    manifest = {
        "study_id": study_id,
        "study_design": "adaptive_two_layer_throughput_threshold",
        "status": "created",
        "started_at": started.isoformat(timespec="seconds"),
        "updated_at": timestamp(),
        "ended_at": None,
        "runs_per_profile": args.runs,
        "refinement_steps": args.refinement_steps,
        "homepage_timeout_seconds": args.homepage_timeout_seconds,
        "directions": directions,
        "portals": portals,
        "headed": args.headed,
        "network_constraints": NETWORK_CONSTRAINTS,
        "execution": "sequential",
        "planning_bounds": {
            "maximum_profiles": len(portals) * len(directions) * (6 + args.refinement_steps),
            "maximum_workflows": (
                len(portals) * len(directions) * (6 + args.refinement_steps) * args.runs
            ),
            "note": "Actual counts are lower when endpoint checks stop a direction early",
        },
        "decision_rule": {
            "pass": f"at least {args.runs // 2 + 1}/{args.runs} workflows complete",
            "fail": f"at most {args.runs // 2}/{args.runs} workflows complete",
            "duration_is_not_a_failure_criterion": True,
        },
        "layer1": {
            "method": "best-to-worst percentile scan stopping after first majority failure",
            "profile_order_best_to_worst": list(COARSE_PROFILES),
            "profile_order_low_to_high": list(ASCENDING_PROFILES),
            "maximum_profiles_per_direction": 6,
        },
        "layer2": {
            "method": "adaptive geometric midpoint search within the Layer 1 bounds",
            "maximum_profiles_per_direction": args.refinement_steps,
        },
        "inputs": {
            "conditions": f"inputs/{BASE_CONDITIONS.name}",
            "families": f"inputs/{FAMILIES.name}",
        },
    }
    if args.stop_after_consecutive is not None:
        manifest["portal_run_policies"] = {
            portal: {
                "runs_per_profile": args.runs,
                "stop_after_consecutive": args.stop_after_consecutive,
                "decision_rule": (
                    f"stop after {args.stop_after_consecutive} consecutive passes "
                    f"or failures; otherwise decide by majority after {args.runs}"
                ),
            }
            for portal in portals
        }
    write_json(directory / "study_manifest.json", manifest)
    return directory, manifest


def load_study(path: Path) -> tuple[Path, dict]:
    directory = path.resolve()
    manifest_path = directory / "study_manifest.json"
    if not manifest_path.exists():
        raise ValueError(f"Not an adaptive threshold study: {directory}")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("study_design") != "adaptive_two_layer_throughput_threshold":
        raise ValueError(f"Unsupported study manifest: {manifest_path}")
    if manifest.get("network_constraints") != NETWORK_CONSTRAINTS:
        raise ValueError(
            "This study was created with different RTT/loss emulation settings; "
            "start a new study instead of resuming it"
        )
    return directory, manifest


def profile_directory(study: Path, portal: str, direction: str, layer: int, profile: str) -> Path:
    return study / "portals" / portal / direction / f"layer_{layer}" / profile


def completed_result(directory: Path) -> dict | None:
    path = directory / "result.json"
    if not path.exists():
        return None
    result = json.loads(path.read_text())
    return result if result.get("status") == "completed" else None


def refinement_conditions(path: Path, profile: str, direction: str, throughput: float) -> None:
    base = read_profiles(BASE_CONDITIONS)["P50"]
    target = dict(base)
    target["condition"] = profile
    target["throughput_percentile"] = "adaptive refinement"
    if direction == "download":
        target["download_mbps"] = f"{throughput:.9f}"
    else:
        target["upload_mbps"] = f"{throughput:.9f}"
    columns = tuple(base)
    with path.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerow(base)
        writer.writerow(target)


def find_batch(directory: Path, portal: str) -> Path | None:
    manifests = list(directory.glob(f"{portal}/controlled/*/batch_manifest.json"))
    if len(manifests) > 1:
        raise RuntimeError(f"Expected at most one controlled batch in {directory}")
    return manifests[0].parent if manifests else None


def execute_profile(
    study: Path, manifest: dict, portal: str, direction: str, layer: int,
    profile: str, conditions: Path, scenario: str, throughput: float, logger: logging.Logger,
) -> dict:
    directory = profile_directory(study, portal, direction, layer, profile)
    cached = completed_result(directory)
    if cached:
        logger.info("SKIP %s %s L%s %s: already complete", portal, direction, layer, profile)
        return cached
    profile_runs, stop_after = profile_run_policy(manifest, portal)
    directory.mkdir(parents=True, exist_ok=True)
    batch = find_batch(directory, portal)
    if batch:
        batch_manifest = json.loads((batch / "batch_manifest.json").read_text())
        if batch_manifest.get("status") == "completed":
            command = None
        else:
            if batch_manifest.get("runs") != profile_runs:
                raise RuntimeError(
                    f"Cannot resume {batch}: saved N={batch_manifest.get('runs')} "
                    f"differs from current policy N={profile_runs}"
                )
            command = [
                sys.executable, "-m", "scripts.run_controlled_experiment",
                "--resume", str(batch),
            ]
            logger.info("RESUME %s %s L%s %s from %s", portal, direction, layer, profile, batch)
    else:
        command = [
            sys.executable, "-m", "scripts.run_controlled_experiment",
            "--portal", portal,
            "--conditions", str(conditions),
            "--families", str(study / manifest["inputs"]["families"]),
            "--results-dir", str(directory),
            "--study-design", "threshold",
            "--runs", str(profile_runs),
            "--scenario", scenario,
            "--homepage-timeout-seconds", str(manifest["homepage_timeout_seconds"]),
        ]
        if stop_after is not None:
            command.extend(["--stop-after-consecutive", str(stop_after)])
        if manifest.get("headed"):
            command.append("--headed")
    if command is not None:
        write_json(directory / "launch.json", {"argv": command, "started_at": timestamp()})
    logger.info(
        "%s %s %s L%s %s | %.6f Mbps | N=%s",
        "REUSE" if command is None else "RUN ",
        portal, direction, layer, profile, throughput,
        batch_manifest.get("runs", profile_runs) if batch else profile_runs,
    )
    update_progress(
        study,
        status="running",
        current={
            "portal": portal, "direction": direction, "layer": layer,
            "profile": profile, "throughput_mbps": throughput,
        },
        last_event="profile_started",
    )
    if command is not None:
        launch_log = directory / "launcher.log"
        with launch_log.open("a") as destination:
            destination.write(f"\n=== launch {timestamp()} ===\n")
            process = subprocess.Popen(
                command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, start_new_session=True,
            )
            assert process.stdout is not None
            try:
                for line in process.stdout:
                    destination.write(line)
                    destination.flush()
                    message = worker_progress_message(line)
                    if message:
                        logger.info(
                            "WORKER %s %s L%s %s | %s",
                            portal, direction, layer, profile, message,
                        )
                        update_progress(study, last_event=message)
                return_code = process.wait()
            except KeyboardInterrupt:
                if process.poll() is None:
                    process.send_signal(signal.SIGINT)
                    try:
                        process.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        process.terminate()
                        process.wait(timeout=10)
                raise
        if return_code:
            raise RuntimeError(f"Controlled runner exited {return_code}; see {launch_log}")
        batch = find_batch(directory, portal)
    if batch is None:
        raise RuntimeError(f"Controlled batch was not created in {directory}")
    source = json.loads((batch / "overall_summary.json").read_text())
    if len(source.get("scenarios", [])) != 1:
        raise RuntimeError(f"Expected one scenario in {batch}")
    audit = analyze_batch(batch)
    if not audit["checks_passed"]:
        raise RuntimeError(f"Integrity audit failed for {batch}: {audit['errors']}")
    row = source["scenarios"][0]
    majority = outcome(
        row["successful_runs"], row["completed_runs"], row["requested_runs"],
        stopped_early=row.get("stopped_early", False),
    )
    result = {
        "status": "completed",
        "portal": portal,
        "direction": direction,
        "layer": layer,
        "profile": profile,
        "throughput_mbps": throughput,
        "majority_outcome": majority,
        "relative_directory": str(batch.relative_to(study)),
        "completed_at": timestamp(),
        "verification_checks_passed": True,
        **{key: row.get(key) for key in (
            "download_mbps", "upload_mbps", "rtt_ms", "download_loss_pct",
            "upload_loss_pct", "requested_runs", "completed_runs", "successful_runs",
            "failed_runs", "success_rate", "mean_duration_ms", "median_duration_ms",
        )},
    }
    write_json(directory / "result.json", result)
    logger.info(
        "DONE %s %s L%s %s | %s (%s/%s successful)", portal, direction,
        layer, profile, majority.upper(), row["successful_runs"], row["requested_runs"],
    )
    update_progress(
        study,
        completed_profiles=len(collect_results(study)),
        last_event=(
            f"{portal} {direction} L{layer} {profile} {majority.upper()} "
            f"({row['successful_runs']}/{row['requested_runs']})"
        ),
    )
    return result


def collect_results(study: Path) -> list[dict]:
    rows = []
    for path in sorted(study.glob("portals/*/*/layer_*/*/result.json")):
        result = json.loads(path.read_text())
        if result.get("status") == "completed":
            rows.append(result)
    return rows


def run_layer1(study: Path, manifest: dict, portal: str, direction: str,
               profiles: dict[str, dict], logger: logging.Logger) -> dict:
    tested = {
        row["profile"]: row["majority_outcome"] for row in collect_results(study)
        if row["portal"] == portal and row["direction"] == direction and row["layer"] == 1
    }
    key = THROUGHPUT_KEY[direction]
    while (profile := next_coarse_profile(tested)) is not None:
        throughput = float(profiles[profile][key])
        result = execute_profile(
            study, manifest, portal, direction, 1, profile,
            study / manifest["inputs"]["conditions"],
            f"{profile.lower()}-{FAMILY_BY_DIRECTION[direction]}", throughput, logger,
        )
        tested[profile] = result["majority_outcome"]
    bounds = layer1_bounds(tested, profiles, direction)
    bounds["profiles_tested"] = [profile for profile in COARSE_PROFILES if profile in tested]
    return bounds


def run_layer2(study: Path, manifest: dict, portal: str, direction: str,
               bounds: dict, logger: logging.Logger) -> dict:
    if bounds["status"] != "identified":
        return {**bounds, "layer2_status": "not_applicable", "layer2_profiles": []}
    lower = float(bounds["failure_throughput_mbps"])
    upper = float(bounds["success_throughput_mbps"])
    failure_profile = bounds["failure_profile"]
    success_profile = bounds["success_profile"]
    existing = [
        row for row in collect_results(study)
        if row["portal"] == portal and row["direction"] == direction and row["layer"] == 2
    ]
    existing.sort(key=lambda row: int(row["profile"][1:]))
    for result in existing:
        if result["majority_outcome"] == "pass":
            upper, success_profile = result["throughput_mbps"], result["profile"]
        else:
            lower, failure_profile = result["throughput_mbps"], result["profile"]
    for number in range(len(existing) + 1, manifest["refinement_steps"] + 1):
        profile = f"R{number}"
        throughput = geometric_midpoint(lower, upper)
        directory = profile_directory(study, portal, direction, 2, profile)
        directory.mkdir(parents=True, exist_ok=True)
        conditions = directory / "network_profile.csv"
        if not conditions.exists():
            refinement_conditions(conditions, profile, direction, throughput)
        result = execute_profile(
            study, manifest, portal, direction, 2, profile, conditions,
            f"{profile.lower()}-{FAMILY_BY_DIRECTION[direction]}", throughput, logger,
        )
        if result["majority_outcome"] == "pass":
            upper, success_profile = throughput, profile
        else:
            lower, failure_profile = throughput, profile
    return {
        "status": "refined",
        "layer2_status": "completed",
        "failure_profile": failure_profile,
        "failure_throughput_mbps": lower,
        "success_profile": success_profile,
        "success_throughput_mbps": upper,
        "interval_ratio": upper / lower,
        "layer2_profiles": [f"R{number}" for number in range(1, manifest["refinement_steps"] + 1)],
    }


def consolidate(study: Path, manifest: dict, bounds: list[dict]) -> None:
    rows = collect_results(study)
    for portal in manifest["portals"]:
        portal_rows = [row for row in rows if row["portal"] == portal]
        portal_bounds = [row for row in bounds if row["portal"] == portal]
        directory = study / "portals" / portal
        directory.mkdir(parents=True, exist_ok=True)
        write_json(directory / "portal_summary.json", {
            "portal": portal, "profiles": portal_rows, "threshold_bounds": portal_bounds,
        })
        write_csv(directory / "portal_summary.csv", portal_rows, RESULT_COLUMNS)
        write_json(directory / "threshold_bounds.json", {"portal": portal, "bounds": portal_bounds})
        write_csv(directory / "threshold_bounds.csv", portal_bounds, BOUND_COLUMNS)
    write_json(study / "consolidated_results.json", {
        "study_id": manifest["study_id"], "status": manifest["status"],
        "profiles": rows, "threshold_bounds": bounds,
    })
    write_csv(study / "consolidated_results.csv", rows, RESULT_COLUMNS)
    write_json(study / "threshold_bounds.json", {
        "study_id": manifest["study_id"], "bounds": bounds,
    })
    write_csv(study / "threshold_bounds.csv", bounds, BOUND_COLUMNS)


def saved_bounds(study: Path, manifest: dict) -> list[dict]:
    bounds = []
    for portal in manifest["portals"]:
        for direction in manifest["directions"]:
            state_path = study / "portals" / portal / direction / "decision.json"
            if not state_path.exists():
                continue
            state = json.loads(state_path.read_text())
            layer1 = state["layer1"]
            final = state.get("layer2", layer1)
            bounds.append({
                "portal": portal,
                "direction": direction,
                "runs_per_profile": profile_run_policy(manifest, portal)[0],
                "layer1_profiles_tested": ",".join(layer1.get("profiles_tested", [])),
                "layer2_profiles_tested": ",".join(final.get("layer2_profiles", [])),
                **{key: final.get(key) for key in BOUND_COLUMNS if key not in {
                    "portal", "direction", "runs_per_profile", "layer1_profiles_tested",
                    "layer2_profiles_tested",
                }},
            })
    return bounds


def run_unmeasured_coarse_profiles(study: Path, manifest: dict, logger: logging.Logger) -> None:
    if "diksha" not in manifest["portals"]:
        raise ValueError("--run-unmeasured-coarse-profiles requires DIKSHA in the study")
    run_manifest = {
        **manifest,
        "portal_run_policies": {
            **manifest.get("portal_run_policies", {}),
            "diksha": {"runs_per_profile": 1},
        },
    }
    profiles = read_profiles(study / manifest["inputs"]["conditions"])
    for direction in manifest["directions"]:
        key = THROUGHPUT_KEY[direction]
        for profile in COARSE_PROFILES:
            directory = profile_directory(study, "diksha", direction, 1, profile)
            if completed_result(directory):
                logger.info("SKIP diksha %s L1 %s: already has a saved result",
                            direction, profile)
                continue
            throughput = float(profiles[profile][key])
            execute_profile(
                study, run_manifest, "diksha", direction, 1, profile,
                study / manifest["inputs"]["conditions"],
                f"{profile.lower()}-{FAMILY_BY_DIRECTION[direction]}",
                throughput, logger,
            )
    manifest["supplemental_runs"] = {
        "policy": "one workflow for each previously unmeasured DIKSHA coarse profile",
        "completed_at": timestamp(),
    }
    manifest["status"] = "completed"
    manifest["updated_at"] = timestamp()
    manifest.pop("error", None)
    write_json(study / "study_manifest.json", manifest)
    consolidate(study, manifest, saved_bounds(study, manifest))


def configure_logging(path: Path) -> logging.Logger:
    logger = logging.getLogger(f"adaptive-threshold.{path.name}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s | %(levelname)-5s | %(message)s")
    file_handler = logging.FileHandler(path)
    file_handler.setFormatter(formatter)
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console)
    return logger


def main(argv=None) -> Path:
    parser = argparse.ArgumentParser(description=__doc__)
    portal_group = parser.add_mutually_exclusive_group()
    portal_group.add_argument("--portal", action="append", choices=PORTALS)
    portal_group.add_argument("--all-portals", action="store_true")
    parser.add_argument("--direction", action="append", choices=("download", "upload"))
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--stop-after-consecutive", type=int,
        help="For selected portals, stop each profile after this many consecutive passes or failures",
    )
    parser.add_argument("--refinement-steps", type=int, default=3)
    parser.add_argument("--homepage-timeout-seconds", type=float, default=120)
    parser.add_argument("--layers", choices=("1", "2", "all"), default="all")
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--resume", type=Path)
    parser.add_argument(
        "--run-unmeasured-coarse-profiles",
        action="store_true",
        help="For a DIKSHA-only resumed study, run missing Layer 1 percentiles once each",
    )
    args = parser.parse_args(argv)
    if args.runs < 1 or args.runs % 2 == 0:
        parser.error("--runs must be a positive odd number")
    if args.stop_after_consecutive is not None and (
        args.stop_after_consecutive < 2 or args.stop_after_consecutive >= args.runs
    ):
        parser.error("--stop-after-consecutive must be at least 2 and less than --runs")
    if args.refinement_steps < 1:
        parser.error("--refinement-steps must be positive")
    if (
        not math.isfinite(args.homepage_timeout_seconds)
        or args.homepage_timeout_seconds <= 0
    ):
        parser.error("--homepage-timeout-seconds must be finite and positive")
    if args.resume:
        if (
            args.portal or args.all_portals or args.direction or args.headed
            or args.stop_after_consecutive is not None
        ):
            parser.error(
                "--resume uses portal, direction, browser, and run policies from the study"
            )
        if args.run_unmeasured_coarse_profiles and args.layers != "all":
            parser.error("--run-unmeasured-coarse-profiles requires the default --layers all")
        try:
            study, manifest = load_study(args.resume)
        except ValueError as error:
            parser.error(str(error))
    else:
        if args.run_unmeasured_coarse_profiles:
            parser.error("--run-unmeasured-coarse-profiles requires --resume")
        if args.layers == "2":
            parser.error("Layer 2 requires --resume of a completed Layer 1 study")
        study, manifest = create_study(args)
    logger = configure_logging(study / "experiment.log")
    profiles = read_profiles(study / manifest["inputs"]["conditions"])
    final_bounds = []
    try:
        manifest["status"] = "running"
        manifest["updated_at"] = timestamp()
        manifest["ended_at"] = None
        manifest.pop("error", None)
        write_json(study / "study_manifest.json", manifest)
        update_progress(
            study,
            study_id=manifest["study_id"],
            status="running",
            completed_profiles=len(collect_results(study)),
            maximum_profiles=manifest["planning_bounds"]["maximum_profiles"],
            current=None,
            last_event="study_started_or_resumed",
        )
        logger.info(
            "Study %s | portals=%s | directions=%s | N=%s | refinement=%s | max workflows=%s",
            manifest["study_id"], ",".join(manifest["portals"]),
            ",".join(manifest["directions"]), manifest["runs_per_profile"],
            manifest["refinement_steps"], manifest["planning_bounds"]["maximum_workflows"],
        )
        logger.info("Results directory: %s", study)
        if args.run_unmeasured_coarse_profiles:
            run_unmeasured_coarse_profiles(study, manifest, logger)
            final_bounds.extend(saved_bounds(study, manifest))
            return study
        for portal in manifest["portals"]:
            for direction in manifest["directions"]:
                logger.info("BEGIN %s %s", portal, direction)
                state_path = study / "portals" / portal / direction / "decision.json"
                if args.layers in {"1", "all"}:
                    layer1 = run_layer1(study, manifest, portal, direction, profiles, logger)
                    write_json(state_path, {"portal": portal, "direction": direction, "layer1": layer1})
                elif state_path.exists():
                    layer1 = json.loads(state_path.read_text())["layer1"]
                else:
                    raise RuntimeError(f"Missing Layer 1 decision: {state_path}")
                logger.info("LAYER 1 %s %s | %s", portal, direction, bounds_message(layer1))
                final = layer1
                if args.layers in {"2", "all"}:
                    final = run_layer2(study, manifest, portal, direction, layer1, logger)
                    write_json(state_path, {
                        "portal": portal, "direction": direction,
                        "layer1": layer1, "layer2": final,
                    })
                    logger.info(
                        "LAYER 2 %s %s | %s", portal, direction, bounds_message(final)
                    )
                final_bounds.append({
                    "portal": portal,
                    "direction": direction,
                    "runs_per_profile": profile_run_policy(manifest, portal)[0],
                    "layer1_profiles_tested": ",".join(layer1.get("profiles_tested", [])),
                    "layer2_profiles_tested": ",".join(final.get("layer2_profiles", [])),
                    **{key: final.get(key) for key in BOUND_COLUMNS if key not in {
                        "portal", "direction", "runs_per_profile", "layer1_profiles_tested",
                        "layer2_profiles_tested",
                    }},
                })
                consolidate(study, manifest, final_bounds)
        manifest["status"] = "completed"
    except BaseException as error:
        manifest["status"] = "interrupted" if isinstance(error, KeyboardInterrupt) else "aborted"
        manifest["error"] = f"{type(error).__name__}: {error}"
        logger.exception("Study stopped")
        raise
    finally:
        manifest["updated_at"] = timestamp()
        manifest["ended_at"] = timestamp()
        write_json(study / "study_manifest.json", manifest)
        consolidate(study, manifest, final_bounds)
        update_progress(
            study,
            status=manifest["status"],
            completed_profiles=len(collect_results(study)),
            current=None,
            last_event=(manifest.get("error") or f"study_{manifest['status']}"),
        )
        logger.info("Study status=%s | results=%s", manifest["status"], study)
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
    return study


if __name__ == "__main__":
    main()
