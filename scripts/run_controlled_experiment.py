"""Run registered portal workflows under static Mahimahi conditions."""
import argparse
import csv
import hashlib
import json
import logging
import math
import os
import random
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from framework.controlled import WORKFLOW_LIMIT_SECONDS, failed_payload, supervise, write_json
from framework.mahimahi import (
    check_installation, child_environment, command, detect_link_format,
    load_scenarios, prepare_network,
)
from framework.portals import PORTALS
from scripts.run_experiment import NUM_RUNS, create_summary, load_profile, log_final_summary


ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILES = (
    "framework/browser.py", "framework/controlled.py", "framework/mahimahi.py",
    "framework/metrics.py", "framework/portals.py", "scripts/controlled_worker.py",
    "scripts/run_controlled_experiment.py", "scripts/run_experiment.py",
    "scripts/run_kmeans_experiment.py", "scripts/analyze_kmeans_experiment.py",
    "scripts/run_threshold_experiment.py", "scripts/run_adaptive_threshold_experiment.py",
)
ZERO_SUCCESS_STOP_AFTER = 30
PORTAL_REACHABILITY_TIMEOUT_SECONDS = 10
EXECUTION_CONDITION_ORDER = (
    "Average",
    "Moderately degraded",
    "Degraded",
    "Poor",
    "Very poor",
    "Extreme",
)
THRESHOLD_PROFILE_ORDER = ("P50", "P1", "P5", "P10", "P15", "P20", "P25")


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def configure_logger(
    name: str, path: Path, *, console: bool = False, portal: str | None = None
) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    tag = f"{portal.upper():<20} | " if portal else ""
    formatter = logging.Formatter(f"%(asctime)s | %(levelname)-5s | {tag}%(message)s",
                                  datefmt="%Y-%m-%d %H:%M:%S")
    handler = logging.FileHandler(path)
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        logger.addHandler(stream)
    logger.propagate = False
    return logger


def close_logger(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def concise_error(error: str | None) -> str:
    """Return one useful terminal line while full diagnostics stay in process.log."""
    if not error:
        return "unspecified failure"
    first_line = next((line.strip() for line in str(error).splitlines() if line.strip()), "")
    return first_line.removeprefix("Error: ") or "unspecified failure"


def source_fingerprint() -> dict:
    names = set(SOURCE_FILES)
    names.update(str(path.relative_to(ROOT)) for path in (ROOT / "portals").rglob("*.py"))
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in sorted(names)}


def scenario_directory(scenario, condition_number: int, *, family: str | None = None,
                       requested_aliases: list[str] | None = None) -> Path:
    family = family or scenario.family
    active_aliases = scenario.aliases if requested_aliases is None else requested_aliases
    if scenario.condition.lower() == "average" and len(active_aliases) > 1:
        leaf = ("download-reference" if scenario.family.startswith("D-")
                else "upload-bidirectional-reference")
    else:
        leaf = family
    return Path("conditions") / f"{condition_number:02d}_{slug(scenario.condition)}" / leaf


def selected_identity(scenario, requested_aliases: list[str]) -> tuple[str, str]:
    """Use the requested label when a deduplicated profile has one selected alias."""
    if len(requested_aliases) == 1:
        name = requested_aliases[0]
        return name, name.split("-", 1)[1]
    return scenario.name, scenario.family


def should_stop_after_zero_successes(requested_runs: int, runs: list[dict]) -> bool:
    return (
        requested_runs > ZERO_SUCCESS_STOP_AFTER
        and len(runs) >= ZERO_SUCCESS_STOP_AFTER
        and not any(run["workflow_summary"]["success"] for run in runs)
    )


def consecutive_outcome(runs: list[dict], threshold: int | None) -> str | None:
    if threshold is None or len(runs) < threshold:
        return None
    recent = runs[-threshold:]
    if all(run["workflow_summary"]["success"] for run in recent):
        return "pass"
    if all(not run["workflow_summary"]["success"] for run in recent):
        return "fail"
    return None


def order_scenarios_for_execution(scenarios):
    """Order conditions from the reference profile toward the harshest profile."""
    rank = {condition: index for index, condition in enumerate(EXECUTION_CONDITION_ORDER)}
    return sorted(
        scenarios,
        key=lambda scenario: rank.get(scenario.condition, len(rank)),
    )


def order_threshold_scenarios(scenarios):
    """Run each independent direction from P50, then worst toward better."""
    family_rank = {"D-THRESH": 0, "U-THRESH": 1}
    profile_rank = {name: index for index, name in enumerate(THRESHOLD_PROFILE_ORDER)}
    return sorted(
        scenarios,
        key=lambda scenario: (
            family_rank.get(scenario.family, len(family_rank)),
            profile_rank.get(scenario.condition.upper(), len(profile_rank)),
        ),
    )


