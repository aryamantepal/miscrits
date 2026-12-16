"""The capture and input operations, shared by the MCP server and the CLI."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import events, permissions
from .capture import Capture, capture
from .control import HeldUp, Hold
from .errors import BridgeError
from .coords import image_scale, to_screen
from .keys import parse_sequence
from .window import MatchBy, Window, bring_to_front, find_window, require_on_top


MAX_WAIT_MS = 10_000
MAX_SCROLL = 20


def _check_ms(name: str, value: int) -> None:
    if not 0 <= value <= MAX_WAIT_MS:
        raise BridgeError(f"{name} must be between 0 and {MAX_WAIT_MS}, got {value}")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


# Called as guard(shoot, x, y) before a click or drag lands at x,y (screenshot pixels).
# shoot() captures the window; the guard raises BridgeError to stop the input.
Guard = Callable[[Callable[[], Capture], float, float], None]


class Bridge:
    def __init__(self, window_name: str, by: MatchBy = "app", guard: Guard | None = None):
        self.window_name = window_name
        self.by: MatchBy = by
        self.guard = guard
        self.hold: Hold | None = None  # set while the bot plays: see control.py

    def _guard(self, window: Window, *points: tuple[float, float]) -> None:
        if self.guard is None:
            return
        permissions.require_screen_recording()
        for x, y in points:
            self.guard(lambda: capture(window), x, y)

    def window(self, activate: bool = True) -> Window:
        return find_window(self.window_name, self.by, activate)

    def screenshot(self) -> Capture:
        permissions.require_screen_recording()
        if self.hold:
            self.hold.wait()
        return capture(self.window())

    def _prepare(self) -> Window:
        permissions.require_accessibility()
        if self.hold and self.hold.wait():
            raise HeldUp("somebody paused the bot or used the mouse, so this input was dropped")
        return self.window()

    def _record(self, action: str, window: Window, **fields: Any) -> dict[str, Any]:
        return {
            "action": action,
            **fields,
            "window": window.as_dict(),
            "image_px_per_point": round(image_scale(window.bounds.width, window.bounds.height), 4),
            "timestamp": _now(),
        }

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> dict[str, Any]:
        if count not in (1, 2, 3):
            raise BridgeError(f"count must be 1, 2 or 3, got {count}")
        window = self._prepare()
        point = to_screen(x, y, window.bounds)
        bring_to_front(window)
        self._guard(window, (x, y))
        require_on_top(window, point)
        events.click(point, button, count)
        return self._record(
            "click", window, x=x, y=y, button=button, count=count, screen_point=point
        )

    def move(self, x: float, y: float) -> dict[str, Any]:
        window = self._prepare()
        point = to_screen(x, y, window.bounds)
        bring_to_front(window)
        require_on_top(window, point)
        events.move(point)
        return self._record("move", window, x=x, y=y, screen_point=point)

    def scroll(self, x: float, y: float, notches: int) -> dict[str, Any]:
        """Scroll the wheel over x,y. Unguarded: scrolling shows things, it can't buy them."""
        if notches == 0 or abs(notches) > MAX_SCROLL:
            raise BridgeError(f"notches must be between -{MAX_SCROLL} and {MAX_SCROLL} and not 0, got {notches}")
        window = self._prepare()
        point = to_screen(x, y, window.bounds)
        bring_to_front(window)
        require_on_top(window, point)
        events.scroll(point, notches)
        return self._record("scroll", window, x=x, y=y, notches=notches, screen_point=point)

    def drag(
        self, x1: float, y1: float, x2: float, y2: float, button: str = "left", duration_ms: int = 300
    ) -> dict[str, Any]:
        _check_ms("duration_ms", duration_ms)
        window = self._prepare()
        start = to_screen(x1, y1, window.bounds)
        end = to_screen(x2, y2, window.bounds)
        bring_to_front(window)
        self._guard(window, (x1, y1), (x2, y2))
        require_on_top(window, start)
        require_on_top(window, end)
        events.drag(start, end, button, duration_ms / 1000)
        return self._record(
            "drag", window, start=[x1, y1], end=[x2, y2], button=button,
            duration_ms=duration_ms, screen_start=start, screen_end=end,
        )  # fmt: skip

    def key(self, keys: list[str], interval_ms: int = 80) -> dict[str, Any]:
        combos = parse_sequence(keys)
        _check_ms("interval_ms", interval_ms)
        window = self._prepare()
        bring_to_front(window)
        for i, combo in enumerate(combos):
            if i:
                time.sleep(interval_ms / 1000)
            events.press(combo)
        return self._record("key", window, keys=keys, interval_ms=interval_ms)
