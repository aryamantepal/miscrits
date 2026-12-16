"""Post synthetic mouse and keyboard events at the HID level, as a real device would.

HID-level events go to whichever app is frontmost and move the real cursor, so callers
must bring the target window to the front first (see window.bring_to_front).
"""

import time

import Quartz

from .errors import BridgeError
from .keys import Combo

Point = tuple[float, float]

_BUTTONS = {
    "left": (
        Quartz.kCGMouseButtonLeft,
        Quartz.kCGEventLeftMouseDown,
        Quartz.kCGEventLeftMouseUp,
        Quartz.kCGEventLeftMouseDragged,
    ),
    "right": (
        Quartz.kCGMouseButtonRight,
        Quartz.kCGEventRightMouseDown,
        Quartz.kCGEventRightMouseUp,
        Quartz.kCGEventRightMouseDragged,
    ),
}

# Games poll input once per frame; at 30-60 fps a press shorter than a frame can be missed.
_PRESS_S = 0.05
_SETTLE_S = 0.05


def _button(name: str) -> tuple[int, int, int, int]:
    if name not in _BUTTONS:
        raise BridgeError(f"unknown mouse button {name!r}; use left or right")
    return _BUTTONS[name]


last_point: Point | None = None  # where this process last put the cursor


def cursor() -> Point:
    at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return (at.x, at.y)


def _post_mouse(kind: int, point: Point, button: int, click_state: int = 0) -> None:
    global last_point
    last_point = point
    event = Quartz.CGEventCreateMouseEvent(None, kind, point, button)
    if click_state:
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, click_state)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def move(point: Point) -> None:
    _post_mouse(Quartz.kCGEventMouseMoved, point, Quartz.kCGMouseButtonLeft)
    time.sleep(_SETTLE_S)


def click(point: Point, button: str = "left", count: int = 1) -> None:
    btn, down, up, _ = _button(button)
    move(point)
    for n in range(1, count + 1):
        _post_mouse(down, point, btn, n)
        time.sleep(_PRESS_S)
        _post_mouse(up, point, btn, n)
        time.sleep(_SETTLE_S)


def drag(start: Point, end: Point, button: str = "left", duration_s: float = 0.3) -> None:
    btn, down, up, dragged = _button(button)
    steps = max(2, int(duration_s / 0.016))
    move(start)
    _post_mouse(down, start, btn, 1)
    time.sleep(_PRESS_S)
    for i in range(1, steps + 1):
        t = i / steps
        point = (start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t)
        _post_mouse(dragged, point, btn)
        time.sleep(duration_s / steps)
    _post_mouse(up, end, btn, 1)
    time.sleep(_SETTLE_S)


def scroll(point: Point, notches: int) -> None:
    """Turn the mouse wheel over point: positive notches scroll down, as when reading a list.

    One event per notch, a frame or two apart, so a game that polls once per frame sees
    each one. Wheel units are lines; a CGEvent's positive value scrolls up, hence the sign.
    """
    move(point)
    step = -1 if notches > 0 else 1
    for _ in range(abs(notches)):
        event = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 1, step)
        Quartz.CGEventSetLocation(event, point)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(_PRESS_S)
    time.sleep(_SETTLE_S)


def _post_key(keycode: int, is_down: bool, flags: int) -> None:
    event = Quartz.CGEventCreateKeyboardEvent(None, keycode, is_down)
    Quartz.CGEventSetFlags(event, flags)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def press(combo: Combo) -> None:
    """Press and release one combo, holding its modifier keys around it."""
    for code in combo.modifier_keycodes:
        _post_key(code, True, combo.flags)
    _post_key(combo.keycode, True, combo.flags)
    time.sleep(_PRESS_S)
    _post_key(combo.keycode, False, combo.flags)
    for code in reversed(combo.modifier_keycodes):
        _post_key(code, False, 0)
