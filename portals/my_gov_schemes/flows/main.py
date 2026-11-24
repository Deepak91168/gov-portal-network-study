import time

from framework.metrics import WorkflowMeasurements
from framework.timing import homepage_timeout_ms
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from portals.my_gov_schemes.portal import MyGovSchemePortal


DISCOVERY_TIMEOUT_MS = 30_000
LOAD_GRACE_MS = 10_000
DISCOVERY_MAX_CLICKS = 3
DISCOVERY_RESPONSE_WAIT_MS = 5_000

def run_scheme_discovery(
    page: Page,
    profile: dict,
    measurements: WorkflowMeasurements,
) -> None:
    step = measurements.measure_step

    find_schemes_button = page.get_by_role(
        "button",
        name="Find Schemes For You",
    )
    step(
        1,
        "open_homepage",
        lambda: page.goto(
            MyGovSchemePortal.base_url,
            wait_until="domcontentloaded",
            timeout=homepage_timeout_ms(),
        ),
        find_schemes_button,
        navigation=True,
    )

    gender_option = page.locator(
        f'label[for="answer{profile["gender"]}"]'
    )
    discovery_diagnostics = {}
    step(
        2,
        "start_discovery",
        lambda: _start_discovery(
            page,
            find_schemes_button,
            gender_option,
            discovery_diagnostics,
        ),
        gender_option,
        action_metadata=discovery_diagnostics,
    )

    step(
        3,
        "select_gender",
        gender_option.click,
        page.get_by_role("combobox").first,
    )

    step(
        4,
        "select_age",
        lambda: _select_and_next(
            lambda: page.get_by_role("combobox").first.select_option(
                str(profile["age"])
            ),
            page,
        ),
        page.get_by_role("combobox").first,
    )

    step(
        5,
        "select_state",
        lambda: _select_and_next(
            lambda: page.get_by_role("combobox").first.select_option(
                profile["state"]
            ),
            page,
        ),
        page.locator("label").filter(has_text=profile["location"]),
    )

    location_option = page.locator("label").filter(
        has_text=profile["location"]
    )
    step(
        6,
        "select_location",
        lambda: _select_and_next(location_option.click, page),
        page.locator("label").filter(has_text=profile["category"]),
    )

    category_option = page.locator("label").filter(
        has_text=profile["category"]
    )
    category_input = page.locator(
        f'input[id="answer{profile["category"]}_caste"]'
    )
    disability = "Yes" if profile["disability"] else "No"
    disability_option = page.locator(
        f'label[for="answer{disability}_disability"]'
    )
    step(
        7,
        "select_category",
        lambda: _select_category_and_next(
            category_option,
            category_input,
            page,
        ),
        disability_option,
    )

    minority = "Yes" if profile["minority"] else "No"
    minority_option = page.locator(
        f'label[for="answer{minority}_minority"]'
    )
    step(
        8,
        "select_disability",
        disability_option.click,
        minority_option,
    )
    student = "Yes" if profile["student"] else "No"
    student_option = page.locator(f'label[for="answer{student}_isStudent"]')
    step(
        9,
        "select_minority",
        lambda: _select_and_next(minority_option.click, page),
        student_option,
    )

    bpl = "Yes" if profile["bpl"] else "No"
    bpl_option = page.locator(f'label[for="answer{bpl}_isBpl"]')
    step(
        10,
        "select_student",
        lambda: _select_and_next(student_option.click, page),
        bpl_option,
    )

    family_income = page.locator(
        'h2:has-text("What is your family\'s annual income?") + div input'
    )
    step(
        11,
        "select_bpl",
        bpl_option.click,
        family_income,
    )

    parent_income = page.locator(
        'h2:has-text("What is your parent / guardian\'s annual income?") + div input'
    )
    step(
        12,
        "submit_answers",
        lambda: _fill_and_next(
            family_income,
            str(profile["family_income"]),
            parent_income,
            str(profile["parent_income"]),
            page,
        ),
        page.locator("#scheme-name-0"),
        expected_state_timeout_ms=30_000,
    )

    first_scheme = page.locator("#scheme-name-0 a")
    step(
        13,
        "open_recommended_scheme",
        lambda: _open_recommended_scheme(page, first_scheme),
        page.locator("body"),
        navigation=True,
    )