def portal_reachable(url: str, timeout: float = PORTAL_REACHABILITY_TIMEOUT_SECONDS) -> tuple[bool, str]:
    """Check the live, unshaped portal path after a connection-refused result."""
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        # Any HTTP response proves that the upstream path accepted a connection.
        return True, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = [
        "condition", "scenario", "family", "aliases", "download_mbps", "upload_mbps",
        "rtt_ms", "download_loss_pct", "upload_loss_pct", "requested_runs", "completed_runs",
        "successful_runs", "failed_runs", "success_rate", "invalid_attempts",
        "stopped_early", "stopping_reason", "approximate_95pct_upper_success_rate",
        "mean_duration_ms", "median_duration_ms", "stddev_duration_ms",
        "min_duration_ms", "max_duration_ms", "status", "relative_directory",
        "mean_failed_elapsed_ms", "median_failed_elapsed_ms",
    ]
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows([{key: row.get(key) for key in columns} for row in rows])
    temporary.replace(path)


def scenario_row(record: dict, batch_directory: Path) -> dict:
    directory = batch_directory / record["relative_directory"]
    summary_path = directory / "summary.json"
    config_path = directory / "scenario.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    network = config.get("network", record["network"])
    runs = summary.get("runs", {})
    duration = summary.get("workflow", {}).get("duration_ms", {})
    failed_elapsed = summary.get("workflow", {}).get("failed_elapsed_ms", {})
    early = summary.get("early_stopping", {})
    return {
        "condition": record["condition"], "scenario": record["name"],
        "family": record["family"], "aliases": ";".join(record["aliases"]),
        "download_mbps": network["download_mbps"], "upload_mbps": network["upload_mbps"],
        "rtt_ms": network["rtt_ms"], "download_loss_pct": network["download_loss_pct"],
        "upload_loss_pct": network.get("upload_loss_pct", 0),
        "requested_runs": runs.get("requested", record["requested_runs"]),
        "completed_runs": runs.get("completed", 0), "successful_runs": runs.get("successful", 0),
        "failed_runs": runs.get("failed", 0), "success_rate": runs.get("success_rate", 0),
        "invalid_attempts": summary.get("invalid_attempts", 0),
        "stopped_early": early.get("stopped_early", False),
        "stopping_reason": early.get("stopping_reason"),
        "approximate_95pct_upper_success_rate": early.get(
            "approximate_95pct_upper_success_rate"
        ),
        "mean_duration_ms": duration.get("mean"), "median_duration_ms": duration.get("median"),
        "stddev_duration_ms": duration.get("stddev"), "min_duration_ms": duration.get("min"),
        "max_duration_ms": duration.get("max"), "status": summary.get("status", "pending"),
        "mean_failed_elapsed_ms": failed_elapsed.get("mean"),
        "median_failed_elapsed_ms": failed_elapsed.get("median"),
        "relative_directory": record["relative_directory"],
    }


