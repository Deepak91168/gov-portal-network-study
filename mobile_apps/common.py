"""Small, reusable measurement helpers for Android application workflows."""

from __future__ import annotations

import time
import traceback
from datetime import datetime
from typing import Callable


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


class MobileWorkflow:
    """Record step timings without imposing a web-browser measurement model."""

    def __init__(self, device, app: str, package: str):
        self.device = device
        self.app = app
        self.package = package
        self.steps: list[dict] = []
        self.failure_step: str | None = None

    def step(self, name: str, action: Callable[[], object]) -> object:
        started_at = _now()
        started = time.monotonic()
        try:
            value = action()
        except Exception as exc:
            self.failure_step = name
            self.steps.append({
                "step": name,
                "started_at": started_at,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "success": False,
                "error": f"{type(exc).__name__}: {exc}",
            })
            raise
        self.steps.append({
            "step": name,
            "started_at": started_at,
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "success": True,
            "error": None,
        })
        return value

    @staticmethod
    def require_wait(selector, timeout: float, message: str) -> None:
        if not selector.wait(timeout=timeout):
            raise TimeoutError(message)

    def require_app_wait(self, selector, timeout: float, message: str) -> None:
        """Wait for UI readiness, but fail promptly if the app exits or crashes."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if selector.exists:
                return
            current = self.device.app_current()
            if current.get("package") != self.package:
                raise RuntimeError(
                    f"{self.app} closed while waiting for UI readiness; "
                    f"foreground package is {current.get('package')!r}"
                )
            time.sleep(0.5)
        raise TimeoutError(message)

    def run(self, actions: Callable[["MobileWorkflow"], dict | None]) -> dict:
        started_at = _now()
        started = time.monotonic()
        details: dict = {}
        error = None
        success = False
        try:
            details = actions(self) or {}
            success = True
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            details["traceback"] = traceback.format_exc()
        finally:
            try:
                self.device.app_stop(self.package)
            except Exception as exc:
                details["cleanup_error"] = f"{type(exc).__name__}: {exc}"
        return {
            "app": self.app,
            "package": self.package,
            "started_at": started_at,
            "ended_at": _now(),
            "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "success": success,
            "failure_step": self.failure_step,
            "error": error,
            "steps": self.steps,
            "details": details,
        }
