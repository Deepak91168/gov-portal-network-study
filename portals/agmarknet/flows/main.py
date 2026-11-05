"""Implement the AGMARKNET commodity-price workflow in this module."""

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from framework.metrics import WorkflowMeasurements
from portals.agmarknet.portal import AgmarknetPortal
from portals.agmarknet.selectors import (
    CHECK_ICON,
    COMMODITY_GROUP_FILTER_BUTTON_NAME,
    DISTRICT_FILTER_BUTTON_NAME,
    FETCH_BUTTON_NAME,
    FIRST_LIST_ITEM,
    MARKET_FILTER_BUTTON_NAME,
    SECOND_LIST_ITEM,
    STATE_FILTER_BUTTON_NAME,
    STATE_LIST_ITEM,
    THIRD_LIST_ITEM,
)


RESULTS_SETTLE_TIMEOUT_MS = 20_000
SUBMIT_EXPECTED_STATE_TIMEOUT_MS = 30_000
# Degraded/lossy Mahimahi profiles (e.g. D3's 15.85% download loss) can push
# post-domcontentloaded hydration well past Playwright's 30s default.
HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS = 90_000


def run_price_lookup(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Filter State -> District -> Market -> Commodity Group, then fetch prices."""
    step = measurements.measure_step

    state_filter = page.get_by_role("button", name=STATE_FILTER_BUTTON_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            AgmarknetPortal.base_url,
            wait_until="domcontentloaded",
            timeout=240_000,
        ),
        state_filter,
        navigation=True,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    clear_all_states = page.locator(CHECK_ICON).first
    step(
        2,
        "open_state_filter",
        state_filter.click,
        clear_all_states,
    )

    state_option = page.locator(STATE_LIST_ITEM)
    step(
        3,
        "clear_all_states",
        clear_all_states.click,
        state_option,
    )

    district_filter = page.get_by_role("button", name=DISTRICT_FILTER_BUTTON_NAME)
    step(
        4,
        "select_state",
        state_option.click,
        district_filter,
    )

    clear_all_districts = page.locator(CHECK_ICON)
    step(
        5,
        "open_district_filter",
        district_filter.click,
        clear_all_districts,
    )

    district_option = page.locator(FIRST_LIST_ITEM)
    step(
        6,
        "clear_all_districts",
        clear_all_districts.click,
        district_option,
    )

    market_filter = page.get_by_role("button", name=MARKET_FILTER_BUTTON_NAME)
    step(
        7,
        "select_district",
        district_option.click,
        market_filter,
    )

    clear_all_markets = page.locator(CHECK_ICON).first
    step(
        8,
        "open_market_filter",
        market_filter.click,
        clear_all_markets,
    )

    first_market = page.locator(FIRST_LIST_ITEM)
    step(
        9,
        "clear_all_markets",
        clear_all_markets.click,
        first_market,
    )

    second_market = page.locator(SECOND_LIST_ITEM)
    third_market = page.locator(THIRD_LIST_ITEM)
    commodity_group_filter = page.get_by_role(
        "button", name=COMMODITY_GROUP_FILTER_BUTTON_NAME
    )
    step(
        10,
        "select_markets",
        lambda: _select_markets(first_market, second_market, third_market),
        commodity_group_filter,
    )

    fetch_button = page.get_by_role("button", name=FETCH_BUTTON_NAME)
    step(
        11,
        "open_commodity_group_filter",
        commodity_group_filter.click,
        fetch_button,
    )

    step(
        12,
        "submit_query",
        lambda: _submit_and_settle(page, fetch_button),
        page.locator("body"),
        expected_state_timeout_ms=SUBMIT_EXPECTED_STATE_TIMEOUT_MS,
    )


def _select_markets(first: Locator, second: Locator, third: Locator) -> None:
    first.click()
    second.click()
    third.click()


def _submit_and_settle(page: Page, fetch_button: Locator) -> None:
    fetch_button.click()
    try:
        page.wait_for_load_state("networkidle", timeout=RESULTS_SETTLE_TIMEOUT_MS)
    except PlaywrightError:
        # The results grid may keep long-lived connections open; treat a full
        # networkidle as a best-effort settle signal, not a hard requirement.
        pass
