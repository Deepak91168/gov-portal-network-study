"""Implement the DIKSHA textbook-search workflow in this module.

Requires the Chromium persistent profile configured for the "diksha" entry
in framework/portals.py; the profile's saved session is what lets this flow
skip past a real login form.
"""

from playwright.sync_api import Locator, Page

from framework.metrics import WorkflowMeasurements
from portals.diksha.portal import DikshaPortal
from portals.diksha.selectors import (
    BACK_BUTTON_NAME,
    BOARD_OPTION_TEXT,
    BOARD_SELECT_TRIGGER,
    CLASS_OPTION,
    CLASS_SELECT_TRIGGER,
    CONTENT_TYPE_OPTION_NAME,
    CONTENT_TYPE_SELECT_TRIGGER,
    DIGITAL_TEXTBOOK_LINK_NAME,
    LOGIN_REGISTER_LINK_NAME,
    MEDIUM_OPTION_LABEL,
    MEDIUM_OPTION_TEXT,
    MEDIUM_SELECT_TRIGGER,
    SEARCH_BUTTON_NAME,
    SEARCH_TEXTBOX_NAME,
    SUBJECT_OPTION,
    SUBJECT_SELECT_TRIGGER,
)


def run_textbook_search(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    """Filter Board -> Medium -> Class -> Subject -> Digital Textbook, then
    search for and open the configured result."""
    step = measurements.measure_step

    login_register = page.get_by_role("link", name=LOGIN_REGISTER_LINK_NAME)
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            DikshaPortal.base_url,
            wait_until="domcontentloaded",
            timeout=240_000,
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

    content_type_option = page.get_by_role(
        "option", name=CONTENT_TYPE_OPTION_NAME
    ).locator("mat-pseudo-checkbox")
    step(
        11,
        "open_content_type_select",
        content_type_trigger.click,
        content_type_option,
    )

    digital_textbook_link = page.get_by_role(
        "link", name=DIGITAL_TEXTBOOK_LINK_NAME
    )
    step(
        12,
        "select_digital_textbook",
        content_type_option.click,
        digital_textbook_link,
    )

    back_button = page.get_by_role("button", name=BACK_BUTTON_NAME)
    step(
        13,
        "open_digital_textbook_resource",
        digital_textbook_link.click,
        back_button,
        navigation=True,
    )

    search_box = page.get_by_role("textbox", name=SEARCH_TEXTBOX_NAME)
    step(
        14,
        "back_to_filters",
        back_button.click,
        search_box,
    )

    search_result = page.get_by_role("link", name=profile["result_link_name"])
    step(
        15,
        "search_textbook",
        lambda: _search(page, search_box, profile["search_term"]),
        search_result,
    )

    exact_back_button = page.get_by_role(
        "button", name=BACK_BUTTON_NAME, exact=True
    )
    step(
        16,
        "open_search_result",
        search_result.click,
        exact_back_button,
        navigation=True,
    )

    step(
        17,
        "back_to_results",
        exact_back_button.click,
        page.locator("body"),
    )


def _search(page: Page, search_box: Locator, search_term: str) -> None:
    search_box.fill(search_term)
    page.get_by_role("button", name=SEARCH_BUTTON_NAME).click()
