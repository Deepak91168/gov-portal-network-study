import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def create_browser(playwright, headless=False):
    return playwright.firefox.launch(
        headless=headless
    )

def create_page(browser):
    context = browser.new_context()
    page = context.new_page()
    return page


def _system_proxy() -> dict | None:
    # Unlike Firefox, Chromium does not read http_proxy/https_proxy on Linux;
    # it must be passed explicitly or direct connections silently hang on
    # networks (e.g. an institutional proxy) that block them.
    server = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    )
    return {"server": server} if server else None


def create_persistent_context(
    playwright, user_data_dir, headless=False, profile_directory=None
):
    """Chromium context backed by on-disk state (e.g. a saved login) for
    portals whose workflow depends on an already-authenticated session.

    ``profile_directory`` selects a specific Chrome profile inside
    ``user_data_dir`` (e.g. "Profile 1"). Chromium always opens "Default"
    otherwise, even if the login that was saved manually lives in a
    different profile within the same user-data directory.
    """
    directory = Path(user_data_dir).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    args = (
        [f"--profile-directory={profile_directory}"] if profile_directory else []
    )
    return playwright.chromium.launch_persistent_context(
        str(directory),
        headless=headless,
        proxy=_system_proxy(),
        args=args,
    )