"""Reusable AGMARKNET locators for the filter-driven price lookup flow.

The filter widgets are custom checkbox dropdowns (not native <select>
elements); each option list only mounts to the DOM while its own dropdown is
open, so a generic positional selector safely targets whichever panel is
currently open.
"""

STATE_FILTER_BUTTON_NAME = "All States/UT, All States/UT"
FETCH_BUTTON_NAME = "Apply filters and fetch data"
ALL_STATES_TEXT = "All States/UT"
FIRST_CHECKBOX = ".w-5"
CAPTCHA_ERROR_TEXT = "Enter valid captcha"