def save_batch(batch_directory: Path, manifest: dict) -> dict:
    rows = [scenario_row(record, batch_directory) for record in manifest["scenarios"]]
    completed = sum(row["completed_runs"] for row in rows)
    successful = sum(row["successful_runs"] for row in rows)
    failed = sum(row["failed_runs"] for row in rows)
    invalid = sum(row["invalid_attempts"] for row in rows)
    stopped_rows = [row for row in rows if row["stopped_early"]]
    condition_names = {row["condition"] for row in rows}
    stopped_conditions = {row["condition"] for row in stopped_rows}
    fully_completed_conditions = {
        condition for condition in condition_names
        if all(
            row["completed_runs"] == row["requested_runs"] and not row["stopped_early"]
            for row in rows if row["condition"] == condition
        )
    }
    aggregate = {
        "batch_id": manifest["batch_id"], "portal": manifest["portal"],
        "status": manifest["status"], "repetitions_per_scenario": manifest["runs"],
        "unique_scenarios": len(rows), "planned_workflows": manifest["planned_workflows"],
        "completed_workflows": completed, "successful_workflows": successful,
        "failed_workflows": failed, "invalid_attempts": invalid,
        "executed_valid_workflows": completed,
        "scenarios_stopped_early": len(stopped_rows),
        "conditions_stopped_early": len(stopped_conditions),
        "conditions_completed_fully": len(fully_completed_conditions),
        "success_rate": successful / completed if completed else 0,
        "note": "Durations are compared per scenario; no grand duration mean combines unlike networks.",
        "scenarios": rows,
    }
    manifest.update(completed_workflows=completed, successful_workflows=successful,
                    failed_workflows=failed, invalid_attempts=invalid,
                    executed_valid_workflows=completed,
                    scenarios_stopped_early=len(stopped_rows),
                    conditions_stopped_early=len(stopped_conditions),
                    conditions_completed_fully=len(fully_completed_conditions),
                    updated_at=now())
    write_json(batch_directory / "batch_manifest.json", manifest)
    write_json(batch_directory / "overall_summary.json", aggregate)
    write_csv(batch_directory / "overall_summary.csv", rows)
    by_condition = {}
    for row in rows:
        by_condition.setdefault(row["condition"], []).append(row)
    for condition, condition_rows in by_condition.items():
        directory = batch_directory / Path(condition_rows[0]["relative_directory"]).parent
        directory.mkdir(parents=True, exist_ok=True)
        condition_completed = sum(row["completed_runs"] for row in condition_rows)
        condition_summary = {
            "condition": condition,
            "status": ("completed" if all(row["status"] == "completed" for row in condition_rows)
                       else "preflight_passed" if all(row["status"] == "preflight_passed" for row in condition_rows)
                       else "incomplete"),
            "unique_scenarios": len(condition_rows),
            "planned_workflows": (0 if manifest["preflight_only"] else
                                  sum(row["requested_runs"] for row in condition_rows)),
            "completed_workflows": condition_completed,
            "successful_workflows": sum(row["successful_runs"] for row in condition_rows),
            "failed_workflows": sum(row["failed_runs"] for row in condition_rows),
            "invalid_attempts": sum(row["invalid_attempts"] for row in condition_rows),
            "stopped_early": any(row["stopped_early"] for row in condition_rows),
            "scenarios_stopped_early": sum(row["stopped_early"] for row in condition_rows),
            "scenarios": condition_rows,
        }
        write_json(directory / "condition_summary.json", condition_summary)
        write_csv(directory / "condition_summary.csv", condition_rows)
    return aggregate


def unique_directory(parent: Path, name: str) -> Path:
    candidate = parent / name
    suffix = 1
    while candidate.exists():
        suffix += 1
        candidate = parent / f"{name}_attempt_{suffix:02d}"
    candidate.mkdir(parents=True)
    return candidate


