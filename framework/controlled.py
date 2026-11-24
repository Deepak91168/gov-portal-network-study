"""Durable step checkpoints and supervision outside the emulated network."""
import json
import os
import signal
import subprocess
import time
from pathlib import Path

from framework.metrics import WorkflowMeasurements


WORKFLOW_LIMIT_SECONDS = 600
STARTUP_LIMIT_SECONDS = 60
CLEANUP_LIMIT_SECONDS = 10


def write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


class CheckpointMeasurements(WorkflowMeasurements):
    """Observe existing measurement behavior without changing action timeouts."""

    def __init__(self, page, run_id, logger, checkpoint):
        super().__init__(page, run_id, logger)
        self.checkpoint = checkpoint

    def measure_step(self, step_id, step_name, action, expected_state, **kwargs):
        active = {"step_id": step_id, "step_name": step_name,
                  "started_monotonic": time.monotonic(), "navigation": kwargs.get("navigation", False)}
        self.checkpoint(self, active)
        try:
            return super().measure_step(step_id, step_name, action, expected_state, **kwargs)
        finally:
            # If a browser failure prevented base-class metric collection, keep
            # the active step so the supervisor can still identify the failure.
            recorded = self.steps and self.steps[-1]["step_id"] == step_id
            self.checkpoint(self, None if recorded else active)


def _session_members(session_id: int) -> dict[int, str]:
    members = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if int(fields[3]) == session_id and fields[0] != "Z":
                members[int(entry.name)] = fields[19]  # PID start time guards reuse
        except (OSError, ValueError, IndexError):
            continue
    return members


def stop_processes(process: subprocess.Popen) -> None:
    # The controller starts a private session; Mahimahi and Firefox inherit it.
    # Enumerating the session also catches children after the launcher exits.
    def send(sig):
        for pid, started in _session_members(process.pid).items():
            try:
                current = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                if current[19] == started:
                    os.kill(pid, sig)
            except (ProcessLookupError, FileNotFoundError):
                pass

    send(signal.SIGTERM)
    deadline = time.monotonic() + 2
    while _session_members(process.pid) and time.monotonic() < deadline:
        process.poll()
        time.sleep(0.05)
    send(signal.SIGKILL)
    process.wait(timeout=5)
    if _session_members(process.pid):
        raise RuntimeError(f"Processes remain in controlled session {process.pid}; stopping batch")


def supervise(args: list[str], checkpoint_path: Path, output_path: Path, *, cwd: Path,
              env: dict, limit_seconds: float = WORKFLOW_LIMIT_SECONDS,
              progress=None) -> tuple[dict, str | None, int]:
    state = {}
    reason = None
    launched = time.monotonic()
    with output_path.open("w") as output:
        process = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while True:
                if checkpoint_path.exists():
                    state = json.loads(checkpoint_path.read_text())
                    if progress is not None:
                        progress(state)
                now = time.monotonic()
                started = state.get("workflow_started_monotonic")
                finished = state.get("workflow_finished_monotonic")
                if started is not None and (
                    (finished if finished is not None else now) - started >= limit_seconds
                ):
                    # A completion published at the boundary takes precedence
                    # if its timestamp is still within the workflow budget.
                    if checkpoint_path.exists():
                        state = json.loads(checkpoint_path.read_text())
                        if progress is not None:
                            progress(state)
                        finished = state.get("workflow_finished_monotonic")
                    if finished is None or finished - started >= limit_seconds:
                        reason = "WorkflowTimeout"
                        break
                if process.poll() is not None:
                    # The worker can publish its final state between the read
                    # above and exit; do not classify that race as a crash.
                    if checkpoint_path.exists():
                        state = json.loads(checkpoint_path.read_text())
                        if progress is not None:
                            progress(state)
                    started = state.get("workflow_started_monotonic")
                    finished = state.get("workflow_finished_monotonic")
                    if started is not None and finished is not None and finished - started >= limit_seconds:
                        reason = "WorkflowTimeout"
                    break
                if finished is not None and now - finished >= CLEANUP_LIMIT_SECONDS:
                    reason = "CleanupTimeout"
                    break
                if started is None and now - launched >= STARTUP_LIMIT_SECONDS:
                    reason = "StartupTimeout"
                    break
                time.sleep(0.05)
        finally:
            stop_processes(process)
    return state, reason, process.returncode


def failed_payload(state: dict, run_id: str, reason: str, duration_ms: float) -> dict:
    from scripts.run_experiment import run_payload

    payload = state.get("payload") or run_payload(run_id, duration_ms, False, reason, None, None)
    summary = payload["workflow_summary"]
    summary.update(duration_ms=round(duration_ms, 2), success=False, error=reason)
    active = state.get("active_step")
    if active and not any(s["step_id"] == active["step_id"] for s in payload["steps"]):
        elapsed = max(0, min(time.monotonic(),
                            state.get("workflow_started_monotonic", time.monotonic()) + duration_ms / 1000)
                      - active["started_monotonic"]) * 1000
        payload["steps"].append({
            "step_id": active["step_id"], "step_name": active["step_name"],
            "duration_ms": round(elapsed, 2), "success": False, "error": reason,
            "navigation": None,
            "action_metadata": {}, "page_errors": [], "measurement_warnings": [],
            "network": {"request_count": 0, "failed_requests": 0, "http_error_responses": 0,
                        "downlink_bytes": None, "uplink_bytes": None},
            "metrics_incomplete": True,
        })
        summary["failure_step"] = active["step_name"]
    summary["steps_attempted"] = len(payload["steps"])
    summary["metrics_incomplete"] = True
    return payload
