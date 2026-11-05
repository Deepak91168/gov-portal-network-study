import re
from playwright.sync_api import sync_playwright

URL = "https://janaushadhi.gov.in/"

with sync_playwright() as p:

    browser = p.firefox.launch(
        headless=False
    )

    page = browser.new_page()

    page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=120000
    )

    # --------------------------------------------------
    # CLOSE FRAUD ALERT POPUP
    # --------------------------------------------------

    # Popup may or may not appear, so don't let it
    # cause the whole experiment to fail.
    try:
        close_button = (
            page.get_by_role("button")
            .filter(has_text=re.compile(r"^$"))
            .nth(1)
        )

        close_button.wait_for(
            state="visible",
            timeout=5000
        )

        close_button.click()
        print("Popup closed")

    except:
        print("Popup not present")

    # --------------------------------------------------
    # LOCATE KENDRA
    # --------------------------------------------------

    page.get_by_role(
        "button",
        name="Locate Kendra"
    ).click()

    # --------------------------------------------------
    # STATE
    # --------------------------------------------------

    page.locator(
        "#select-stateId"
    ).select_option("9")

    # --------------------------------------------------
    # DISTRICT
    # --------------------------------------------------

    page.locator(
        "#select-districtId"
    ).select_option("118")

    # --------------------------------------------------
    # PIN CODE
    # --------------------------------------------------

    page.get_by_role(
        "spinbutton",
        name="Search by Pin Code"
    ).fill("282006")

    # --------------------------------------------------
    # SEARCH
    # --------------------------------------------------

    page.get_by_role(
        "button",
        name="Search",
        exact=True
    ).click()

    print("Jan Aushadhi workflow completed")

    input("Press Enter to close...")

    browser.close()