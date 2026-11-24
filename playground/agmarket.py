from playwright.sync_api import sync_playwright

URL = "https://agmarknet.gov.in"

with sync_playwright() as p:

    browser = p.firefox.launch(
        headless=False,
        slow_mo=700
    )

    page = browser.new_page()

    page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=120000
    )

    # -------------------------
    # STATE
    # -------------------------

    
    page.pause()
    
    page.get_by_role(
        "button",
        name="All States/UT, All States/UT"
    ).click()

    # Uncheck "All States/UT"
    page.locator(".lucide.lucide-check").first.click()

    # Select Uttar Pradesh
    page.locator("div:nth-child(35) > .w-5").click()


    # -------------------------
    # DISTRICT
    # -------------------------

    page.get_by_role(
        "button",
        name="All Districts, Agra ...more"
    ).click()

    # Uncheck All Districts
    page.locator(".lucide.lucide-check").click()

    # Select recorded district
    page.locator("div:nth-child(2) > .w-5").click()


    # -------------------------
    # MARKET
    # -------------------------

    page.get_by_role(
        "button",
        name="All Markets, Achnera APMC ..."
    ).click()

    # Uncheck All Markets
    page.locator(".lucide.lucide-check").first.click()

    # Select recorded markets
    page.locator("div:nth-child(2) > .w-5").click()
    page.locator("div:nth-child(3) > .w-5").click()
    page.locator("div:nth-child(4) > .w-5").click()


    # -------------------------
    # COMMODITY GROUP
    # -------------------------

    page.get_by_role(
        "button",
        name="All Commodity Groups, Cereals"
    ).click()


    # -------------------------
    # GO
    # -------------------------

    page.get_by_role(
        "button",
        name="Apply filters and fetch data"
    ).click()

    print("Flow completed.")

    # Keep browser open for inspection
    input("Press Enter to close...")

    browser.close()