import time
import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page


@dataclass
class NetworkSnapshot:
    requests: int
    failed_requests: int
    http_error_responses: int
    known_downlink_bytes: int
    unknown_downlink_sizes: int
    known_uplink_bytes: int
    unknown_uplink_sizes: int


class MetricsInterceptor:
    """Collect browser network counters and browser performance entries."""

    def __init__(self) -> None:
        self._request_ids: set[int] = set()
        self._request_started: Dict[int, float] = {}
        self._request_durations_ms: List[float] = []
        self._failed_request_ids: set[int] = set()
        self._http_error_request_ids: set[int] = set()
        self._downlink_bytes = 0
        self._unknown_downlink_sizes = 0
        self._uplink_bytes = 0
        self._unknown_uplink_sizes = 0

    def attach(self, page: Page) -> None:
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    def _on_request(self, request: Any) -> None:
        request_id = id(request)
        self._request_ids.add(request_id)
        self._request_started[request_id] = time.perf_counter()
        try:
            post_data = request.post_data_buffer
            if post_data is not None:
                self._uplink_bytes += len(post_data)
        except PlaywrightError:
            self._unknown_uplink_sizes += 1

    def _on_response(self, response: Any) -> None:
        request_id = id(response.request)
        started = self._request_started.pop(request_id, None)
        if started is not None:
            self._request_durations_ms.append(
                (time.perf_counter() - started) * 1000
            )
        if response.status >= 400:
            self._http_error_request_ids.add(request_id)

        try:
            self._downlink_bytes += len(response.body())
        except PlaywrightError:
            self._unknown_downlink_sizes += 1

    def _on_request_failed(self, request: Any) -> None:
        self._failed_request_ids.add(id(request))

    def snapshot(self) -> NetworkSnapshot:
        return NetworkSnapshot(
            requests=len(self._request_ids),
            failed_requests=len(self._failed_request_ids),
            http_error_responses=len(self._http_error_request_ids),
            known_downlink_bytes=self._downlink_bytes,
            unknown_downlink_sizes=self._unknown_downlink_sizes,
            known_uplink_bytes=self._uplink_bytes,
            unknown_uplink_sizes=self._unknown_uplink_sizes,
        )

    @staticmethod
    def diff(
        before: NetworkSnapshot,
        after: NetworkSnapshot,
    ) -> Dict[str, Optional[int]]:
        return {
            "request_count": after.requests - before.requests,
            "failed_requests": after.failed_requests - before.failed_requests,
            "http_error_responses": (
                after.http_error_responses - before.http_error_responses
            ),
            "downlink_bytes": (
                max(0, after.known_downlink_bytes - before.known_downlink_bytes)
            ),
            "uplink_bytes": (
                max(0, after.known_uplink_bytes - before.known_uplink_bytes)
            ),
        }

    @staticmethod
    def navigation_metrics(page: Page) -> Dict[str, Optional[float]]:
        return page.evaluate(
            """() => {
                const entries = performance.getEntriesByType("navigation");
                const nav = entries.length ? entries[entries.length - 1] : null;
                if (!nav) {
                    return {
                        ttfb_ms: null,
                        dom_content_loaded_ms: null,
                        page_load_ms: null
                    };
                }
                return {
                    ttfb_ms: nav.responseStart - nav.requestStart,
                    dom_content_loaded_ms: nav.domContentLoadedEventEnd > 0
                        ? nav.domContentLoadedEventEnd - nav.startTime
                        : null,
                    page_load_ms: nav.loadEventEnd > 0
                        ? nav.loadEventEnd - nav.startTime
                        : null
                };
            }"""
        )

    @staticmethod
    def lcp(page: Page) -> Optional[float]:
        return page.evaluate("() => window.__baselineLcp ?? null")

    @staticmethod
    def navigation_identity(page: Page) -> Optional[float]:
        return page.evaluate("() => performance.timeOrigin ?? null")