def _start_discovery(
    page: Page,
    find_schemes_button: Locator,
    gender_option: Locator,
    diagnostics: dict,
) -> None:
    """Give client hydration a bounded grace period, then verify the transition."""
    started = time.perf_counter()

    def remaining_ms() -> int:
        elapsed_ms = (time.perf_counter() - started) * 1000
        return max(0, int(DISCOVERY_TIMEOUT_MS - elapsed_ms))

    diagnostics.update(
        load_grace_reached=False,
        load_grace_wait_ms=0,
        click_attempts=0,
        click_errors=[],
        expected_state="gender_question_visible",
    )
    load_started = time.perf_counter()
    try:
        page.wait_for_load_state(
            "load",
            timeout=max(1, min(LOAD_GRACE_MS, remaining_ms())),
        )
        diagnostics["load_grace_reached"] = True
    except PlaywrightError as exc:
        # Full load is only a hydration aid. Optional resources cannot fail the step.
        diagnostics["load_grace_error"] = f"{type(exc).__name__}: {exc}"
    finally:
        diagnostics["load_grace_wait_ms"] = round(
            (time.perf_counter() - load_started) * 1000,
            2,
        )

    try:
        for attempt in range(1, DISCOVERY_MAX_CLICKS + 1):
            if gender_option.is_visible():
                diagnostics["transition_observed"] = True
                return
            if not find_schemes_button.is_visible() or remaining_ms() <= 0:
                break

            diagnostics["click_attempts"] = attempt
            diagnostics.setdefault("click_elapsed_ms", []).append(
                round((time.perf_counter() - started) * 1000, 2)
            )
            try:
                find_schemes_button.click(
                    timeout=max(1, min(DISCOVERY_RESPONSE_WAIT_MS, remaining_ms()))
                )
            except PlaywrightTimeoutError as exc:
                if gender_option.is_visible():
                    diagnostics["transition_observed"] = True
                    return
                diagnostics["click_errors"].append(f"{type(exc).__name__}: {exc}")

            wait_ms = remaining_ms()
            if attempt < DISCOVERY_MAX_CLICKS:
                wait_ms = min(DISCOVERY_RESPONSE_WAIT_MS, wait_ms)
            try:
                gender_option.wait_for(state="visible", timeout=max(1, wait_ms))
                diagnostics["transition_observed"] = True
                return
            except PlaywrightTimeoutError:
                if attempt == DISCOVERY_MAX_CLICKS:
                    raise

        gender_option.wait_for(state="visible", timeout=max(1, remaining_ms()))
        diagnostics["transition_observed"] = True
    except PlaywrightTimeoutError:
        diagnostics["transition_observed"] = False
        diagnostics["failure_class"] = "application_not_interactive"
        raise
    finally:
        diagnostics["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
        try:
            diagnostics["button_visible_at_end"] = find_schemes_button.is_visible()
            diagnostics["gender_visible_at_end"] = gender_option.is_visible()
        except PlaywrightError as exc:
            diagnostics["final_state_error"] = f"{type(exc).__name__}: {exc}"


def _select_and_next(select_action, next_button) -> None:
    select_action()
    if hasattr(next_button, "get_by_role"):
        next_button.get_by_role("button", name="Next").click()
    else:
        next_button.click()


def _select_category_and_next(
    category_option: Locator,
    category_input: Locator,
    page: Page,
) -> None:
    category_option.click()
    category_input.wait_for(state="attached")
    category_id = category_input.get_attribute("id")
    if category_id is None:
        raise RuntimeError("Category input did not have an id")
    page.wait_for_function(
        "(selector) => document.querySelector(selector)?.checked === true",
        arg=f'input[id="{category_id}"]',
    )
    page.get_by_role("button", name="Next").click()


def _fill_and_next(
    family_income,
    family_income_value: str,
    parent_income,
    parent_income_value: str,
    page,
) -> None:
    family_income.fill(family_income_value)
    parent_income.fill(parent_income_value)
    page.get_by_role("button", name="Next").click()


def _open_recommended_scheme(page: Page, first_scheme) -> None:
    first_scheme.click()
    page.wait_for_load_state("load")
