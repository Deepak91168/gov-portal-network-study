from playwright.sync_api import sync_playwright, expect

URL = "https://ejalshakti.gov.in/jjm/citizen_corner/villageinformation.aspx"

with sync_playwright() as p:

    browser = p.firefox.launch(headless=False)
    page = browser.new_page()

    page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=120000
    )

    # State → Uttar Pradesh
    page.locator("#ddState").select_option("31")

    # District → Agra
    page.locator("#ddDistrict").select_option("471")

    # --------------------------------------------------
    # VILLAGE AUTOCOMPLETE
    # --------------------------------------------------

    village = page.locator("#txtvillname")

    # Real key events because website uses:
    # onkeyup="showAutoComplete(this)"
    village.click()
    village.press_sequentially("Etmad", delay=100)

    # Wait for autocomplete table
    table = page.locator("#tblvillage")
    table.wait_for(state="visible", timeout=10000)

    # Get recommendation rows, ignoring the header
    recommendations = page.locator(
        "#tblvillage td[onclick]"
    )

    # Wait until at least one recommendation exists
    expect(recommendations.first).to_be_visible(timeout=10000)

    print(
        "Selecting first recommendation:",
        recommendations.first.inner_text()
    )

    # Click FIRST recommendation
    recommendations.first.click()

    # Make sure autocomplete actually populated textbox
    expect(village).not_to_have_value("Etmad", timeout=10000)

    print("Selected village:", village.input_value())

    # --------------------------------------------------
    # SHOW
    # --------------------------------------------------

    page.get_by_role(
        "button",
        name="Show"
    ).click()

    print("Show clicked successfully")

    input("Press Enter to close...")

    browser.close()