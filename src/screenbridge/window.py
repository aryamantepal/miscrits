"""Find a window by name and bring its app to the front."""

import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import AppKit
import HIServices
import Quartz

from .coords import Bounds
from .errors import BridgeError

MIN_SIDE_PT = 100  # ignore tooltips, menus and other small helper windows


@dataclass(frozen=True)
class Window:
    window_id: int
    pid: int
    owner: str
    title: str
    bounds: Bounds

    def as_dict(self) -> dict[str, Any]:
        return {
            "window_id": self.window_id,
            "pid": self.pid,
            "owner": self.owner,
            "title": self.title,
            "bounds_pt": self.bounds.as_dict(),
        }


def pick_window(infos: Iterable[Mapping[str, Any]], name: str) -> Window | None:
    """Pick the largest normal window whose owner app or title equals `name`.

    Matching is exact (case-insensitive) so a browser tab titled "Miscrits wiki"
    never wins. Window titles are only visible with Screen Recording permission;
    owner names are always visible.
    """
    wanted = name.casefold()
    best: Window | None = None
    for info in infos:
        if info.get("kCGWindowLayer", 0) != 0:
            continue
        owner = str(info.get("kCGWindowOwnerName") or "")
        title = str(info.get("kCGWindowName") or "")
        if wanted not in (owner.casefold(), title.casefold()):
            continue
        raw = info.get("kCGWindowBounds") or {}
        bounds = Bounds(
            float(raw.get("X", 0)),
            float(raw.get("Y", 0)),
            float(raw.get("Width", 0)),
            float(raw.get("Height", 0)),
        )
        if bounds.width < MIN_SIDE_PT or bounds.height < MIN_SIDE_PT:
            continue
        candidate = Window(
            window_id=int(info["kCGWindowNumber"]),
            pid=int(info["kCGWindowOwnerPID"]),
            owner=owner,
            title=title,
            bounds=bounds,
        )
        if best is None or _area(candidate) > _area(best):
            best = candidate
    return best


def _area(window: Window) -> float:
    return window.bounds.width * window.bounds.height


def on_screen_windows() -> list[Mapping[str, Any]]:
    options = (
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    )
    return list(Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or [])


def find_window(name: str) -> Window:
    window = pick_window(on_screen_windows(), name)
    if window is not None:
        return window
    running = [
        app
        for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
        if (app.localizedName() or "").casefold() == name.casefold()
    ]
    if running:
        pid = running[0].processIdentifier()
        raise BridgeError(
            f"{name} is running (pid {pid}) but has no window on screen. "
            "It may be minimized, hidden, or on another Space."
        )
    raise BridgeError(f"No window named {name!r} is on screen and no app named {name!r} is running.")


def focused_pid() -> int | None:
    """The pid of the app that has keyboard focus, read through Accessibility.

    NSWorkspace.frontmostApplication is only refreshed by a run loop, which a CLI or
    stdio server does not run, so it can report a stale app.
    """
    system = HIServices.AXUIElementCreateSystemWide()
    err, app = HIServices.AXUIElementCopyAttributeValue(system, "AXFocusedApplication", None)
    if err != 0 or app is None:
        return None
    err, pid = HIServices.AXUIElementGetPid(app, None)
    return pid if err == 0 else None


def bring_to_front(window: Window, timeout_s: float = 1.5) -> None:
    """Make the window's app frontmost so input lands in it. Raises if it will not come."""
    if focused_pid() == window.pid:
        return
    app = HIServices.AXUIElementCreateApplication(window.pid)
    HIServices.AXUIElementSetAttributeValue(app, "AXFrontmost", True)
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(window.pid)
    if running is not None:
        running.activateWithOptions_(AppKit.NSApplicationActivateAllWindows)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if focused_pid() == window.pid:
            time.sleep(0.15)  # let the window server finish ordering the window in
            return
        time.sleep(0.05)
    raise BridgeError(
        f"Could not bring {window.owner} (pid {window.pid}) to the front, so input was not sent."
    )
