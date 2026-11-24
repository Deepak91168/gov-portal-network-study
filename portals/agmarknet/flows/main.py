"""Implement the current AGMARKNET filter/captcha-boundary workflow."""

from playwright.sync_api import Page

from framework.metrics import WorkflowMeasurements
from framework.timing import homepage_timeout_ms
from portals.agmarknet.portal import AgmarknetPortal
from portals.agmarknet.selectors import (
    ALL_STATES_TEXT,
    CAPTCHA_ERROR_TEXT,
    FETCH_BUTTON_NAME,
    FIRST_CHECKBOX,
    STATE_FILTER_BUTTON_NAME,
)


SUBMIT_EXPECTED_STATE_TIMEOUT_MS = 30_000
# Degraded/lossy Mahimahi profiles (e.g. D3's 15.85% download loss) can push
# post-domcontentloaded hydration well past Playwright's 30s default.
HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS = 90_000


def run_price_lookup(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Select the recorded state option and submit up to the captcha boundary."""
    step = measurements.measure_step

    state_filter = page.get_by_role("button", name=STATE_FILTER_BUTTON_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            AgmarknetPortal.base_url,
            wait_until="domcontentloaded",
            timeout=homepage_timeout_ms(),
        ),
        state_filter,
        navigation=True,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    all_states_option = page.get_by_text(ALL_STATES_TEXT).nth(1)
    step(
        2,
        "open_state_filter",
        state_filter.click,
        all_states_option,
    )

    first_checkbox = page.locator(FIRST_CHECKBOX).first
    step(
        3,
        "clear_all_states",
        all_states_option.click,
        first_checkbox,
    )

    fetch_button = page.get_by_role("button", name=FETCH_BUTTON_NAME)
    step(
        4,
        "select_state",
        first_checkbox.click,
        fetch_button,
    )

    captcha_error = page.get_by_text(CAPTCHA_ERROR_TEXT, exact=True)
    step(
        5,
        "submit_query",
        fetch_button.click,
        captcha_error,
        expected_state_timeout_ms=SUBMIT_EXPECTED_STATE_TIMEOUT_MS,
    )
