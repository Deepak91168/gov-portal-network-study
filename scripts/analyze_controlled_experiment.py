"""Audit a completed controlled experiment's aggregates, traces, and packet logs."""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

from framework.controlled import write_json


def link_evidence(path: Path) -> dict:
    first = last = None
    first_bytes = budget = departures = transmitted = queue_drops = 0
    sizes = set()
    with path.open() as source:
        for line in source:
            fields = line.split()
            if not fields or fields[0] == "#":
                continue
            timestamp, kind, amount = int(fields[0]), fields[1], int(fields[2])
            if kind == "#":
                sizes.add(amount)
                if first is None:
                    first = timestamp
                if timestamp == first:
                    first_bytes += amount
                last = timestamp
                budget += amount
            elif kind == "-":
                departures += 1
                transmitted += amount
            elif kind == "d":
                queue_drops += amount
    span = (last - first) if first is not None else 0
    return {
        "delivery_opportunity_bytes": sorted(sizes), "opportunity_span_ms": span,
        "observed_capacity_mbps": ((budget - first_bytes) * 8 / (span * 1000)) if span else None,
        "departed_packets": departures, "departed_bytes": transmitted, "queue_dropped_packets": queue_drops,
    }


def analyze(directory: Path) -> dict:
    measurements = json.loads((directory / "measurements.json").read_text())
    summary = json.loads((directory / "summary.json").read_text())
    quality = json.loads((directory / "network.json").read_text())
    experiment, runs = measurements["experiment"], measurements["runs"]
    network = experiment["network"]
    errors, warnings = [], []

    def check(condition, message):
        if not condition:
            errors.append(message)

    check(experiment["status"] == "completed", f"Experiment status is {experiment['status']}")
    early = summary.get("early_stopping", experiment.get("early_stopping", {}))
    stopped_early = bool(early.get("stopped_early"))
    if stopped_early:
        consecutive_threshold = early.get("consecutive_outcome_threshold")
        if consecutive_threshold is not None:
            valid_threshold = isinstance(consecutive_threshold, int) and consecutive_threshold >= 2
            check(valid_threshold, "Consecutive-outcome stopping threshold is invalid")
            if valid_threshold:
                check(len(runs) == consecutive_threshold,
                      "Early-stopped run count differs from its consecutive threshold")
                recent = runs[-consecutive_threshold:]
                outcomes = [run["workflow_summary"]["success"] for run in recent]
                decision = (
                    "pass" if all(outcomes) else
                    "fail" if not any(outcomes) else None
                )
                check(decision is not None,
                      "Early-stopped runs do not have a consecutive matching outcome")
                check(early.get("consecutive_outcome") == decision,
                      "Consecutive-outcome decision is inconsistent")
                check(early.get("stopping_reason") ==
                      f"{decision}_after_{consecutive_threshold}_consecutive",
                      "Consecutive-outcome stopping reason is inconsistent")
                check(experiment["requested_runs"] > consecutive_threshold,
                      "Consecutive-outcome stopping was enabled for a small run")
        else:
            threshold = early.get("zero_success_threshold_valid_runs")
            valid_threshold = isinstance(threshold, int) and threshold > 0
            check(valid_threshold, "Early-stopping threshold is invalid")
            if valid_threshold:
                check(experiment["requested_runs"] > threshold,
                      "Early stopping was enabled for a small run")
                check(len(runs) == threshold, "Early-stopped run count differs from its threshold")
                check(not any(r["workflow_summary"]["success"] for r in runs),
                      "Early-stopped scenario contains a successful workflow")
                check(early.get("stopping_reason") == f"zero_successes_after_{threshold}_valid_runs",
                      "Early-stopping reason is inconsistent")
                check(math.isclose(early.get("approximate_95pct_upper_success_rate", -1),
                                   round(3 / threshold, 4)),
                      "Early-stopping success-rate bound is inconsistent")
    else:
        check(len(runs) == experiment["requested_runs"], "Requested repetitions are incomplete")
    check(len({r["run_id"] for r in runs}) == len(runs), "Duplicate run IDs")
    check(quality.get("preflight", {}).get("passed"), "No successful namespace preflight")
    successful = [r for r in runs if r["workflow_summary"]["success"]]
    expected_counts = {"requested": experiment["requested_runs"], "completed": len(runs),
                       "successful": len(successful), "failed": len(runs) - len(successful),
                       "success_rate": len(successful) / len(runs) if runs else 0}
    check(summary["runs"] == expected_counts, "Summary run counts/success rate disagree with measurements")
    durations = [r["workflow_summary"]["duration_ms"] for r in successful]
    expected_stats = {}
    if durations:
        expected_stats = {"mean": statistics.mean(durations), "median": statistics.median(durations),
                          "stddev": statistics.stdev(durations) if len(durations) > 1 else 0,
                          "min": min(durations), "max": max(durations)}
        for key, value in expected_stats.items():
            check(math.isclose(summary["workflow"]["duration_ms"][key], round(value, 2), abs_tol=0.011),
                  f"Incorrect workflow {key}")
    else:
        check(summary["workflow"]["duration_ms"] == {}, "Timing statistics include failed workflows")

    traces = {}
    for direction in ("uplink", "downlink"):
        path = directory / "traces" / f"{direction}.trace"
        meta = network["traces"][direction]
        raw = path.read_bytes()
        stamps = [int(line) for line in raw.splitlines()]
        check(hashlib.sha256(raw).hexdigest() == meta["sha256"], f"{direction} trace hash mismatch")
        check(stamps == sorted(stamps) and stamps[0] > 0, f"{direction} trace is invalid")
        check(len(stamps) == meta["opportunities"] and stamps[-1] == meta["period_ms"],
              f"{direction} trace metadata mismatch")
        traces[direction] = {"entries": len(stamps), "period_ms": stamps[-1]}

    evidence = []
    for index, run in enumerate(runs):
        run_id, workflow = run["run_id"], run["workflow_summary"]
        check(workflow["steps_attempted"] == len(run["steps"]), f"{run_id}: incorrect attempted step count")
        check(workflow["steps_successful"] == sum(s["success"] for s in run["steps"]),
              f"{run_id}: incorrect successful step count")
        if workflow["success"]:
            check(all(s["success"] for s in run["steps"]), f"{run_id}: successful workflow contains failed steps")
        check(run["network"] == network, f"{run_id}: network configuration changed within batch")
        check(run.get("worker_exit_code") == 0 or run.get("termination_reason") == "WorkflowTimeout",
              f"{run_id}: abnormal worker exit")
        check(run.get("cleanup_completed") or run.get("termination_reason") == "WorkflowTimeout",
              f"{run_id}: missing cleanup confirmation")
        artifacts = directory / run["artifacts_directory"]
        job = json.loads((artifacts / "job.json").read_text())
        check(bool(run.get("namespace")) and run["namespace"] != job["host_namespace"],
              f"{run_id}: not in a separate network namespace")
        if index < len(runs) - 1:
            check(run["inter_run_delay_ms"] is not None and run["inter_run_delay_ms"] >= 2000,
                  f"{run_id}: inter-run wait missing/too short")
        else:
            check(run["inter_run_delay_ms"] is None, "Last run unexpectedly has a following wait")
        item = {"run_id": run_id, "success": workflow["success"], "duration_ms": workflow["duration_ms"],
                "failure_step": workflow["failure_step"], "error": workflow["error"], "links": {}}
        for direction in ("uplink", "downlink"):
            path = artifacts / f"link.{direction}.log"
            check(path.exists(), f"{run_id}: missing {direction} packet log")
            if not path.exists():
                continue
            link = link_evidence(path)
            item["links"][direction] = link
            meta = network["traces"][direction]
            delivery_bytes = meta.get("delivery_opportunity_bytes", 1500)
            expected = network["upload_mbps" if direction == "uplink" else "download_mbps"]
            check(link["delivery_opportunity_bytes"] == [delivery_bytes],
                  f"{run_id}: {direction} actual opportunity size differs from trace assumption ({delivery_bytes})")
            check(math.isclose(meta["opportunities"] * delivery_bytes * 8 / (meta["period_ms"] * 1000), expected),
                  f"{run_id}: {direction} trace capacity differs from configured throughput")
            observed = link["observed_capacity_mbps"]
            if observed is not None:
                # Integer-ms spacing and partial periods can contribute up to
                # two delivery opportunities at the observation boundaries.
                tolerance = 2 * delivery_bytes * 8 / (link["opportunity_span_ms"] * 1000)
                check(abs(observed - expected) <= tolerance + 1e-6,
                      f"{run_id}: {direction} observed capacity {observed:.6f} != {expected}")
            else:
                warnings.append(f"{run_id}: insufficient {direction} opportunities to measure capacity")
            if workflow["success"]:
                check(link["departed_packets"] > 0, f"{run_id}: no {direction} traffic recorded")
            check(link["queue_dropped_packets"] == 0, f"{run_id}: unconfigured {direction} queue drops")
        navigation = [s for s in run["steps"] if s.get("navigation")]
        fields = ("ttfb_ms", "dom_content_loaded_ms", "page_load_ms")
        first_navigation = navigation[0]["navigation"] if navigation else {}
        last_navigation = navigation[-1]["navigation"] if navigation else {}
        if (len(navigation) > 1
                and any(first_navigation.get(key) is not None for key in fields)
                and all(first_navigation.get(key) == last_navigation.get(key) for key in fields)):
            warnings.append(f"{run_id}: final step reuses the homepage navigation timing entry; "
                            "do not interpret it as an independent destination page-load measurement")
        evidence.append(item)

    # Step aggregates also include attempted steps in failed workflows, as IIT does.
    for name, step_summary in summary["steps"].items():
        steps = [s for r in runs for s in r["steps"] if s["step_name"] == name]
        good = [s for s in steps if s["success"]]
        check(step_summary["attempted_samples"] == len(steps) and
              step_summary["successful_samples"] == len(good) and
              step_summary["failed_samples"] == len(steps) - len(good), f"{name}: incorrect step aggregates")
        if good:
            check(math.isclose(step_summary["duration_ms"]["mean"],
                               round(statistics.mean(s["duration_ms"] for s in good), 2), abs_tol=0.011),
                  f"{name}: incorrect mean step duration")
    return {"experiment_id": experiment["experiment_id"], "checks_passed": not errors,
            "errors": errors, "warnings": warnings, "run_counts": expected_counts,
            "early_stopping": early,
            "successful_workflow_duration_ms": {k: round(v, 2) for k, v in expected_stats.items()},
            "traces": traces, "runs": evidence,
            "limits": "Packet logs verify link capacity and traffic, not mm-loss probability or end-to-end RTT. "
                      "Those require the separate local integration test."}


