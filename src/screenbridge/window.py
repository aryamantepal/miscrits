"""Find a window by name and bring its app to the front."""

import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import AppKit
import HIServices
import Quartz

from .coords import Bounds
from .errors import BridgeError

MIN_SIDE_PT = 100  # ignore tooltips, menus and other small helper windows
SWITCH_SETTLE_S = 0.8

MatchBy = Literal["app", "title"]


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


def pick_window(
    infos: Iterable[Mapping[str, Any]], name: str, by: MatchBy = "app"
) -> Window | None:
    """Pick the largest normal window whose app name (or, with by="title", title) is `name`.

    Matching is exact and case-insensitive. It is by app name by default because titles
    collide: a terminal tab named after the project ("miscrits") once won over the game.
    """
    wanted = name.casefold()
    best: Window | None = None
    for info in infos:
        if info.get("kCGWindowLayer", 0) != 0:
            continue
        owner = str(info.get("kCGWindowOwnerName") or "")
        title = str(info.get("kCGWindowName") or "")
        if (owner if by == "app" else title).casefold() != wanted:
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


def running_app(name: str) -> Any | None:
    for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications():
        if (app.localizedName() or "").casefold() == name.casefold():
            return app
    return None


def find_window(
    name: str, by: MatchBy = "app", activate: bool = True, timeout_s: float = 8.0
) -> Window:
    """Find the window on screen. If its app runs but the window is not on screen (most
    often a fullscreen game in another Space), bring the app forward first: macOS cannot
    capture or click a window in a Space that is not showing."""
    window = pick_window(on_screen_windows(), name, by)
    if window is not None:
        return window
    app = running_app(name) if by == "app" else None
    if app is None:
        kind = "app" if by == "app" else "window title"
        raise BridgeError(f"No {kind} named {name!r} is on screen or running.")
    pid = int(app.processIdentifier())
    if not activate:
        raise BridgeError(f"{name} is running (pid {pid}) but its window is not on screen.")
    activate_app(pid)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        window = pick_window(on_screen_windows(), name, by)
        if window is not None:
            time.sleep(SWITCH_SETTLE_S)
            return window
        time.sleep(0.1)
    front = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    front_name = front.localizedName() if front else "another app"
    raise BridgeError(
        f"{name} is running (pid {pid}) but its window did not come on screen after "
        f"activating it for {timeout_s:g}s. It may be minimized or hidden, or macOS kept "
        f"{front_name} in front (it can refuse a background switch): click the game once, "
        "then try again."
    )


# Every Accessibility call waits on the app that answers it. Without a timeout a busy or
# reconnecting game blocks the call indefinitely, as happened in the controls run.
AX_TIMEOUT_S = 2.0


def _ax_system() -> Any:
    element = HIServices.AXUIElementCreateSystemWide()
    HIServices.AXUIElementSetMessagingTimeout(element, AX_TIMEOUT_S)
    return element


def _ax_app(pid: int) -> Any:
    element = HIServices.AXUIElementCreateApplication(pid)
    HIServices.AXUIElementSetMessagingTimeout(element, AX_TIMEOUT_S)
    return element


def is_frontmost(pid: int) -> bool:
    """Ask the app itself through Accessibility whether it is the active app.

    Not NSWorkspace.frontmostApplication: it is only refreshed by a run loop, which a
    CLI or stdio server does not run. Not the system-wide AXFocusedApplication either:
    with Miscrits in front it failed or hung while the app's own AXFrontmost answered
    in about 0.1 s.
    """
    err, value = HIServices.AXUIElementCopyAttributeValue(_ax_app(pid), "AXFrontmost", None)
    return err == 0 and bool(value)


def pid_at(point: tuple[float, float]) -> int | None:
    """The pid of the app whose UI is topmost at a global point, by Accessibility hit-test."""
    err, element = HIServices.AXUIElementCopyElementAtPosition(
        _ax_system(), point[0], point[1], None
    )
    if err != 0 or element is None:
        return None
    err, pid = HIServices.AXUIElementGetPid(element, None)
    return pid if err == 0 else None


def require_on_top(window: Window, point: tuple[float, float]) -> None:
    """Refuse input unless the window's app is what a real click at `point` would hit.

    Capture works on covered windows and keys go to the focused app, so without this
    check a click can land in whatever sits on top, such as another app's window or an
    overlay. (It checks the app, not the window: it cannot tell two of the app's
    windows apart.)
    """
    owner = pid_at(point)
    if owner == window.pid:
        return
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(owner or -1)
    who = f"{app.localizedName()} (pid {owner})" if app else "nothing Accessibility can identify"
    raise BridgeError(
        f"At screen point ({point[0]:.0f}, {point[1]:.0f}) the topmost app is {who}, "
        f"not {window.owner} (pid {window.pid}), so the input was not sent."
    )


def activate_app(pid: int) -> None:
    HIServices.AXUIElementSetAttributeValue(_ax_app(pid), "AXFrontmost", True)
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if running is not None:
        running.activateWithOptions_(AppKit.NSApplicationActivateAllWindows)


def bring_to_front(window: Window, timeout_s: float = 4.0) -> None:
    """Make the window's app frontmost so input lands in it. Raises if it will not come."""
    if is_frontmost(window.pid):
        return
    activate_app(window.pid)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if is_frontmost(window.pid):
            # Focus moves before the window is ordered in, and a switch into or out of a
            # fullscreen Space animates for about half a second. Clicks sent during that
            # are dropped (seen in scripts/selftest.py), keys are not.
            time.sleep(SWITCH_SETTLE_S)
            return
        time.sleep(0.05)
    raise BridgeError(
        f"Could not bring {window.owner} (pid {window.pid}) to the front, so input was not sent."
    )
