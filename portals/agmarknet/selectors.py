"""Reusable AGMARKNET locators for the filter-driven price lookup flow.

The filter widgets are custom checkbox dropdowns (not native <select>
elements); each option list only mounts to the DOM while its own dropdown is
open, so a generic positional selector safely targets whichever panel is
currently open.
"""

CHECK_ICON = ".lucide.lucide-check"

STATE_FILTER_BUTTON_NAME = "All States/UT, All States/UT"
DISTRICT_FILTER_BUTTON_NAME = "All Districts, Agra ...more"
MARKET_FILTER_BUTTON_NAME = "All Markets, Achnera APMC ..."
COMMODITY_GROUP_FILTER_BUTTON_NAME = "All Commodity Groups, Cereals"
FETCH_BUTTON_NAME = "Apply filters and fetch data"

FIRST_LIST_ITEM = "div:nth-child(2) > .w-5"
SECOND_LIST_ITEM = "div:nth-child(3) > .w-5"
THIRD_LIST_ITEM = "div:nth-child(4) > .w-5"
STATE_LIST_ITEM = "div:nth-child(35) > .w-5"  # Uttar Pradesh in the default state list
