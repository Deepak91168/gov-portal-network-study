"""Measured Mausam workflow: open the Lightning view and wait for its data UI."""

import argparse
import json

import uiautomator2 as u2

from mobile_apps.common import MobileWorkflow


DEVICE = "emulator-5554"
PACKAGE = "com.imd.masuam"  # Package id published by the installed app.


def run_workflow(device, timeout: float = 120) -> dict:
    measurement = MobileWorkflow(device, "mausam", PACKAGE)

    def actions(flow: MobileWorkflow) -> dict:
        flow.step("open_application", lambda: device.app_start(PACKAGE, stop=True))
        menu = device(description="Menu drawer")
        flow.step(
            "wait_for_homepage",
            lambda: flow.require_app_wait(menu, timeout, "Mausam homepage did not become ready"),
        )
        location = device(descriptionContains="Kartavya Path")
        flow.step(
            "wait_for_location",
            lambda: flow.require_app_wait(location, timeout, "Mausam location did not load"),
        )
        location_name = location.info.get("contentDescription")
        temperature = device(descriptionMatches=r"(?i).*\d+.*°\s*c.*")
        flow.step(
            "wait_for_temperature",
            lambda: flow.require_app_wait(temperature, timeout, "Mausam temperature did not load"),
        )
        flow.step("open_menu", menu.click)
        lightning = device.xpath('//*[@content-desc="Lightning" and @clickable="true"]')
        flow.step("open_lightning", lambda: lightning.click(timeout=timeout))
        # "Hours" is present on the loaded detail panel but not on the home
        # screen. It replaces the former unconditional 30-second sleep.
        result = device(description="Hours")
        flow.step(
            "wait_for_lightning_view",
            lambda: flow.require_app_wait(result, timeout, "Mausam Lightning view did not load"),
        )
        return {"location": location_name}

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
