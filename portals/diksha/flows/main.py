"""Implement the stable DIKSHA textbook-filter workflow in this module.

Requires the Chromium persistent profile configured for the "diksha" entry
in framework/portals.py; the profile's saved session is what lets this flow
skip past a real login form.
"""

from playwright.sync_api import Page

from framework.metrics import WorkflowMeasurements
from framework.timing import homepage_timeout_ms
from portals.diksha.portal import DikshaPortal
from portals.diksha.selectors import (
    BOARD_OPTION_TEXT,
    BOARD_SELECT_TRIGGER,
    CLASS_OPTION,
    CLASS_SELECT_TRIGGER,
    CONTENT_TYPE_SELECT_TRIGGER,
    LOGIN_REGISTER_LINK_NAME,
    MEDIUM_OPTION_LABEL,
    MEDIUM_OPTION_TEXT,
    MEDIUM_SELECT_TRIGGER,
    SUBJECT_OPTION,
    SUBJECT_SELECT_TRIGGER,
)


def run_textbook_search(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Filter Board -> Medium -> Class -> Subject.

    The workflow intentionally ends before the unstable content-type menu.
    """
    step = measurements.measure_step

    login_register = page.get_by_role("link", name=LOGIN_REGISTER_LINK_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            DikshaPortal.base_url,
            wait_until="domcontentloaded",
            timeout=homepage_timeout_ms(),
        ),
        login_register,
        navigation=True,
    )

    board_trigger = page.locator(BOARD_SELECT_TRIGGER)
    step(
        2,
        "click_login_register",
        login_register.click,
        board_trigger,
    )

    board_option = page.get_by_text(BOARD_OPTION_TEXT)
    step(
        3,
        "open_board_select",
        board_trigger.click,
        board_option,
    )

    medium_trigger = page.locator(MEDIUM_SELECT_TRIGGER)
    step(
        4,
        "select_board",
        board_option.click,
        medium_trigger,
    )

    medium_option = page.get_by_label(MEDIUM_OPTION_LABEL).get_by_text(
        MEDIUM_OPTION_TEXT, exact=True
    )
    step(
        5,
        "open_medium_select",
        medium_trigger.click,
        medium_option,
    )

    class_trigger = page.locator(CLASS_SELECT_TRIGGER)
    step(
        6,
        "select_medium",
        medium_option.click,
        class_trigger,
    )

    class_option = page.locator(CLASS_OPTION)
    step(
        7,
        "open_class_select",
        class_trigger.click,
        class_option,
    )

    subject_trigger = page.locator(SUBJECT_SELECT_TRIGGER)
    step(
        8,
        "select_class",
        class_option.click,
        subject_trigger,
    )

    subject_option = page.locator(SUBJECT_OPTION)
    step(
        9,
        "open_subject_select",
        subject_trigger.click,
        subject_option,
    )

    content_type_trigger = page.locator(CONTENT_TYPE_SELECT_TRIGGER)
    step(
        10,
        "select_subject",
        subject_option.click,
        content_type_trigger,
    )
