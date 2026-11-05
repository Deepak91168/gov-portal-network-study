"""Register a portal once; controlled networking does not depend on its steps."""
from dataclasses import dataclass
from typing import Callable, Optional

from portals.agmarknet.flows.main import run_price_lookup
from portals.agmarknet.portal import AgmarknetPortal
from portals.diksha.flows.main import run_textbook_search
from portals.diksha.portal import DikshaPortal
from portals.janaushadhi.flows.main import run_kendra_lookup
from portals.janaushadhi.portal import JanaushadhiPortal
from portals.jjm_citizen_corner.flows.main import run_village_lookup
from portals.jjm_citizen_corner.portal import JjmCitizenCornerPortal
from portals.my_gov_schemes.flows.main import run_scheme_discovery
from portals.my_gov_schemes.portal import MyGovSchemePortal
from portals.pmfby.flows.main import run_premium_calculation
from portals.pmfby.portal import PmfbyPortal


@dataclass(frozen=True)
class Portal:
    url: str
    flow: Callable
    profile: str
    headless: bool = True
    engine: str = "firefox"
    # Chromium-only: on-disk user data dir holding a saved login session.
    persistent_profile: Optional[str] = None
    # Chromium-only: Chrome profile name within persistent_profile (e.g.
    # "Profile 1"); Chromium opens "Default" when this is left unset.
    profile_directory: Optional[str] = None


PORTALS = {
    "myscheme": Portal(
        MyGovSchemePortal.base_url, run_scheme_discovery, "config/profiles/user1.yaml",
    ),
    "agmarknet": Portal(
        AgmarknetPortal.base_url,
        run_price_lookup,
        "config/profiles/agmarknet.yaml",
    ),
    "jjm_citizen_corner": Portal(
        JjmCitizenCornerPortal.base_url,
        run_village_lookup,
        "config/profiles/jjm_citizen_corner.yaml",
    ),
    "pmfby": Portal(
        PmfbyPortal.base_url,
        run_premium_calculation,
        "config/profiles/pmfby.yaml",
    ),
    "janaushadhi": Portal(
        JanaushadhiPortal.base_url,
        run_kendra_lookup,
        "config/profiles/janaushadhi.yaml",
    ),
    "diksha": Portal(
        DikshaPortal.base_url,
        run_textbook_search,
        "config/profiles/diksha.yaml",
        headless=False,
        engine="chromium",
        persistent_profile="~/.playwright_profiles/diksha_chromium",
    ),
}
