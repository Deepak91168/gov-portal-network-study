"""Visually validate the current JJM state/district-to-PM2 workflow."""

import re

from playwright.sync_api import sync_playwright


URL = "https://ejalshakti.gov.in/jjm/citizen_corner/villageinformation.aspx"
PM2_LINK = re.compile(r"PM2 - JJM Benchmark - State", re.IGNORECASE)


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        try:
            print(f"Opening {URL}")
            page.goto(URL, wait_until="domcontentloaded", timeout=240_000)
            print(f"Loaded: {page.title()} | {page.url}")

            # Inspector exists only in this playground. Click Resume to watch
            # the state -> district -> PM2 sequence execute.
            page.pause()

            with page.expect_navigation(
                wait_until="domcontentloaded", timeout=90_000
            ):
                page.locator("#ddState").select_option("31")

            page.locator('#ddDistrict option[value="471"]').wait_for(
                state="attached", timeout=90_000
            )
            with page.expect_navigation(
                wait_until="domcontentloaded", timeout=90_000
            ):
                page.locator("#ddDistrict").select_option("471")

            with page.expect_navigation(
                wait_until="domcontentloaded", timeout=90_000
            ):
                page.get_by_role("link", name=PM2_LINK).click()

            print(f"Flow finished: {page.title()} | {page.url}")
            input("Inspect the result. Press Enter here to close...")
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