def analyze_batch(directory: Path) -> dict:
    manifest = json.loads((directory / "batch_manifest.json").read_text())
    reports = []
    errors = []
    expected_completed = 0
    for record in manifest["scenarios"]:
        scenario_directory = directory / record["relative_directory"]
        summary_path = scenario_directory / "summary.json"
        if not summary_path.exists():
            errors.append(f"Missing scenario output: {record['name']}")
            continue
        summary = json.loads(summary_path.read_text())
        if summary["status"] != "completed":
            errors.append(f"Incomplete scenario: {record['name']} ({summary['status']})")
            continue
        report = analyze(scenario_directory)
        write_json(scenario_directory / "verification_report.json", report)
        reports.append({"scenario": record["name"], "condition": record["condition"],
                        "checks_passed": report["checks_passed"],
                        "errors": report["errors"], "warnings": report["warnings"],
                        "early_stopping": report["early_stopping"]})
        expected_completed += report["run_counts"]["completed"]
        if not report["checks_passed"]:
            errors.append(f"Audit failed: {record['name']}")
    overall = json.loads((directory / "overall_summary.json").read_text())
    if overall["completed_workflows"] != expected_completed:
        errors.append("Overall completed workflow count differs from scenario outputs")
    early_count = sum(bool(report["early_stopping"].get("stopped_early")) for report in reports)
    if overall.get("scenarios_stopped_early", 0) != early_count:
        errors.append("Overall early-stopping count differs from scenario outputs")
    result = {"batch_id": manifest["batch_id"], "checks_passed": not errors,
              "errors": errors, "scenarios_checked": len(reports), "scenarios": reports}
    write_json(directory / "verification_report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = (analyze_batch(args.directory) if (args.directory / "batch_manifest.json").exists()
              else analyze(args.directory))
    write_json(args.directory / "verification_report.json", result)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["checks_passed"] else 1)


if __name__ == "__main__":
    main()
