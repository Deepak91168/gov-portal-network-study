"""Implement the PMFBY premium-calculator workflow in this module."""

import re

from playwright.sync_api import Page

from framework.metrics import WorkflowMeasurements
from framework.timing import homepage_timeout_ms
from portals.pmfby.portal import PmfbyPortal
from portals.pmfby.selectors import (
    AREA_SPINBUTTON_NAME,
    CALCULATE_NOW_BUTTON_NAME,
    CHECK_PREMIUM_BUTTON_NAME,
    CROP_LABEL,
    DISTRICT_LABEL,
    SCHEME_LABEL,
    SEASON_LABEL,
    STATE_LABEL,
    YEAR_LABEL,
)


RESULTS_SETTLE_TIMEOUT_MS = 30_000
# Degraded/lossy Mahimahi profiles (e.g. D3's 15.85% download loss) can push
# post-domcontentloaded hydration well past Playwright's 30s default.
HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS = 90_000
PREMIUM_RESULT_TEXT = re.compile(r"Premium Paid By Farmer \(Rs\)\s*\d+")


def run_premium_calculation(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Open the calculator and fill Season -> Year -> Scheme -> State ->
    District -> Crop -> Area, then request the premium."""
    step = measurements.measure_step

    calculate_now = page.get_by_role("button", name=CALCULATE_NOW_BUTTON_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            PmfbyPortal.base_url,
            wait_until="domcontentloaded",
            timeout=homepage_timeout_ms(),
        ),
        calculate_now,
        navigation=True,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    season_select = page.get_by_label(SEASON_LABEL)
    step(
        2,
        "open_calculator",
        calculate_now.click,
        season_select,
        expected_state_timeout_ms=HOMEPAGE_EXPECTED_STATE_TIMEOUT_MS,
    )

    year_select = page.get_by_label(YEAR_LABEL)
    step(
        3,
        "select_season",
        lambda: season_select.select_option(profile["season_option_value"]),
        year_select,
    )

    scheme_select = page.get_by_label(SCHEME_LABEL)
    step(
        4,
        "select_year",
        lambda: year_select.select_option(profile["year_option_value"]),
        scheme_select,
    )

    state_select = page.get_by_label(STATE_LABEL)
    step(
        5,
        "select_scheme",
        lambda: scheme_select.select_option(profile["scheme_option_value"]),
        state_select,
    )

    district_select = page.get_by_label(DISTRICT_LABEL)
    step(
        6,
        "select_state",
        lambda: state_select.select_option(profile["state_option_value"]),
        district_select,
    )

    crop_select = page.get_by_label(CROP_LABEL)
    step(
        7,
        "select_district",
        lambda: district_select.select_option(profile["district_option_value"]),
        crop_select,
    )

    area_input = page.get_by_role("spinbutton", name=AREA_SPINBUTTON_NAME)
    step(
        8,
        "select_crop",
        lambda: crop_select.select_option(profile["crop_option_value"]),
        area_input,
    )

    check_premium = page.get_by_role("button", name=CHECK_PREMIUM_BUTTON_NAME)
    step(
        9,
        "enter_area",
        lambda: area_input.fill(str(profile["area_hectares"])),
        check_premium,
    )

    premium_result = page.get_by_text(PREMIUM_RESULT_TEXT).first
    step(
        10,
        "calculate_premium",
        check_premium.click,
        premium_result,
        expected_state_timeout_ms=RESULTS_SETTLE_TIMEOUT_MS,
    )
