"""Runtime timing overrides that leave the established defaults unchanged."""

import os


DEFAULT_HOMEPAGE_TIMEOUT_MS = 240_000
HOMEPAGE_TIMEOUT_ENV = "PORTAL_HOMEPAGE_TIMEOUT_MS"


def homepage_timeout_ms() -> int:
    value = os.environ.get(HOMEPAGE_TIMEOUT_ENV)
    if value is None:
        return DEFAULT_HOMEPAGE_TIMEOUT_MS
    timeout = int(value)
    if timeout <= 0:
        raise ValueError(f"{HOMEPAGE_TIMEOUT_ENV} must be positive")
    return timeout
