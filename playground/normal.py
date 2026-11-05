from playwright.sync_api import sync_playwright

URL = "https://www.google.com/"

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

    page.pause()
    print("Flow completed.")


    browser.close()