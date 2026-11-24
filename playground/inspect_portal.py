"""Open any registered portal in Playwright Inspector for action recording."""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from framework.browser import create_browser, create_persistent_context
from framework.portals import PORTALS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", required=True, choices=PORTALS)
    args = parser.parse_args()
    portal = PORTALS[args.portal]

    with sync_playwright() as playwright:
        browser = None
        if portal.engine == "chromium" and portal.persistent_profile:
            context = create_persistent_context(
                playwright,
                portal.persistent_profile,
                headless=False,
                profile_directory=portal.profile_directory,
            )
            page = context.pages[0] if context.pages else context.new_page()
        else:
            browser = create_browser(playwright, headless=False)
            context = browser.new_context()
            page = context.new_page()

        try:
            print(f"Opening {args.portal}: {portal.url}")
            page.goto(portal.url, wait_until="domcontentloaded", timeout=240_000)
            print(f"Loaded: {page.title()} | {page.url}")
            print("Playwright Inspector is ready. Enable Record and perform the flow.")
            page.pause()
            input("Recording finished. Press Enter here to close...")
        finally:
            context.close()
            if browser is not None:
                browser.close()


if __name__ == "__main__":
    main()
