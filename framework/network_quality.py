import json
import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


def _timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _unavailable(error: str, **extra: Any) -> Dict[str, Any]:
    return {"status": "unavailable", **extra, "error": error}


def _find_executable(name: str) -> Optional[str]:
    executable = shutil.which(name)
    if executable:
        return executable
    local_executable = Path.home() / ".local" / "bin" / name
    return str(local_executable) if local_executable.is_file() else None


def _run_json_command(command: list[str], timeout_seconds: int = 180) -> Any:
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            completed.stderr.strip() or f"command exited with {completed.returncode}"
        )
    return json.loads(completed.stdout)


def _run_ndt7() -> Dict[str, Any]:
    executable = _find_executable("ndt7-client")
    if executable is None:
        raise FileNotFoundError("ndt7-client is not installed")
    completed = subprocess.run(
        [executable, "-format=json"],
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    lines = [
        json.loads(line)
        for line in completed.stdout.splitlines()
        if line.strip()
    ]
    summary = next(
        (line for line in lines if "ServerFQDN" in line),
        None,
    )
    if completed.returncode != 0 or not isinstance(summary, dict):
        raise RuntimeError(
            completed.stderr.strip()
            or "ndt7 did not return a measurement summary"
        )
    return summary


def _number(data: Any, *keys: str) -> Optional[float]:
    if not isinstance(data, dict):
        return None
    for key in keys:
        value = data.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _to_mbps(metric: Any) -> Optional[float]:
    if not isinstance(metric, dict):
        return None
    value = _number(metric, "Value")
    unit = str(metric.get("Unit", "")).lower()
    if value is None:
        return None
    if "bit" in unit and "mbit" not in unit:
        return value / 1_000_000
    return value


def measure_mlab_ndt7() -> Dict[str, Any]:
    executable = _find_executable("ndt7-client")
    result: Dict[str, Any] = {
        "status": "unavailable",
        "download_mbps": None,
        "upload_mbps": None,
        "rtt_ms": None,
        "loss_rate": None,
        "error": None,
    }
    if executable is None:
        result["error"] = "ndt7-client is not installed"
        return result
    try:
        data = _run_ndt7()
        download = data.get("Download", {})
        upload = data.get("Upload", {})
        download_mbps = _to_mbps(download.get("Throughput", {}))
        upload_mbps = _to_mbps(upload.get("Throughput", {}))
        rtt_ms = _number(download.get("Latency", {}), "Value")
        if download_mbps is None and upload_mbps is None:
            raise RuntimeError("ndt7 did not produce download or upload metrics")
        result.update(
            status="success",
            download_mbps=download_mbps,
            upload_mbps=upload_mbps,
            rtt_ms=rtt_ms,
        )
        return result
    except (
        OSError,
        RuntimeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def measure_ookla() -> Dict[str, Any]:
    executable = _find_executable("speedtest")
    result: Dict[str, Any] = {
        "status": "unavailable",
        "download_mbps": None,
        "upload_mbps": None,
        "ping_ms": None,
        "error": None,
    }
    if executable is None:
        result["error"] = "Ookla speedtest CLI is not installed"
        return result
    try:
        data = _run_json_command([executable, "--accept-license", "--accept-gdpr", "-f", "json"])
        if not isinstance(data, dict):
            raise ValueError("Ookla returned a non-object JSON result")
        result.update(
            status="success",
            download_mbps=(
                _number(data, "download_mbps")
                or (_number(data.get("download", {}), "bandwidth") or 0) * 8 / 1_000_000
            ),
            upload_mbps=(
                _number(data, "upload_mbps")
                or (_number(data.get("upload", {}), "bandwidth") or 0) * 8 / 1_000_000
            ),
            ping_ms=_number(data, "ping_ms")
            or _number(data.get("ping", {}), "latency"),
        )
        return result
    except (
        OSError,
        RuntimeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def measure_trai() -> Dict[str, Any]:
    executable = shutil.which("trai-myspeed")
    result: Dict[str, Any] = {
        "status": "unavailable",
        "download_mbps": None,
        "upload_mbps": None,
        "latency_ms": None,
        "error": None,
    }
    if executable is None:
        result["error"] = "No supported TRAI MySpeed CLI is available"
        return result
    try:
        data = _run_json_command([executable, "--json"])
        if not isinstance(data, dict):
            raise ValueError("TRAI MySpeed returned a non-object JSON result")
        result.update(
            status="success",
            download_mbps=_number(data, "download_mbps"),
            upload_mbps=_number(data, "upload_mbps"),
            latency_ms=_number(data, "latency_ms"),
        )
        return result
    except (
        OSError,
        RuntimeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.TimeoutExpired,
    ) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def measure_network_quality(
    experiment_id: str,
    portal: str,
    portal_url: str,
    enabled: bool,
    logger: Optional[logging.Logger] = None,
) -> Dict[str, Any]:
    started_at = _timestamp()
    if enabled:
        if logger:
            logger.info("[Network Quality] Starting...")
            logger.info("[1/3] M-Lab NDT7")
        mlab = measure_mlab_ndt7()
        _log_provider_result(logger, "M-Lab NDT7", mlab, "rtt_ms")
        if logger:
            logger.info("[2/3] Ookla")
        ookla = measure_ookla()
        _log_provider_result(logger, "Ookla", ookla, "ping_ms")
        if logger:
            logger.info("[3/3] TRAI")
        trai = measure_trai()
        _log_provider_result(logger, "TRAI", trai, "latency_ms")
        if logger:
            logger.info("[Network Quality] Complete")
    else:
        if logger:
            logger.info("[Network Quality] Skipped by configuration")
        mlab = _unavailable("network-quality tests disabled", download_mbps=None, upload_mbps=None, rtt_ms=None, loss_rate=None)
        ookla = _unavailable("network-quality tests disabled", download_mbps=None, upload_mbps=None, ping_ms=None)
        trai = _unavailable("network-quality tests disabled", download_mbps=None, upload_mbps=None, latency_ms=None)
    return {
        "experiment_id": experiment_id,
        "portal": portal,
        "portal_url": portal_url,
        "measurement": {
            "started_at": started_at,
            "ended_at": _timestamp(),
            "enabled": enabled,
        },
        "mlab_ndt7": mlab,
        "ookla": ookla,
        "trai": trai,
    }


def _log_provider_result(
    logger: Optional[logging.Logger],
    name: str,
    result: Dict[str, Any],
    latency_key: str,
) -> None:
    if logger is None:
        return
    if result["status"] != "success":
        logger.info("[%s] FAILED: %s", name, result["error"])
        return
    message = (
        "      Download: %s Mbps | Upload: %s Mbps | %s: %s ms"
        % (
            result.get("download_mbps"),
            result.get("upload_mbps"),
            latency_key,
            result.get(latency_key),
        )
    )
    if name == "M-Lab NDT7":
        message += f" | Loss: {result.get('loss_rate')}"
    logger.info(message)
