"""Internal one-run worker. Start through run_controlled_experiment."""
import argparse
import json
import logging
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from framework.controlled import CheckpointMeasurements, write_json
from framework.portals import PORTALS
from scripts.run_experiment import load_profile, run_once, run_payload
from framework.timing import HOMEPAGE_TIMEOUT_ENV


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    job = json.loads(args.job.read_text())
    path = Path(job["checkpoint"])
    namespace = os.readlink("/proc/self/ns/net")
    if not os.environ.get("MAHIMAHI_BASE") or namespace == job["host_namespace"]:
        raise RuntimeError("Worker is not inside a Mahimahi network namespace")
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)-5s | %(message)s")
    logger = logging.getLogger("controlled_worker")
    state = {"namespace": namespace, "mahimahi_base": os.environ["MAHIMAHI_BASE"]}
    write_json(path, state)
    if job.get("probe"):
        # Tests actual nesting and execution. Portal access is tested by the
        # normal workflow so probe traffic does not alter its cache or timing.
        state["probe_success"] = True
        write_json(path, state)
        return
    portal = PORTALS[job["portal"]]
    if job.get("homepage_timeout_seconds") is not None:
        os.environ[HOMEPAGE_TIMEOUT_ENV] = str(
            round(float(job["homepage_timeout_seconds"]) * 1000)
        )
    profile = load_profile(job["profile"])
    observed = {}

    def started(_):
        state["workflow_started_monotonic"] = time.monotonic()
        write_json(path, state)

    def checkpoint(measurements, active):
        observed["page"] = measurements.page
        elapsed = (time.monotonic() - state["workflow_started_monotonic"]) * 1000
        state.update(payload=run_payload(job["run_id"], elapsed, False, None, measurements, None),
                     active_step=active)
        write_json(path, state)

    def completed(payload):
        state.update(payload=payload, workflow_finished_monotonic=time.monotonic())
        page = observed.get("page")
        if page is not None:
            state["browser_state"] = {"measured_page_url": page.url,
                                      "open_page_urls": [p.url for p in page.context.pages]}
            logger.info("Final browser pages: %s", state["browser_state"])
        write_json(path, state)

    with sync_playwright() as playwright:
        result = run_once(
            playwright, profile, job["run_id"], logger, flow=portal.flow,
            headless=job.get("headless", portal.headless),
            run_number=job["run_number"], num_runs=job["num_runs"],
            measurement_factory=lambda page, run_id, log: CheckpointMeasurements(
                page, run_id, log, checkpoint),
            on_started=started, on_completed=completed,
            browser_engine=portal.engine, persistent_profile=portal.persistent_profile,
            profile_directory=portal.profile_directory,
        )
        state["payload"] = result
        state["cleanup_completed"] = True
        write_json(path, state)


if __name__ == "__main__":
    main()
