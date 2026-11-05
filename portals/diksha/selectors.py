"""Reusable DIKSHA locators for the textbook-search flow.

The Angular Material `#mat-select-*` / `#mat-option-*` ids below are
generated per app bootstrap. They were recorded against the persistent,
already-authenticated Chromium profile this flow requires (see
framework/browser.py:create_persistent_context and the "diksha" entry in
framework/portals.py) and are only expected to stay stable for that profile.
"""

LOGIN_REGISTER_LINK_NAME = "Login / Register"

BOARD_SELECT_TRIGGER = "#mat-select-12 > .mat-select-trigger > .mat-select-arrow-wrapper"
BOARD_OPTION_TEXT = "CBSE"

MEDIUM_SELECT_TRIGGER = "#mat-select-54 > .mat-select-trigger > .mat-select-arrow-wrapper"
MEDIUM_OPTION_LABEL = "english"
MEDIUM_OPTION_TEXT = "English"

CLASS_SELECT_TRIGGER = "#mat-select-116 > .mat-select-trigger > .mat-select-arrow-wrapper"
CLASS_OPTION = "#mat-option-2317 > .mat-option-text"

SUBJECT_SELECT_TRIGGER = "#mat-select-198 > .mat-select-trigger > .mat-select-arrow-wrapper"
SUBJECT_OPTION = "#mat-option-2752 > .mat-option-pseudo-checkbox"

CONTENT_TYPE_SELECT_TRIGGER = (
    "#mat-select-300 > .mat-select-trigger > .mat-select-arrow-wrapper > .mat-select-arrow"
)
CONTENT_TYPE_OPTION_NAME = "digital textbook"

DIGITAL_TEXTBOOK_LINK_NAME = "book Digital Textbook (NEW)"
BACK_BUTTON_NAME = "Back"

SEARCH_TEXTBOX_NAME = "Search or enter QR code"
SEARCH_BUTTON_NAME = "Search"
