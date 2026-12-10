"""Registered Android applications and their measured workflows."""

from dataclasses import dataclass
from typing import Callable

from mobile_apps.damini.workflow import PACKAGE as DAMINI_PACKAGE
from mobile_apps.damini.workflow import run_workflow as run_damini
from mobile_apps.mausam.workflow import PACKAGE as MAUSAM_PACKAGE
from mobile_apps.mausam.workflow import run_workflow as run_mausam


@dataclass(frozen=True)
class MobileApp:
    name: str
    package: str
    workflow: Callable
    permissions: tuple[str, ...] = ()


MOBILE_APPS = {
    "damini": MobileApp(
        "damini", DAMINI_PACKAGE, run_damini,
        (
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.ACCESS_BACKGROUND_LOCATION",
            "android.permission.POST_NOTIFICATIONS",
        ),
    ),
    "mausam": MobileApp(
        "mausam", MAUSAM_PACKAGE, run_mausam,
        (
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.POST_NOTIFICATIONS",
        ),
    ),
}
