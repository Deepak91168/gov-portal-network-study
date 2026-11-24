"""Implement the Jan Aushadhi Kendra-locator workflow in this module."""

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from framework.metrics import WorkflowMeasurements
from framework.timing import homepage_timeout_ms
from portals.janaushadhi.portal import JanaushadhiPortal
from portals.janaushadhi.selectors import (
    CLOSE_BUTTON_NAME,
    DISTRICT_SELECT,
    LOCATE_KENDRA_BUTTON_NAME,
    PIN_CODE_SPINBUTTON_NAME,
    SEARCH_BUTTON_NAME,
    STATE_SELECT,
)


POPUP_TIMEOUT_MS = 5_000
RESULTS_SETTLE_TIMEOUT_MS = 20_000
# Degraded/lossy Mahimahi profiles can push post-domcontentloaded hydration
# well past Playwright's 30s default.
HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS = 90_000


def run_kendra_lookup(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Dismiss the optional popup, then State -> District -> Pin Code -> Search."""
    step = measurements.measure_step

    locate_kendra = page.get_by_role("button", name=LOCATE_KENDRA_BUTTON_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            JanaushadhiPortal.base_url,
            wait_until="domcontentloaded",
            timeout=homepage_timeout_ms(),
        ),
        locate_kendra,
        navigation=True,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    state_select = page.locator(STATE_SELECT)
    step(
        2,
        "open_locate_kendra",
        lambda: _dismiss_popup_and_click(page, locate_kendra),
        state_select,
    )

    district_select = page.locator(DISTRICT_SELECT)
    step(
        3,
        "select_state",
        lambda: state_select.select_option(profile["state_option_value"]),
        district_select,
    )

    pin_code_input = page.get_by_role("spinbutton", name=PIN_CODE_SPINBUTTON_NAME)
    step(
        4,
        "select_district",
        lambda: district_select.select_option(profile["district_option_value"]),
        pin_code_input,
    )

    search_button = page.get_by_role("button", name=SEARCH_BUTTON_NAME, exact=True)
    step(
        5,
        "enter_pin_code",
        lambda: pin_code_input.fill(str(profile["pin_code"])),
        search_button,
    )

    step(
        6,
        "search",
        lambda: _submit_and_settle(page, search_button),
        page.locator("body"),
        expected_state_timeout_ms=RESULTS_SETTLE_TIMEOUT_MS,
    )


def _dismiss_popup_and_click(page: Page, locate_kendra: Locator) -> None:
    # The fraud-alert popup may or may not appear; it must not fail the step.
    try:
        close_button = page.get_by_role(
            "button", name=CLOSE_BUTTON_NAME, exact=True
        )
        close_button.wait_for(state="visible", timeout=POPUP_TIMEOUT_MS)
        close_button.click()
    except PlaywrightError:
        pass
    locate_kendra.click()


def _submit_and_settle(page: Page, search_button: Locator) -> None:
    search_button.click()
    try:
        page.wait_for_load_state("networkidle", timeout=RESULTS_SETTLE_TIMEOUT_MS)
    except PlaywrightError:
        pass
