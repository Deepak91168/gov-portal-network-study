from playwright.sync_api import sync_playwright

URL = "https://pmfby.gov.in/"

with sync_playwright() as p:

    browser = p.firefox.launch(headless=False)
    page = browser.new_page()

    page.goto(
        URL,
        wait_until="domcontentloaded",
        timeout=120000
    )

    # Open Premium Calculator
    page.get_by_role(
        "link",
        name="Calculate Now"
    ).click()

    # Season → Kharif
    page.get_by_label(
        "Select Season"
    ).select_option("01///Kharif")

    # Year → 2025
    page.get_by_label(
        "Select Year"
    ).select_option("2025")

    # Scheme → PMFBY
    page.get_by_label(
        "Select Scheme"
    ).select_option(
        "04///Pradhan Mantri Fasal Bima Yojana"
    )

    # State → Uttar Pradesh
    page.get_by_label(
        "Select State"
    ).select_option(
        "A3E1E1AD-A0F1-41F1-B557-741769808B77///UTTAR PRADESH"
    )

    # District
    page.get_by_label(
        "Select District"
    ).select_option(
        "43D52064-815B-4BC6-8C4B-15A7F19AF6CE"
    )

    # Crop → Pearl Millet (Bajra)
    page.get_by_label(
        "Select Crop"
    ).select_option(
        "6EBA253F-5001-436D-A73E-95551CEF7C25///Pearl Millet (Bajra)///1"
    )

    # Area → 5 hectares
    page.get_by_role(
        "spinbutton",
        name="Area (In Hectare)"
    ).fill("5")

    # Calculate premium
    page.get_by_role(
        "button",
        name="Check Premium"
    ).click()

    print("Premium calculated")

    # Keep result visible for inspection
    input("Press Enter to close...")

    browser.close()