def run_scenario(batch_directory: Path, manifest: dict, record: dict, scenario,
                 binaries: dict, link_format: dict, batch_logger: logging.Logger) -> None:
    directory = batch_directory / record["relative_directory"]
    directory.mkdir(parents=True, exist_ok=True)
    runs_directory = directory / "runs"
    runs_directory.mkdir(exist_ok=True)
    config_path = directory / "scenario.json"
    if config_path.exists():
        scenario_config = json.loads(config_path.read_text())
        network = scenario_config["network"]
        if network["link_format"]["mm_link_sha256"] != link_format["mm_link_sha256"]:
            raise RuntimeError(f"Mahimahi binary changed; cannot resume {record['name']}")
    else:
        network = prepare_network(
            scenario, directory, manifest["base_rtt_ms"],
            delivery_bytes=link_format["delivery_opportunity_bytes"],
        )
        network["name"] = record["name"]
        network["family"] = record["family"]
        network["link_format"] = link_format
        write_json(config_path, {
            "batch_id": manifest["batch_id"], "scenario": record["name"],
            "condition": record["condition"], "family": record["family"],
            "aliases": record["aliases"], "requested_runs": manifest["runs"],
            "network": network,
        })

    measurements_path = directory / "measurements.json"
    if measurements_path.exists():
        saved = json.loads(measurements_path.read_text())
        experiment, runs = saved["experiment"], saved["runs"]
        invalid_attempts = saved.get("invalid_attempts", [])
    else:
        experiment = {
            "batch_id": manifest["batch_id"], "experiment_id": record["name"],
            "portal": manifest["portal"], "portal_url": PORTALS[manifest["portal"]].url,
            "experiment_type": "controlled", "condition": record["condition"],
            "family": record["family"], "aliases": record["aliases"],
            "started_at": now(), "ended_at": None, "requested_runs": manifest["runs"],
            "browser": manifest.get("browser", {}).get(
                "name", PORTALS[manifest["portal"]].engine
            ),
            "headless": manifest.get("browser", {}).get(
                "headless", PORTALS[manifest["portal"]].headless
            ),
            "status": "starting",
            "workflow_timeout_seconds": WORKFLOW_LIMIT_SECONDS, "network": network,
            "timing_policy": "existing_IIT_actions_plus_controlled_cap",
            "inter_run_delay_seconds": [2, 10],
            "early_stopping": {
                "enabled": (
                    manifest["runs"] > ZERO_SUCCESS_STOP_AFTER
                    or manifest.get("stop_after_consecutive") is not None
                ),
                "zero_success_threshold_valid_runs": ZERO_SUCCESS_STOP_AFTER,
                "consecutive_outcome_threshold": manifest.get("stop_after_consecutive"),
                "consecutive_outcome": None,
                "stopped_early": False,
                "stopping_reason": None,
                "approximate_95pct_upper_success_rate": None,
            },
        }
        runs, invalid_attempts = [], []

    early_stopping = experiment.setdefault("early_stopping", {
        "enabled": (
            manifest["runs"] > ZERO_SUCCESS_STOP_AFTER
            or manifest.get("stop_after_consecutive") is not None
        ),
        "zero_success_threshold_valid_runs": ZERO_SUCCESS_STOP_AFTER,
        "consecutive_outcome_threshold": manifest.get("stop_after_consecutive"),
        "consecutive_outcome": None,
        "stopped_early": False,
        "stopping_reason": None,
        "approximate_95pct_upper_success_rate": None,
    })

    logger = configure_logger(f"controlled.{manifest['batch_id']}.{record['name']}",
                              directory / "experiment.log", console=True,
                              portal=manifest["portal"])
    context_path = directory / "network.json"
    context = json.loads(context_path.read_text()) if context_path.exists() else {
        "batch_id": manifest["batch_id"], "portal": manifest["portal"],
        "source": "configured_emulation_not_measured_link_quality", "network": network,
        "binaries": binaries, "preflight": None,
    }

    def save() -> dict:
        write_json(measurements_path, {"experiment": experiment, "runs": runs,
                                      "invalid_attempts": invalid_attempts})
        summary = create_summary(
            record["name"], runs,
            portal_name=manifest["portal"],
            portal_url=PORTALS[manifest["portal"]].url,
            experiment_type="controlled",
            requested_runs=manifest["runs"],
        )
        summary.update(condition=record["condition"],
                       family=record["family"], aliases=record["aliases"], network=network,
                       status=experiment["status"], invalid_attempts=len(invalid_attempts),
                       early_stopping=dict(early_stopping))
        summary["failures"]["workflow_timeouts"] = sum(
            run.get("termination_reason") == "WorkflowTimeout" for run in runs)
        write_json(directory / "summary.json", summary)
        write_json(context_path, context)
        return summary

    def launch(run_number: int, probe: bool = False):
        run_id = "preflight" if probe else f"run_{run_number:03d}"
        run_directory = unique_directory(runs_directory, run_id)
        checkpoint = run_directory / "checkpoint.json"
        job = run_directory / "job.json"
        write_json(job, {
            "portal": manifest["portal"], "profile": str(batch_directory / "inputs/profile.yaml"),
            "headless": manifest.get("browser", {}).get(
                "headless", PORTALS[manifest["portal"]].headless
            ),
            "run_id": run_id, "run_number": run_number, "num_runs": manifest["runs"],
            "checkpoint": str(checkpoint), "host_namespace": os.readlink("/proc/self/ns/net"),
            "probe": probe,
            "homepage_timeout_seconds": manifest.get("homepage_timeout_seconds"),
        })
        child = [sys.executable, "-m", "scripts.controlled_worker", str(job)]
        argv = command(network, binaries, child, run_directory / "link")
        write_json(run_directory / "command.json", {"argv": argv})
        if not probe:
            logger.info(
                "[Run %s/%s] Worker started | log=%s",
                run_number, manifest["runs"],
                (run_directory / "process.log").relative_to(directory),
            )

        reported_active = None
        reported_steps = 0

        def report_progress(current):
            nonlocal reported_active, reported_steps
            if probe:
                return
            payload = current.get("payload") or {}
            steps = payload.get("steps") or []
            while reported_steps < len(steps):
                step = steps[reported_steps]
                symbol = "SUCCESS" if step.get("success") else "FAILED"
                logger.info(
                    "[Run %s/%s] %s Step %02s %-28s | %.2f s",
                    run_number, manifest["runs"], symbol, step.get("step_id", "?"),
                    step.get("step_name", "unknown"),
                    float(step.get("duration_ms") or 0) / 1000,
                )
                reported_steps += 1
            active = current.get("active_step")
            identity = (
                (active.get("step_id"), active.get("step_name")) if active else None
            )
            if identity is not None and identity != reported_active:
                logger.info(
                    "[Run %s/%s] START   Step %02s %s",
                    run_number, manifest["runs"], identity[0], identity[1],
                )
                reported_active = identity

        try:
            state, reason, code = supervise(argv, checkpoint, run_directory / "process.log",
                                            cwd=ROOT, env=child_environment(),
                                            progress=report_progress)
        except KeyboardInterrupt:
            state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
            reason, code = "Interrupted", 130
        return run_id, run_directory, state, reason, code

    logger.info("Scenario %s | condition=%s | family=%s | completed=%s/%s",
                record["name"], record["condition"], record["family"], len(runs), manifest["runs"])
    try:
        if not (context.get("preflight") or {}).get("passed"):
            _, run_directory, state, reason, code = launch(0, probe=True)
            context["preflight"] = {
                "passed": bool(state.get("probe_success")) and code == 0,
                "state": state, "termination_reason": reason, "exit_code": code,
                "directory": str(run_directory.relative_to(directory)),
            }
            save()
            if reason == "Interrupted":
                raise KeyboardInterrupt
            if not context["preflight"]["passed"]:
                raise RuntimeError(f"Mahimahi preflight failed for {record['name']}")
        if manifest["preflight_only"]:
            experiment["status"] = "preflight_passed"
            return

        experiment["status"] = "running"
        experiment.pop("error", None)
        save()
        early_outcome = (
            consecutive_outcome(runs, manifest.get("stop_after_consecutive"))
            if len(runs) < manifest["runs"] else None
        )
        if early_outcome:
            threshold = manifest["stop_after_consecutive"]
            early_stopping.update(
                stopped_early=True,
                consecutive_outcome=early_outcome,
                stopping_reason=f"{early_outcome}_after_{threshold}_consecutive",
            )
            logger.info(
                "Early stopping: %s after %s consecutive workflows",
                early_outcome.upper(), threshold,
            )
        for number in range(len(runs) + 1, manifest["runs"] + 1):
            if early_stopping["stopped_early"]:
                break
            if runs and runs[-1]["inter_run_delay_ms"] is None:
                delay = random.uniform(2, 10)
                logger.info("Waiting %.2f seconds before run %s", delay, number)
                started = time.perf_counter()
                time.sleep(delay)
                runs[-1]["inter_run_delay_ms"] = round((time.perf_counter() - started) * 1000, 2)
                save()
            logger.info("[Run %s/%s] Starting", number, manifest["runs"])
            run_id, run_directory, state, reason, code = launch(number)
            finished = state.get("workflow_finished_monotonic")
            infrastructure_error = (
                reason in {"StartupTimeout", "CleanupTimeout", "Interrupted"}
                or not state.get("workflow_started_monotonic")
                or (finished is None and reason != "WorkflowTimeout")
                or (finished is not None and code != 0)
                or (finished is not None and bool(state.get("active_step")))
            )
            if infrastructure_error:
                invalid_attempts.append({
                    "run_id": run_id, "recorded_at": now(),
                    "reason": reason or "WorkerError", "worker_exit_code": code,
                    "directory": str(run_directory.relative_to(directory)),
                    "active_step": state.get("active_step"),
                })
                experiment["status"] = "aborted"
                save()
                if reason == "Interrupted":
                    raise KeyboardInterrupt
                raise RuntimeError(f"Infrastructure attempt invalid for {record['name']}; batch stopped")

            payload = (failed_payload(state, run_id, "WorkflowTimeout: exceeded 600 seconds",
                                      WORKFLOW_LIMIT_SECONDS * 1000)
                       if reason == "WorkflowTimeout" else state["payload"])
            payload.update(
                network=network, termination_reason=reason, worker_exit_code=code,
                namespace=state.get("namespace"), browser_state=state.get("browser_state"),
                cleanup_completed=state.get("cleanup_completed", False),
                artifacts_directory=str(run_directory.relative_to(directory)),
            )
            workflow = payload["workflow_summary"]
            if "NS_ERROR_CONNECTION_REFUSED" in (workflow.get("error") or ""):
                reachable, probe_result = portal_reachable(manifest["portal_url"])
                logger.warning(
                    "[%s] Connection refused; unshaped portal reachability: %s (%s)",
                    run_id, "reachable" if reachable else "unavailable", probe_result,
                )
                if not reachable:
                    invalid_attempts.append({
                        "run_id": run_id,
                        "recorded_at": now(),
                        "reason": "UpstreamUnavailableAfterConnectionRefused",
                        "worker_exit_code": code,
                        "directory": str(run_directory.relative_to(directory)),
                        "portal_probe": probe_result,
                    })
                    experiment["status"] = "aborted"
                    save()
                    raise RuntimeError(
                        f"Unshaped portal path unavailable for {record['name']}; batch stopped"
                    )
            runs.append(payload)
            summary = workflow
            status = "SUCCESS" if summary["success"] else "FAILED"
            detail = "" if summary["success"] else f" | {concise_error(summary.get('error'))}"
            logger.info(
                "[Run %s/%s] %s | %.2f s | failure_step=%s%s | log=%s",
                number, manifest["runs"], status, summary["duration_ms"] / 1000,
                summary["failure_step"] or "-", detail,
                (run_directory / "process.log").relative_to(directory),
            )
            save()
            early_outcome = (
                consecutive_outcome(runs, manifest.get("stop_after_consecutive"))
                if len(runs) < manifest["runs"] else None
            )
            if early_outcome:
                threshold = manifest["stop_after_consecutive"]
                early_stopping.update(
                    stopped_early=True,
                    consecutive_outcome=early_outcome,
                    stopping_reason=f"{early_outcome}_after_{threshold}_consecutive",
                )
                logger.info(
                    "Early stopping: %s after %s consecutive workflows",
                    early_outcome.upper(), threshold,
                )
            elif should_stop_after_zero_successes(manifest["runs"], runs):
                early_stopping.update(
                    stopped_early=True,
                    stopping_reason=(
                        f"zero_successes_after_{ZERO_SUCCESS_STOP_AFTER}_valid_runs"
                    ),
                    approximate_95pct_upper_success_rate=round(
                        3 / ZERO_SUCCESS_STOP_AFTER, 4
                    ),
                )
                logger.info(
                    "Early stopping: 0/%s successful workflows; approximate 95%% upper "
                    "success-rate bound %.1f%%",
                    ZERO_SUCCESS_STOP_AFTER,
                    early_stopping["approximate_95pct_upper_success_rate"] * 100,
                )
                break
        experiment["status"] = "completed"
    except BaseException as exc:
        experiment.update(status="interrupted" if isinstance(exc, KeyboardInterrupt) else "aborted",
                          error=f"{type(exc).__name__}: {exc}")
        logger.exception("Scenario stopped")
        raise
    finally:
        experiment["ended_at"] = now()
        summary = save()
        logger.info("Scenario status: %s | completed runs: %s/%s | invalid attempts: %s",
                    experiment["status"], len(runs), manifest["runs"], len(invalid_attempts))
        if runs:
            # Keep the research table in the scenario log without flooding the
            # live terminal after every profile. Per-run details are already in
            # runs/run_NNN/process.log.
            summary_logger = configure_logger(
                f"controlled-summary.{manifest['batch_id']}.{record['name']}",
                directory / "experiment.log", console=False, portal=manifest["portal"],
            )
            log_final_summary(
                summary_logger, record["name"], summary, runs,
                ["measurements.json", "summary.json", "network.json", "experiment.log"],
            )
            close_logger(summary_logger)
        close_logger(logger)
    batch_logger.info(
        "Scenario %s complete: %s/%s runs%s", record["name"], len(runs), manifest["runs"],
        " (early stop)" if early_stopping["stopped_early"] else "",
    )


