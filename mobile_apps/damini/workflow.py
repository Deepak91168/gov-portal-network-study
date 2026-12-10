"""Measured Damini workflow: launch and wait for the lightning status."""

import argparse
import json

import uiautomator2 as u2

from mobile_apps.common import MobileWorkflow


DEVICE = "emulator-5554"
PACKAGE = "com.lightening.app.damini"


def run_workflow(device, timeout: float = 120) -> dict:
    measurement = MobileWorkflow(device, "damini", PACKAGE)

    def actions(flow: MobileWorkflow) -> dict:
        flow.step("open_application", lambda: device.app_start(PACKAGE, stop=True))
        home = device(descriptionMatches=r"(?s)Home.*Tab 1 of 5")
        flow.step(
            "wait_for_homepage",
            lambda: flow.require_app_wait(home, timeout, "Damini homepage did not become ready"),
        )
        status = device(descriptionMatches=r"(?i).*lightning.*your area.*")
        flow.step(
            "wait_for_lightning_status",
            lambda: flow.require_app_wait(status, timeout, "Lightning status did not load"),
        )
        return {"lightning_status": status.info.get("contentDescription")}

    return measurement.run(actions)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", default=DEVICE)
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    result = run_workflow(u2.connect(args.device), args.timeout)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
