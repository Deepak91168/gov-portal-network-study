"""Implement the JJM Citizen Corner village-lookup workflow in this module."""

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page, expect

from framework.metrics import WorkflowMeasurements
from portals.jjm_citizen_corner.portal import JjmCitizenCornerPortal
from portals.jjm_citizen_corner.selectors import (
    DISTRICT_SELECT,
    SHOW_BUTTON_NAME,
    STATE_SELECT,
    VILLAGE_AUTOCOMPLETE_ROWS,
    VILLAGE_AUTOCOMPLETE_TABLE,
    VILLAGE_INPUT,
)


AUTOCOMPLETE_TIMEOUT_MS = 90_000
RESULTS_SETTLE_TIMEOUT_MS = 20_000
HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS = 90_000


def run_village_lookup(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Select State -> District, look up a village by autocomplete, then Show."""
    step = measurements.measure_step

    state_select = page.locator(STATE_SELECT)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            JjmCitizenCornerPortal.base_url,
            wait_until="domcontentloaded",
            timeout=240_000,
        ),
        state_select,
        navigation=True,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    district_select = page.locator(DISTRICT_SELECT)
    step(
        2,
        "select_state",
        lambda: state_select.select_option(profile["state_option_value"]),
        district_select,
    )

    village_input = page.locator(VILLAGE_INPUT)
    step(
        3,
        "select_district",
        lambda: district_select.select_option(profile["district_option_value"]),
        village_input,
    )

    autocomplete_table = page.locator(VILLAGE_AUTOCOMPLETE_TABLE)
    step(
        4,
        "search_village",
        lambda: _search_village(village_input, profile["village_query"]),
        autocomplete_table,
        expected_state_timeout_ms=AUTOCOMPLETE_TIMEOUT_MS,
    )

    show_button = page.get_by_role("button", name=SHOW_BUTTON_NAME)
    step(
        5,
        "select_village_suggestion",
        lambda: _select_first_suggestion(page, village_input, profile["village_query"]),
        show_button,
    )

    step(
        6,
        "submit_show",
        lambda: _submit_and_settle(page, show_button),
        page.locator("body"),
        navigation=True,
        expected_state_timeout_ms=RESULTS_SETTLE_TIMEOUT_MS,
    )


def _search_village(village_input: Locator, query: str) -> None:
    village_input.click()
    # Real key events because the site wires autocomplete through onkeyup.
    # A larger delay avoids piling up one lookup request per keystroke on an
    # already-lossy connection.
    village_input.press_sequentially(query, delay=350)


def _select_first_suggestion(page: Page, village_input: Locator, query: str) -> None:
    recommendations = page.locator(VILLAGE_AUTOCOMPLETE_ROWS)
    expect(recommendations.first).to_be_visible(timeout=AUTOCOMPLETE_TIMEOUT_MS)
    recommendations.first.click()
    expect(village_input).not_to_have_value(query, timeout=AUTOCOMPLETE_TIMEOUT_MS)


def _submit_and_settle(page: Page, show_button: Locator) -> None:
    show_button.click()
    try:
        page.wait_for_load_state("networkidle", timeout=RESULTS_SETTLE_TIMEOUT_MS)
    except PlaywrightError:
        pass