def selected_scenarios(args, all_scenarios):
    if args.all:
        return order_scenarios_for_execution(all_scenarios)
    if args.family:
        requested = set(args.family)
        available = {
            alias.split("-", 1)[1]
            for scenario in all_scenarios
            for alias in scenario.aliases
        }
        unknown = requested - available
        if unknown:
            raise ValueError(f"Unknown families: {sorted(unknown)}; use --list")
        return order_scenarios_for_execution([
            scenario for scenario in all_scenarios
            if any(alias.split("-", 1)[1] in requested for alias in scenario.aliases)
        ])
    requested = set(args.scenario or [])
    unknown = requested - {alias for scenario in all_scenarios for alias in scenario.aliases}
    if unknown:
        raise ValueError(f"Unknown scenarios: {sorted(unknown)}; use --list")
    return order_scenarios_for_execution([
        scenario for scenario in all_scenarios
        if requested.intersection(scenario.aliases)
    ])


def new_batch(args, scenarios, binaries, link_format) -> tuple[Path, dict]:
    portal = PORTALS[args.portal]
    profile = (args.profile or ROOT / portal.profile).resolve()
    load_profile(str(profile))
    if args.study_design == "kmeans":
        scope = "kmeans-profiles"
    elif args.study_design == "threshold":
        scope = "throughput-thresholds"
    elif args.all:
        scope = "all-conditions"
    elif args.family:
        scope = "families-" + "-".join(slug(family) for family in args.family)
    else:
        scope = (slug(args.scenario[0]) if len(args.scenario) == 1
                 else f"selected-{len(scenarios)}-scenarios")
    batch_id = f"{args.portal}__{scope}__n{args.runs:03d}__{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"
    directory = (args.results_dir / args.portal / "controlled" / batch_id).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    inputs = directory / "inputs"
    inputs.mkdir()
    for source, name in ((args.conditions, "network_conditions.csv"),
                         (args.families, "network_scenarios.csv"), (profile, "profile.yaml")):
        shutil.copyfile(source, inputs / name)
    condition_order = []
    records = []
    for scenario in scenarios:
        if scenario.condition not in condition_order:
            condition_order.append(scenario.condition)
        requested_aliases = (
            scenario.aliases if args.all else
            [alias for alias in scenario.aliases
             if (args.family and alias.split("-", 1)[1] in args.family)
             or (args.scenario and alias in args.scenario)]
        )
        name, family = selected_identity(scenario, requested_aliases)
        relative = scenario_directory(
            scenario, condition_order.index(scenario.condition) + 1,
            family=family, requested_aliases=requested_aliases,
        )
        records.append({
            "name": name, "condition": scenario.condition, "family": family,
            "aliases": scenario.aliases,
            "requested_aliases": requested_aliases,
            "requested_runs": args.runs, "relative_directory": str(relative),
            "network": {"download_mbps": scenario.download_mbps,
                        "upload_mbps": scenario.upload_mbps, "rtt_ms": scenario.rtt_ms,
                        "download_loss_pct": scenario.download_loss_pct},
        })
    manifest = {
        "batch_id": batch_id, "portal": args.portal, "portal_url": portal.url,
        "study_design": args.study_design,
        "started_at": now(), "ended_at": None, "updated_at": now(), "status": "created",
        "runs": args.runs, "preflight_only": args.preflight, "base_rtt_ms": args.base_rtt_ms,
        "stop_after_consecutive": args.stop_after_consecutive,
        "homepage_timeout_seconds": args.homepage_timeout_seconds,
        "unique_scenarios": len(records),
        "planned_workflows": 0 if args.preflight else len(records) * args.runs,
        "inputs": {"conditions": "inputs/network_conditions.csv",
                   "families": "inputs/network_scenarios.csv", "profile": "inputs/profile.yaml"},
        "browser": {
            "name": portal.engine,
            "headless": False if args.headed else portal.headless,
        },
        "binaries": binaries, "link_format": link_format,
        "source_fingerprint": source_fingerprint(),
        "execution_condition_order": condition_order,
        "scenarios": records,
    }
    write_json(directory / "batch_manifest.json", manifest)
    return directory, manifest


