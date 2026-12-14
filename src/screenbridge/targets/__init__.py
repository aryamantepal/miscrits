import os

from . import miscrits


def default_window_name() -> str:
    return os.environ.get("SCREENBRIDGE_WINDOW") or miscrits.WINDOW_NAME
