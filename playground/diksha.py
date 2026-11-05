from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "https://diksha.gov.in/"
PROFILE = Path.home() / ".playwright_profiles" / "diksha_chromium"

with sync_playwright() as p:

    # DIKSHA-specific persistent browser
    context = p.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        headless=False,
        slow_mo=1000
    )

    page = context.pages[0] if context.pages else context.new_page()

    page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=120000
    )

    # --------------------------------------------------
    # LOGIN / REGISTER
    # --------------------------------------------------

    page.get_by_role("link", name="Login / Register").click()

    # --------------------------------------------------
    # RECORDED DIKSHA FLOW
    # --------------------------------------------------

    page.locator(
        "#mat-select-12 > .mat-select-trigger > "
        ".mat-select-arrow-wrapper"
    ).click()

    page.get_by_text("CBSE").click()

    page.locator(
        "#mat-select-54 > .mat-select-trigger > "
        ".mat-select-arrow-wrapper"
    ).click()

    page.get_by_label("english").get_by_text(
        "English",
        exact=True
    ).click()

    page.locator(
        "#mat-select-116 > .mat-select-trigger > "
        ".mat-select-arrow-wrapper"
    ).click()

    page.locator(
        "#mat-option-2317 > .mat-option-text"
    ).click()

    page.locator(
        "#mat-select-198 > .mat-select-trigger > "
        ".mat-select-arrow-wrapper"
    ).click()

    page.locator(
        "#mat-option-2752 > .mat-option-pseudo-checkbox"
    ).click()

    page.locator(
        "#mat-select-300 > .mat-select-trigger > "
        ".mat-select-arrow-wrapper > .mat-select-arrow"
    ).click()

    page.get_by_role(
        "option",
        name="digital textbook"
    ).locator("mat-pseudo-checkbox").click()

    # --------------------------------------------------
    # DIGITAL TEXTBOOK
    # --------------------------------------------------

    page.get_by_role(
        "link",
        name="book Digital Textbook (NEW)"
    ).click()

    page.get_by_role(
        "button",
        name="Back"
    ).click()

    # --------------------------------------------------
    # SEARCH
    # --------------------------------------------------

    search = page.get_by_role(
        "textbox",
        name="Search or enter QR code"
    )

    search.fill("Mathematics")

    page.get_by_role(
        "button",
        name="Search"
    ).click()

    # --------------------------------------------------
    # OPEN RESULT
    # --------------------------------------------------

    page.get_by_role(
        "link",
        name=(
            "book Digital Textbook Mathematics (For Class 3) "
            "Board: State (Assam) Class 3"
        )
    ).click()

    # Back to results
    page.get_by_role(
        "button",
        name="Back",
        exact=True
    ).click()

    print("DIKSHA workflow completed.")

    # Close normally so persistent browser state gets written
    context.close()