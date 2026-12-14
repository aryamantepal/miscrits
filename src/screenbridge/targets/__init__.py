import os
from collections.abc import Callable

from . import miscrits


def default_window_name() -> str:
    return os.environ.get("SCREENBRIDGE_WINDOW") or miscrits.WINDOW_NAME


def guard_for(window_name: str) -> Callable | None:
    """The click guard for a known game, or None for any other window."""
    if window_name.lower() == miscrits.WINDOW_NAME.lower():
        from .miscrits.guard import PaidButtonGuard

        return PaidButtonGuard()
    return None