def resume_batch(path: Path, current_link_format: dict):
    directory = path.resolve()
    manifest = json.loads((directory / "batch_manifest.json").read_text())
    if manifest["link_format"]["mm_link_sha256"] != current_link_format["mm_link_sha256"]:
        raise RuntimeError("Installed mm-link changed since this batch started")
    manifest.setdefault("resume_source_fingerprints", []).append(source_fingerprint())
    manifest.pop("error", None)
    return directory, manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", choices=PORTALS, default="myscheme")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--conditions", type=Path, default=ROOT / "config/network_conditions.csv")
    parser.add_argument("--families", type=Path, default=ROOT / "config/network_scenarios.csv")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--study-design", choices=("percentile", "kmeans", "threshold"),
                        default="percentile", help=argparse.SUPPRESS)
    parser.add_argument("--runs", type=int, default=NUM_RUNS,
                        help=("Maximum valid workflows per scenario; when N > 30, zero "
                              "successes after 30 triggers early stopping (NUM_RUNS or 10)"))
    parser.add_argument(
        "--stop-after-consecutive", type=int,
        help="Stop after this many consecutive successful or failed workflows",
    )
    parser.add_argument("--base-rtt-ms", type=float,
                        help="Measured unshaped RTT reference; omitted means added RTT")
    parser.add_argument(
        "--homepage-timeout-seconds", type=float,
        help="Optional controlled-run homepage navigation limit; saved in the batch manifest",
    )
    parser.add_argument(
        "--headed", action="store_true",
        help="Show the browser for this new batch; the portal default remains unchanged",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--scenario", action="append", help="Scenario or alias from --list; repeatable")
    selection.add_argument("--family", action="append", help="Family from --list; repeatable")
    selection.add_argument("--all", action="store_true", help="Run every unique configuration")
    selection.add_argument("--resume", type=Path, help="Continue an incomplete batch directory")
    parser.add_argument("--list", action="store_true", help="List configurations without running Mahimahi")
    parser.add_argument("--preflight", action="store_true", help="Check namespaces only; no portal requests")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be positive")
    if args.stop_after_consecutive is not None and (
        args.stop_after_consecutive < 2 or args.stop_after_consecutive >= args.runs
    ):
        parser.error("--stop-after-consecutive must be at least 2 and less than --runs")
    if args.resume and args.headed:
        parser.error("--resume uses the browser mode saved in the batch manifest")
    if args.base_rtt_ms is not None and (not math.isfinite(args.base_rtt_ms) or args.base_rtt_ms < 0):
        parser.error("--base-rtt-ms must be finite and nonnegative")
    if args.homepage_timeout_seconds is not None and (
        not math.isfinite(args.homepage_timeout_seconds)
        or args.homepage_timeout_seconds <= 0
    ):
        parser.error("--homepage-timeout-seconds must be finite and positive")
    all_scenarios = load_scenarios(args.conditions, args.families)
    if args.list:
        print("Scenario                       Down Mbps  Up Mbps   RTT ms  Down loss %   Aliases")
        for item in order_scenarios_for_execution(all_scenarios):
            print(f"{item.name:30} {item.download_mbps:9.2f} {item.upload_mbps:8.2f} "
                  f"{item.rtt_ms:8.1f} {item.download_loss_pct:12.1f}   {', '.join(item.aliases[1:])}")
        print(f"{len(all_scenarios)} unique static configurations")
        return
    if not (args.all or args.scenario or args.family or args.resume):
        parser.error("Choose --scenario NAME, --family NAME, --all, --resume DIRECTORY, or --list")

    binaries = check_installation()
    link_format = detect_link_format(binaries)
    if args.resume:
        batch_directory, manifest = resume_batch(args.resume, link_format)
        all_scenarios = load_scenarios(batch_directory / manifest["inputs"]["conditions"],
                                       batch_directory / manifest["inputs"]["families"])
        wanted = {record["name"] for record in manifest["scenarios"]}
        scenarios = [scenario for scenario in all_scenarios if wanted.intersection(scenario.aliases)]
    else:
        try:
            scenarios = selected_scenarios(args, all_scenarios)
        except ValueError as exc:
            parser.error(str(exc))
        if args.study_design == "threshold":
            scenarios = order_threshold_scenarios(scenarios)
        batch_directory, manifest = new_batch(args, scenarios, binaries, link_format)

    scenario_map = {alias: scenario for scenario in scenarios for alias in scenario.aliases}
    batch_logger = configure_logger(f"batch.{manifest['batch_id']}",
                                    batch_directory / "experiment.log", console=True,
                                    portal=manifest["portal"])
    batch_logger.info("Batch %s | scenarios=%s | N=%s | workflows=%s",
                      manifest["batch_id"], len(manifest["scenarios"]), manifest["runs"],
                      manifest["planned_workflows"])
    batch_logger.info(
        "Execution order: %s",
        " -> ".join(dict.fromkeys(record["condition"] for record in manifest["scenarios"])),
    )
    try:
        manifest["status"] = "running"
        save_batch(batch_directory, manifest)
        for record in manifest["scenarios"]:
            row = scenario_row(record, batch_directory)
            desired_status = "preflight_passed" if manifest["preflight_only"] else "completed"
            if row["status"] == desired_status:
                batch_logger.info("Skipping completed scenario %s", record["name"])
                continue
            run_scenario(batch_directory, manifest, record, scenario_map[record["name"]],
                         binaries, link_format, batch_logger)
            save_batch(batch_directory, manifest)
        manifest["status"] = "preflight_passed" if manifest["preflight_only"] else "completed"
    except BaseException as exc:
        manifest.update(status="interrupted" if isinstance(exc, KeyboardInterrupt) else "aborted",
                        error=f"{type(exc).__name__}: {exc}")
        batch_logger.exception("Batch stopped")
        raise
    finally:
        manifest["ended_at"] = now()
        aggregate = save_batch(batch_directory, manifest)
        batch_logger.info("Batch status=%s | completed=%s/%s | success=%s | failed=%s | invalid=%s",
                          manifest["status"], aggregate["completed_workflows"],
                          aggregate["planned_workflows"], aggregate["successful_workflows"],
                          aggregate["failed_workflows"], aggregate["invalid_attempts"])
        batch_logger.info("Results: %s", batch_directory)
        close_logger(batch_logger)
    return batch_directory


if __name__ == "__main__":
    main()