class WorkflowMeasurements:
    """Record step timings without embedding output or aggregation in a flow."""

    def __init__(
        self,
        page: Page,
        run_id: str,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.page = page
        self.run_id = run_id
        self.interceptor = MetricsInterceptor()
        self.interceptor.attach(page)
        self.steps: List[Dict[str, Any]] = []
        self.page_errors: List[str] = []
        page.on("pageerror", lambda error: self.page_errors.append(str(error)))
        self.logger = logger

    def measure_step(
        self,
        step_id: int,
        step_name: str,
        action: Callable[[], None],
        expected_state: Locator,
        *,
        navigation: bool = False,
        expected_state_timeout_ms: Optional[float] = None,
        action_metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        before = self.interceptor.snapshot()
        page_errors_before = len(self.page_errors)
        measurement_warnings: List[str] = []
        navigation_identity_before = None
        if navigation:
            try:
                navigation_identity_before = self.interceptor.navigation_identity(self.page)
            except PlaywrightError as exc:
                measurement_warnings.append(
                    f"navigation_identity_before_unavailable: {exc}"
                )
        started = time.perf_counter()
        error: Optional[str] = None
        success = False
        if self.logger:
            self.logger.info(
                "[%s] Step %s - %s",
                self.run_id,
                step_id,
                step_name,
            )
        try:
            action()
            expected_state.wait_for(
                state="visible",
                timeout=expected_state_timeout_ms,
            )
            success = True
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            after = self.interceptor.snapshot()
            network = self.interceptor.diff(before, after)
            navigation_metrics = {
                "ttfb_ms": None,
                "dom_content_loaded_ms": None,
                "page_load_ms": None,
            }
            lcp_ms = None
            if navigation:
                try:
                    navigation_identity_after = self.interceptor.navigation_identity(self.page)
                except PlaywrightError as exc:
                    measurement_warnings.append(
                        f"navigation_identity_after_unavailable: {exc}"
                    )
                    navigation_identity_after = None
                same_document = (
                    navigation_identity_before is not None
                    and navigation_identity_after == navigation_identity_before
                )
                if same_document:
                    measurement_warnings.append(
                        "navigation_metrics_not_applicable: no new document navigation"
                    )
                else:
                    try:
                        navigation_metrics = self.interceptor.navigation_metrics(self.page)
                    except PlaywrightError as exc:
                        measurement_warnings.append(
                            f"navigation_metrics_unavailable: {exc}"
                        )
                    try:
                        lcp_ms = self.interceptor.lcp(self.page)
                    except PlaywrightError as exc:
                        measurement_warnings.append(f"lcp_unavailable: {exc}")
            self.steps.append(
                {
                    "record_type": "step",
                    "run_id": self.run_id,
                    "step_id": step_id,
                    "step_name": step_name,
                    "navigation": navigation,
                    "duration_ms": duration_ms,
                    "success": success,
                    "error": error,
                    "action_metadata": dict(action_metadata or {}),
                    "page_errors": self.page_errors[page_errors_before:],
                    "measurement_warnings": measurement_warnings,
                    **navigation_metrics,
                    "lcp_ms": lcp_ms,
                    **network,
                }
            )
            if self.logger:
                for warning in measurement_warnings:
                    log_method = (
                        self.logger.info
                        if warning.startswith("navigation_metrics_not_applicable:")
                        else self.logger.warning
                    )
                    log_method(
                        "[%s] Step %s - %s", self.run_id, step_id, warning
                    )
            if self.logger:
                status = "SUCCESS" if success else f"FAILED - {error}"
                self.logger.info(
                    "[%s] Step %s - %s - %.2f ms",
                    self.run_id,
                    step_id,
                    status,
                    duration_ms,
                )

    def workflow_network_totals(self) -> Dict[str, Any]:
        snapshot = self.interceptor.snapshot()
        return {
            "request_count": snapshot.requests,
            "failed_requests": snapshot.failed_requests,
            "http_error_responses": snapshot.http_error_responses,
            "downlink_bytes": (
                snapshot.known_downlink_bytes
            ),
            "uplink_bytes": (
                snapshot.known_uplink_bytes
            ),
            "request_durations_ms": list(self.interceptor._request_durations_ms),
        }
