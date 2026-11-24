"""Run a registered portal workflow on the active, unshaped network."""

import argparse
import json
import logging
import math
import os
import random
import statistics
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from playwright.sync_api import sync_playwright

from framework.browser import create_browser, create_persistent_context
from framework.metrics import WorkflowMeasurements
from framework.network_quality import measure_network_quality
from framework.portals import PORTALS


ROOT = Path(__file__).resolve().parents[1]
NUM_RUNS = int(os.getenv("NUM_RUNS", "10"))
DEFAULT_PORTAL_NAME = "myscheme"
EXPERIMENT_TYPE = "baseline"
RUN_NETWORK_QUALITY_TESTS = False #TODO: Needs a fix - Currently disabled due to issues with the network quality tests in some environments.


def load_profile(path: str) -> dict:
    with open(path, "r") as file:
        return yaml.safe_load(file)


def configure_logging(log_path: Path, portal: str = DEFAULT_PORTAL_NAME) -> logging.Logger:
    logger = logging.getLogger("baseline_experiment")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    tag = f"{portal.upper():<20} | " if portal else ""
    formatter = logging.Formatter(
        f"%(asctime)s | %(levelname)-5s | {tag}%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    file_handler = logging.FileHandler(log_path)
    file_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger


def new_experiment(
    portal_name: str = DEFAULT_PORTAL_NAME,
    experiment_type: str = EXPERIMENT_TYPE,
    results_directory: Path = Path("results"),
) -> tuple[str, str, Path]:
    started_at = datetime.now().astimezone()
    timestamp = started_at.strftime("%Y-%m-%d_%H-%M-%S")
    experiment_id = f"{portal_name}_{experiment_type}_{timestamp}"
    directory = (
        results_directory / portal_name / experiment_type / experiment_id
    )
    directory.mkdir(parents=True, exist_ok=False)
    return experiment_id, started_at.isoformat(timespec="seconds"), directory


def workflow_row(
    run_id: str,
    duration_ms: float,
    success: bool,
    error: Optional[str],
    measurements: WorkflowMeasurements,
) -> Dict[str, Any]:
    return {
        "record_type": "workflow",
        "run_id": run_id,
        "step_id": "",
        "step_name": "",
        "duration_ms": round_ms(duration_ms),
        "success": success,
        "error": error or "",
        "ttfb_ms": "",
        "dom_content_loaded_ms": "",
        "page_load_ms": "",
        "lcp_ms": "",
        **measurements.workflow_network_totals(),
    }


def round_ms(value: Any) -> Optional[float]:
    if value is None:
        return None
    numeric_value = float(value)
    return round(numeric_value, 2) if math.isfinite(numeric_value) else None


def run_payload(
    run_id: str,
    workflow_duration_ms: float,
    success: bool,
    error: Optional[str],
    measurements: Optional[WorkflowMeasurements],
    inter_run_delay_ms: Optional[float],
) -> Dict[str, Any]:
    steps = measurements.steps if measurements else []
    failure_step = next(
        (step["step_name"] for step in steps if not step["success"]),
        None,
    )
    network_totals = (
        measurements.workflow_network_totals() if measurements else {}
    )
    successful_steps = sum(1 for step in steps if step["success"])
    request_durations = network_totals.get("request_durations_ms", [])
    mean_request_duration = (
        sum(request_durations) / len(request_durations)
        if request_durations
        else None
    )
    return {
        "run_id": run_id,
        "inter_run_delay_ms": round_ms(inter_run_delay_ms),
        "workflow_summary": {
            "duration_ms": round_ms(workflow_duration_ms),
            "success": success,
            "failure_step": failure_step,
            "error": error,
            "steps_attempted": len(steps),
            "steps_successful": successful_steps,
            "total_requests": network_totals.get("request_count", 0),
            "failed_requests": network_totals.get("failed_requests", 0),
            "http_error_responses": network_totals.get(
                "http_error_responses", 0
            ),
            "total_downlink_bytes": network_totals.get("downlink_bytes"),
            "total_uplink_bytes": network_totals.get("uplink_bytes"),
            "mean_request_duration_ms": round_ms(mean_request_duration),
        },
        "steps": [
            {
                "step_id": step["step_id"],
                "step_name": step["step_name"],
                "duration_ms": round_ms(step["duration_ms"]),
                "success": step["success"],
                "error": step["error"],
                "action_metadata": step.get("action_metadata", {}),
                "page_errors": step.get("page_errors", []),
                "measurement_warnings": step.get("measurement_warnings", []),
                "navigation": (
                    {
                        "ttfb_ms": round_ms(step["ttfb_ms"]),
                        "dom_content_loaded_ms": round_ms(
                            step["dom_content_loaded_ms"]
                        ),
                        "page_load_ms": round_ms(step["page_load_ms"]),
                        "lcp_ms": round_ms(step["lcp_ms"]),
                    }
                    if step["navigation"]
                    else None
                ),
                "network": {
                    "request_count": step["request_count"],
                    "failed_requests": step["failed_requests"],
                    "http_error_responses": step["http_error_responses"],
                    "downlink_bytes": step["downlink_bytes"],
                    "uplink_bytes": step["uplink_bytes"],
                },
            }
            for step in steps
        ],
    }


def numeric_stats(values: List[float]) -> Dict[str, float]:
    if len(values) == 1:
        stddev = 0.0
    else:
        stddev = statistics.stdev(values)
    return {
        "mean": round_ms(statistics.mean(values)),
        "median": round_ms(statistics.median(values)),
        "stddev": round_ms(stddev),
        "min": round_ms(min(values)),
        "max": round_ms(max(values)),
    }


def create_summary(
    experiment_id: str,
    runs: List[Dict[str, Any]],
    *,
    portal_name: str = DEFAULT_PORTAL_NAME,
    portal_url: Optional[str] = None,
    experiment_type: str = EXPERIMENT_TYPE,
    requested_runs: int = NUM_RUNS,
) -> Dict[str, Any]:
    portal_url = portal_url or PORTALS[portal_name].url
    workflow_summaries = [run["workflow_summary"] for run in runs]
    successful_workflows = [
        summary for summary in workflow_summaries if summary["success"]
    ]
    failed_workflows = [
        summary for summary in workflow_summaries if not summary["success"]
    ]
    successful_steps: Dict[str, List[float]] = {}
    step_records: Dict[str, List[Dict[str, Any]]] = {}
    for run in runs:
        for step in run["steps"]:
            step_records.setdefault(step["step_name"], []).append(step)
            if step["success"]:
                successful_steps.setdefault(step["step_name"], []).append(
                    float(step["duration_ms"])
                )

    def valid_mean(values: List[Any]) -> Optional[float]:
        valid = [float(value) for value in values if value is not None]
        return round_ms(statistics.mean(valid)) if valid else None

    def concise_error(error: Optional[str]) -> str:
        if not error:
            return "No error recorded"
        first_line = error.splitlines()[0].strip()
        if ": " in first_line:
            first_line = first_line.split(": ", 1)[1]
        return first_line[:240]

    failed_by_step: List[Dict[str, Any]] = []
    for step_name, records in step_records.items():
        failures = [step for step in records if not step["success"]]
        if not failures:
            continue
        reasons = Counter(concise_error(step.get("error")) for step in failures)
        failed_by_step.append(
            {
                "step_name": step_name,
                "attempted": len(records),
                "failed": len(failures),
                "failure_rate": round_ms(len(failures) / len(records)),
                "reasons": [
                    {
                        "error_type": (
                            next(
                                (
                                    (step.get("error") or "Error").split(":", 1)[0]
                                    for step in failures
                                    if concise_error(step.get("error")) == message
                                ),
                                "Error",
                            )
                        ),
                        "message": message,
                        "count": count,
                    }
                    for message, count in reasons.most_common()
                ],
            }
        )
    failed_by_step.sort(key=lambda item: item["failed"], reverse=True)

    total_steps_attempted = sum(
        summary["steps_attempted"] for summary in workflow_summaries
    )
    total_steps_successful = sum(
        summary["steps_successful"] for summary in workflow_summaries
    )
    total_requests = sum(summary["total_requests"] for summary in workflow_summaries)
    total_failed_requests = sum(
        summary["failed_requests"] for summary in workflow_summaries
    )
    total_http_errors = sum(
        summary["http_error_responses"] for summary in workflow_summaries
    )
    downlink_values = [
        summary["total_downlink_bytes"]
        for summary in workflow_summaries
        if summary["total_downlink_bytes"] is not None
    ]
    uplink_values = [
        summary["total_uplink_bytes"]
        for summary in workflow_summaries
        if summary["total_uplink_bytes"] is not None
    ]

    summary: Dict[str, Any] = {
        "experiment_id": experiment_id,
        "portal": portal_name,
        "portal_url": portal_url,
        "experiment_type": experiment_type,
        "runs": {
            "requested": requested_runs,
            "completed": len(runs),
            "successful": len(successful_workflows),
            "failed": len(runs) - len(successful_workflows),
            "success_rate": (
                len(successful_workflows) / len(runs)
                if runs
                else 0.0
            ),
        },
        "workflow": {
            "duration_ms": numeric_stats(
                [
                    float(summary["duration_ms"])
                    for summary in successful_workflows
                ]
            )
            if successful_workflows
            else {},
            # Failed elapsed time is diagnostic censoring information, not a
            # workflow-completion duration.  Keep it separate so downstream
            # summaries cannot accidentally mix the two populations.
            "failed_elapsed_ms": numeric_stats(
                [float(summary["duration_ms"]) for summary in failed_workflows]
            )
            if failed_workflows
            else {},
            "steps_attempted": (
                numeric_stats(
                    [
                        float(summary["steps_attempted"])
                        for summary in workflow_summaries
                    ]
                )
                if workflow_summaries
                else {}
            ),
            "steps_successful": (
                numeric_stats(
                    [
                        float(summary["steps_successful"])
                        for summary in workflow_summaries
                    ]
                )
                if workflow_summaries
                else {}
            ),
            "requests": {
                key: round_ms(statistics.mean(values))
                if values
                else None
                for key, values in {
                    "mean_total_requests": [
                        summary["total_requests"]
                        for summary in workflow_summaries
                    ],
                    "mean_failed_requests": [
                        summary["failed_requests"]
                        for summary in workflow_summaries
                    ],
                    "mean_http_error_responses": [
                        summary["http_error_responses"]
                        for summary in workflow_summaries
                    ],
                    "mean_request_duration_ms": [
                        summary["mean_request_duration_ms"]
                        for summary in workflow_summaries
                        if summary["mean_request_duration_ms"] is not None
                    ],
                }.items()
            },
            "activity": {
                "steps": {
                    "total_attempted": total_steps_attempted,
                    "total_successful": total_steps_successful,
                    "total_failed": total_steps_attempted - total_steps_successful,
                },
                "requests": {
                    "total": total_requests,
                    "failed": total_failed_requests,
                    "http_error_responses": total_http_errors,
                    "mean_per_run": valid_mean(
                        [summary["total_requests"] for summary in workflow_summaries]
                    ),
                    "mean_failed_per_run": valid_mean(
                        [summary["failed_requests"] for summary in workflow_summaries]
                    ),
                    "mean_http_errors_per_run": valid_mean(
                        [
                            summary["http_error_responses"]
                            for summary in workflow_summaries
                        ]
                    ),
                    "mean_request_duration_ms": valid_mean(
                        [
                            summary["mean_request_duration_ms"]
                            for summary in workflow_summaries
                        ]
                    ),
                },
                "transfer": {
                    "total_downlink_bytes": (
                        sum(downlink_values) if downlink_values else None
                    ),
                    "total_uplink_bytes": sum(uplink_values) if uplink_values else None,
                    "mean_downlink_bytes_per_run": valid_mean(downlink_values),
                    "mean_uplink_bytes_per_run": valid_mean(uplink_values),
                },
            },
        },
        "failures": {
            "workflow_failed_runs": sum(
                not summary["success"] for summary in workflow_summaries
            ),
            "workflow_failure_rate": round_ms(
                sum(not summary["success"] for summary in workflow_summaries)
                / len(workflow_summaries)
            )
            if workflow_summaries
            else 0.0,
            "by_step": failed_by_step,
        },
        "steps": {},
    }
    for step_name, records in step_records.items():
        navigation_records = [
            step["navigation"] for step in records if step["navigation"] is not None
        ]
        navigation = None
        if navigation_records:
            navigation = {
                "samples": len(navigation_records),
                "mean_ttfb_ms": valid_mean(
                    [record["ttfb_ms"] for record in navigation_records]
                ),
                "mean_dom_content_loaded_ms": valid_mean(
                    [record["dom_content_loaded_ms"] for record in navigation_records]
                ),
                "mean_page_load_ms": valid_mean(
                    [record["page_load_ms"] for record in navigation_records]
                ),
                "mean_lcp_ms": valid_mean(
                    [record["lcp_ms"] for record in navigation_records]
                ),
            }
        summary["steps"][step_name] = {
            "attempted_samples": len(records),
            "successful_samples": len(successful_steps.get(step_name, [])),
            "failed_samples": sum(not step["success"] for step in records),
            "duration_ms": (
                numeric_stats(successful_steps[step_name])
                if successful_steps.get(step_name)
                else {}
            ),
            "network": {
                "mean_requests": valid_mean(
                    [step["network"]["request_count"] for step in records]
                ),
                "mean_failed_requests": valid_mean(
                    [step["network"]["failed_requests"] for step in records]
                ),
                "mean_http_error_responses": valid_mean(
                    [step["network"]["http_error_responses"] for step in records]
                ),
                "mean_downlink_bytes": valid_mean(
                    [step["network"]["downlink_bytes"] for step in records]
                ),
                "mean_uplink_bytes": valid_mean(
                    [step["network"]["uplink_bytes"] for step in records]
                ),
            },
            "navigation": navigation,
        }
    return summary


def write_measurements(
    path: Path,
    experiment_id: str,
    started_at: str,
    ended_at: Optional[str],
    runs: List[Dict[str, Any]],
    *,
    portal_name: str = DEFAULT_PORTAL_NAME,
    experiment_type: str = EXPERIMENT_TYPE,
    requested_runs: int = NUM_RUNS,
    headless: bool = True,
    browser: str = "firefox",
) -> None:
    path.write_text(
        json.dumps(
            {
                "experiment": {
                    "experiment_id": experiment_id,
                    "portal": portal_name,
                    "experiment_type": experiment_type,
                    "started_at": started_at,
                    "ended_at": ended_at,
                    "requested_runs": requested_runs,
                    "browser": browser,
                    "headless": headless,
                },
                "runs": runs,
            },
            indent=2,
        )
        + "\n"
    )


def log_final_summary(
    logger: logging.Logger,
    experiment_id: str,
    summary: Dict[str, Any],
    runs: List[Dict[str, Any]],
    artifact_names: Optional[List[str]] = None,
) -> None:
    def seconds(value: Optional[float]) -> str:
        return "-" if value is None else f"{float(value) / 1000:.2f} s"

    def number(value: Optional[float], decimals: int = 2) -> str:
        return "-" if value is None else f"{float(value):,.{decimals}f}"

    def percentage(value: Optional[float], decimals: int = 2) -> str:
        return "-" if value is None else f"{float(value):,.{decimals}f}%"

    def bytes_text(value: Optional[float]) -> str:
        if value is None:
            return "-"
        amount = float(value)
        for unit in ("B", "KB", "MB", "GB"):
            if amount < 1024 or unit == "GB":
                return f"{amount:.2f} {unit}"
            amount /= 1024
        return "-"

    def mean(values: List[float]) -> Optional[float]:
        return statistics.mean(values) if values else None

    def stats(values: List[float]) -> Dict[str, Optional[float]]:
        if not values:
            return {key: None for key in ("mean", "median", "stddev", "min", "max")}
        return {
            "mean": statistics.mean(values),
            "median": statistics.median(values),
            "stddev": statistics.stdev(values) if len(values) > 1 else 0.0,
            "min": min(values),
            "max": max(values),
        }

    def cell(value: Any, width: int, align: str = "<") -> str:
        text = str(value)
        if len(text) > width:
            text = text[: max(0, width - 1)] + "~"
        return f"{text:{align}{width}}"

    step_records: Dict[str, List[Dict[str, Any]]] = {}
    for run in runs:
        for step in run["steps"]:
            step_records.setdefault(step["step_name"], []).append(step)

    workflow_stats = stats(
        [float(run["workflow_summary"]["duration_ms"])
         for run in runs if run["workflow_summary"]["success"]]
    )
    run_summaries = [run["workflow_summary"] for run in runs]
    requested = summary["runs"]["requested"]
    completed = summary["runs"]["completed"]
    successful_count = summary["runs"]["successful"]
    failed_count = summary["runs"]["failed"]
    lines = [
        "╭" + "─" * 78 + "╮",
        f"│ {summary['experiment_type'].upper()} · {summary['portal']:<65}│",
        f"│ ✓ Runs {completed}/{requested}   Success "
        f"{successful_count / completed * 100 if completed else 0:.0f}%   "
        f"Mean {seconds(workflow_stats['mean'])}   "
        f"Median {seconds(workflow_stats['median'])}   "
        f"Std {seconds(workflow_stats['stddev'])} │",
        f"│ {summary['portal_url']:<76} │",
        "╰" + "─" * 78 + "╯",
        "",
        "PER-STEP PERFORMANCE",
    ]

    step_columns = [
        ("Step", 24, "<"),
        ("Attempts", 8, ">"),
        ("OK", 6, ">"),
        ("Fail", 6, ">"),
        ("OK %", 7, ">"),
        ("Fail %", 7, ">"),
        ("Mean", 8, ">"),
        ("Median", 8, ">"),
        ("Stddev", 8, ">"),
        ("Req", 7, ">"),
        ("Req OK %", 9, ">"),
        ("Req Fail %", 10, ">"),
        ("Downlink", 12, ">"),
        ("Uplink", 12, ">"),
    ]

    def table_border(left: str, middle: str, right: str) -> str:
        return left + middle.join(
            "─" * (width + 2) for _, width, _ in step_columns
        ) + right

    def table_row(values: List[Any]) -> str:
        return "│" + "│".join(
            f" {cell(value, width, align)} "
            for value, (_, width, align) in zip(values, step_columns)
        ) + "│"

    lines.extend([
        table_border("┌", "┬", "┐"),
        table_row([name for name, _, _ in step_columns]),
        table_border("├", "┼", "┤"),
    ])
    for step_name, records in step_records.items():
        successful = [r for r in records if r["success"]]
        failed = len(records) - len(successful)
        duration = stats([float(r["duration_ms"]) for r in successful])
        requests = mean([r["network"]["request_count"] for r in records])
        total_requests = sum(r["network"]["request_count"] for r in records)
        total_failed_requests = sum(
            r["network"]["failed_requests"] for r in records
        )
        request_success_rate = (
            (total_requests - total_failed_requests) / total_requests * 100
            if total_requests else None
        )
        request_failure_rate = (
            total_failed_requests / total_requests * 100
            if total_requests else None
        )
        downlink = mean(
            [r["network"]["downlink_bytes"] for r in records
             if r["network"]["downlink_bytes"] is not None]
        )
        uplink = mean(
            [r["network"]["uplink_bytes"] for r in records
             if r["network"]["uplink_bytes"] is not None]
        )
        lines.append(table_row([
            step_name,
            len(records),
            len(successful),
            failed,
            f"{len(successful) / len(records) * 100:.2f}%",
            f"{failed / len(records) * 100:.2f}%",
            seconds(duration["mean"]),
            seconds(duration["median"]),
            seconds(duration["stddev"]),
            number(requests, 1),
            percentage(request_success_rate),
            percentage(request_failure_rate),
            bytes_text(downlink),
            bytes_text(uplink),
        ]))
    lines.append(table_border("└", "┴", "┘"))
    lines.extend([
        "",
        "NAVIGATION",
        "┌" + "─" * 26 + "┬" + "─" * 8 + "┬" + "─" * 8 +
        "┬" + "─" * 8 + "┬" + "─" * 8 + "┬" + "─" * 7 + "┐",
        f"│ {cell('Page', 24)} │ {cell('N', 6)} │ {cell('TTFB', 6)} │ "
        f"{cell('DCL', 6)} │ {cell('Load', 6)} │ {cell('LCP', 5)} │",
        "├" + "─" * 26 + "┼" + "─" * 8 + "┼" + "─" * 8 +
        "┼" + "─" * 8 + "┼" + "─" * 8 + "┼" + "─" * 7 + "┤",
    ])
    for step_name, records in step_records.items():
        navigation = [r["navigation"] for r in records if r["navigation"]]
        if not navigation:
            continue
        values = {
            key: [n[key] for n in navigation if n[key] is not None]
            for key in ("ttfb_ms", "dom_content_loaded_ms", "page_load_ms", "lcp_ms")
        }
        lines.append(
            f"│ {cell(step_name, 24)} │ {cell(len(navigation), 6, '>')} │"
            f" {cell(seconds(mean(values['ttfb_ms'])), 6, '>')} │"
            f" {cell(seconds(mean(values['dom_content_loaded_ms'])), 6, '>')} │"
            f" {cell(seconds(mean(values['page_load_ms'])), 6, '>')} │"
            f" {cell(seconds(mean(values['lcp_ms'])), 5, '>')} │"
        )
    lines.extend([
        "└" + "─" * 26 + "┴" + "─" * 8 + "┴" + "─" * 8 +
        "┴" + "─" * 8 + "┴" + "─" * 8 + "┴" + "─" * 7 + "┘",
        "",
        "EXPERIMENT SUMMARY",
        "┌" + "─" * 26 + "┬" + "─" * 26 + "┬" + "─" * 26 + "┐",
        f"│ {cell('Workflow', 24)} │ {cell('Requests', 24)} │ "
        f"{cell('Network / Transfer', 24)} │",
        "├" + "─" * 26 + "┼" + "─" * 26 + "┼" + "─" * 26 + "┤",
    ])
    total_attempted = sum(r["steps_attempted"] for r in run_summaries)
    total_successful = sum(r["steps_successful"] for r in run_summaries)
    totals = {
        key: sum(r[key] for r in run_summaries)
        for key in ("total_requests", "failed_requests", "http_error_responses")
    }
    def run_transfer_total(
        run: dict, direction: str, summary_total: int | None
    ) -> int | None:
        if summary_total is not None:
            return summary_total
        values = [
            step["network"][direction]
            for step in run["steps"]
            if step["network"][direction] is not None
        ]
        return sum(values) if values else None

    downlink_values = [
        value
        for run, workflow_summary in zip(runs, run_summaries)
        if (value := run_transfer_total(
            run, "downlink_bytes", workflow_summary["total_downlink_bytes"]
        )) is not None
    ]
    uplink_values = [
        value
        for run, workflow_summary in zip(runs, run_summaries)
        if (value := run_transfer_total(
            run, "uplink_bytes", workflow_summary["total_uplink_bytes"]
        )) is not None
    ]
    request_durations = [
        r["mean_request_duration_ms"]
        for r in run_summaries
        if r["mean_request_duration_ms"] is not None
    ]

    def summary_row(left: str, middle: str, right: str) -> str:
        return (
            f"│ {cell(left, 24)} │ {cell(middle, 24)} │ "
            f"{cell(right, 24)} │"
        )

    lines.extend([
        summary_row(
            f"Runs {completed}/{requested} ✓",
            f"Total {totals['total_requests']:,}",
            f"Downlink {bytes_text(sum(downlink_values) if downlink_values else None)}",
        ),
        summary_row(
            f"Steps {total_successful}/{total_attempted} ✓",
            f"Mean/run {totals['total_requests'] / completed:.2f}" if completed else "Mean/run -",
            f"Uplink {bytes_text(sum(uplink_values) if uplink_values else None)}",
        ),
        summary_row(
            f"Mean {seconds(workflow_stats['mean'])}",
            f"Mean time {seconds(mean(request_durations))}",
            f"Total {bytes_text((sum(downlink_values) if downlink_values else 0) + (sum(uplink_values) if uplink_values else 0))}",
        ),
        summary_row(
            f"Median {seconds(workflow_stats['median'])}",
            f"Failed {totals['failed_requests']}",
            f"Mean/run {bytes_text(((sum(downlink_values) if downlink_values else 0) + (sum(uplink_values) if uplink_values else 0)) / completed if completed else None)}",
        ),
        summary_row(
            f"Std {seconds(workflow_stats['stddev'])}",
            f"HTTP err {totals['http_error_responses']}",
            "",
        ),
        summary_row(f"Min {seconds(workflow_stats['min'])}", "", ""),
        summary_row(f"Max {seconds(workflow_stats['max'])}", "", ""),
        "└" + "─" * 26 + "┴" + "─" * 26 + "┴" + "─" * 26 + "┘",
        "",
        "FAILURE SUMMARY  " + ("✓ None" if failed_count == 0 else ""),
    ])
    lines.extend([
        f"  Workflow failures : {failed_count}/{completed}",
        f"  Step failures     : {total_attempted - total_successful}",
        f"  Request failures  : {totals['failed_requests']}",
        f"  HTTP errors       : {totals['http_error_responses']}",
    ])
    failed_steps = [
        (name, records) for name, records in step_records.items()
        if any(not r["success"] for r in records)
    ]
    if not failed_steps:
        pass
    else:
        lines.extend([
            "",
            "  Failed steps",
            "  " + "-" * 74,
            f"  {'Step':<28} {'Failures':>10} {'Attempts':>10} {'Failure rate':>14}",
            "  " + "-" * 74,
        ])
        failed_steps.sort(key=lambda item: sum(not r["success"] for r in item[1]), reverse=True)
        for name, records in failed_steps:
            failures = [r for r in records if not r["success"]]
            lines.append(
                f"  {name:<28} {len(failures):>10} {len(records):>10} "
                f"{len(failures) / len(records) * 100:>13.2f}%"
            )
        lines.extend(["  " + "-" * 74, "", "  Main recorded reasons"])
        for name, records in failed_steps:
            reasons = Counter(
                (r["error"] or "No error recorded").splitlines()[0]
                for r in records if not r["success"]
            )
            lines.append(f"    {name}")
            for reason, count in reasons.most_common(3):
                lines.append(f"      - {reason}  x {count}")
            if len(reasons) > 3:
                lines.append(f"      + {len(reasons) - 3} other recorded errors")
    displayed_files = artifact_names or [
        f"{summary['experiment_type']}_measurements.json",
        f"{summary['experiment_type']}_summary.json",
        "network_quality.json",
        "experiment.log",
    ]
    lines.extend([
        "",
        "FILES",
        "  " + " · ".join(displayed_files),
        "",
        f"ID  {experiment_id}",
    ])
    lines.append("=" * 80)
    logger.info("\n%s", "\n".join(lines))


def run_once(
    playwright, profile, run_id, logger, *, flow=None, headless=True,
    run_number=1, num_runs=1, measurement_factory=WorkflowMeasurements,
    on_started=None, on_completed=None,
    browser_engine="firefox", persistent_profile=None, profile_directory=None,
) -> Dict[str, Any]:
    """One IIT workflow; optional observers support external supervision."""
    flow = flow or PORTALS[DEFAULT_PORTAL_NAME].flow
    workflow_started = time.perf_counter()
    if on_started:
        on_started(workflow_started)
    browser = None
    context = None
    measurements: Optional[WorkflowMeasurements] = None
    success = False
    error: Optional[str] = None
    try:
        if browser_engine == "chromium" and persistent_profile:
            context = create_persistent_context(
                playwright, persistent_profile, headless=headless,
                profile_directory=profile_directory,
            )
            logger.info("[Run %s/%s] Chromium (persistent) launched", run_number, num_runs)
            page = context.pages[0] if context.pages else context.new_page()
        else:
            browser = create_browser(playwright, headless=headless)
            logger.info("[Run %s/%s] Firefox launched", run_number, num_runs)
            context = browser.new_context()
            page = context.new_page()
        page.add_init_script(
            """() => {
                window.__baselineLcp = null;
                try {
                    new PerformanceObserver((list) => {
                        for (const entry of list.getEntries()) {
                            if (entry.startTime > 0) {
                                window.__baselineLcp = entry.startTime;
                            }
                        }
                    }).observe({
                        type: "largest-contentful-paint",
                        buffered: true
                    });
                } catch (_) {}
            }"""
        )
        measurements = measurement_factory(page, run_id, logger)
        try:
            flow(page, profile, measurements)
            success = True
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        workflow_duration_ms = (
            time.perf_counter() - workflow_started
        ) * 1000
        if on_completed:
            on_completed(run_payload(run_id, workflow_duration_ms, success, error, measurements, None))
        if context is not None:
            try:
                context.close()
            except Exception as exc:
                if error is None:
                    error = f"{type(exc).__name__}: {exc}"
            finally:
                if browser is not None:
                    try:
                        browser.close()
                    except Exception as exc:
                        if error is None:
                            error = f"{type(exc).__name__}: {exc}"
        elif browser is not None:
            try:
                browser.close()
            except Exception as exc:
                if error is None:
                    error = f"{type(exc).__name__}: {exc}"
    return run_payload(
        run_id, workflow_duration_ms, success, error, measurements, None,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", choices=PORTALS, default=DEFAULT_PORTAL_NAME)
    parser.add_argument("--profile", type=Path, help="Override the portal's default profile")
    parser.add_argument("--runs", type=int, default=NUM_RUNS,
                        help="Workflow repetitions (NUM_RUNS or 10)")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Show the browser for this invocation without changing the portal default",
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")

    portal = PORTALS[args.portal]
    headless = False if args.headed else portal.headless
    profile_path = (args.profile or ROOT / portal.profile).resolve()
    profile = load_profile(str(profile_path))
    experiment_id, started_at, experiment_directory = new_experiment(
        args.portal,
        results_directory=args.results_dir.resolve(),
    )
    measurements_path = experiment_directory / "baseline_measurements.json"
    summary_path = experiment_directory / "baseline_summary.json"
    network_quality_path = experiment_directory / "network_quality.json"
    logger = configure_logging(experiment_directory / "experiment.log", portal=args.portal)
    logger.info("Experiment started: %s", experiment_id)
    logger.info("Portal: %s", args.portal)
    logger.info("URL: %s", portal.url)
    logger.info("Profile: %s", profile_path)
    logger.info("Browser mode: %s", "headless" if headless else "headed")
    network_quality_path.write_text(
        json.dumps(
            measure_network_quality(
                experiment_id,
                args.portal,
                portal.url,
                RUN_NETWORK_QUALITY_TESTS,
                logger,
            ),
            indent=2,
        )
        + "\n"
    )
    run_results: List[Dict[str, Any]] = []
    with sync_playwright() as playwright:
        for run_number in range(1, args.runs + 1):
            run_id = f"run_{run_number:03d}"
            logger.info("[Run %s/%s] Starting", run_number, args.runs)
            run_results.append(run_once(
                playwright, profile, run_id, logger,
                flow=portal.flow,
                headless=headless,
                run_number=run_number,
                num_runs=args.runs,
                browser_engine=portal.engine,
                persistent_profile=portal.persistent_profile,
                profile_directory=portal.profile_directory,
            ))
            run_summary = run_results[-1]["workflow_summary"]
            logger.info(
                "[Run %s/%s] %s",
                run_number,
                args.runs,
                "SUCCESS" if run_summary["success"] else f"FAILED: {run_summary['error']}",
            )
            logger.info(
                "           Workflow time: %.2f ms | Requests: %s | Failed: %s",
                run_summary["duration_ms"],
                run_summary["total_requests"],
                run_summary["failed_requests"],
            )
            logger.info("[Run %s/%s] Browser closed", run_number, args.runs)
            write_measurements(
                measurements_path,
                experiment_id,
                started_at,
                None,
                run_results,
                portal_name=args.portal,
                requested_runs=args.runs,
                headless=headless,
                browser=portal.engine,
            )
            if run_number < args.runs:
                requested_delay_seconds = random.uniform(2.0, 10.0)
                logger.info(
                    "[Run %s/%s] Waiting %.2f seconds before next run",
                    run_number,
                    args.runs,
                    requested_delay_seconds,
                )
                delay_started = time.perf_counter()
                time.sleep(requested_delay_seconds)
                delay_ms = (time.perf_counter() - delay_started) * 1000
                run_results[-1]["inter_run_delay_ms"] = round_ms(delay_ms)
                logger.info(
                    "[Run %s/%s] Inter-run wait complete: %.2f ms",
                    run_number,
                    args.runs,
                    delay_ms,
                )
                write_measurements(
                    measurements_path,
                    experiment_id,
                    started_at,
                    None,
                    run_results,
                    portal_name=args.portal,
                    requested_runs=args.runs,
                    headless=headless,
                    browser=portal.engine,
                )
    ended_at = datetime.now().astimezone().isoformat(timespec="seconds")
    write_measurements(
        measurements_path,
        experiment_id,
        started_at,
        ended_at,
        run_results,
        portal_name=args.portal,
        requested_runs=args.runs,
        headless=headless,
        browser=portal.engine,
    )
    summary = create_summary(
        experiment_id,
        run_results,
        portal_name=args.portal,
        portal_url=portal.url,
        requested_runs=args.runs,
    )
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    log_final_summary(logger, experiment_id, summary, run_results)


if __name__ == "__main__":
    main()
