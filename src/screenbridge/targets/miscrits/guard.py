"""GAME-SPECIFIC: refuse any click that could spend currency in Miscrits.

Every click on the game window (MCP tool, CLI, agent) passes through PaidButtonGuard. It
reads the screen right before the click and refuses when the point is on a button that
shows a price ("TRAIN for 5", "EVOLVE NOW for 18", "Attempt for 10") or in a zone of
currency and shop buttons. It reads twice, a moment apart, and also refuses while the
text near the point is moving, so a sliding panel can't carry a paid button under the
cursor between the check and the click.
"""

import re
import time
from collections.abc import Callable
from io import BytesIO

import numpy as np
from PIL import Image

from ...capture import Capture
from ...errors import BridgeError
from ...ocr import Line, blocks, recognize

# "for 5", "for 18 ©", "Attempt for 10", and words that only appear on paid actions.
# No \b before "for": the OCR drops spaces ("TRAINNOW"), so a price can read "TRAINfor 5".
PRICE = re.compile(r"for\s*\d|\bbuy\b|purchase|\bunlock\b|\$\s*\d|platinum", re.IGNORECASE)

# A paid Confirm dialog puts the price in its question ("Add 1 extra stat points to
# Ancestrike for 1 Platinum?") and the Yes button 30+ px below it, outside BUTTON_MARGIN.
# While any price is on screen, these buttons are refused wherever they are; and so is
# anything under a priced question, except a way out.
# Competitive battles against other players are the user's own business: never start one
# (2026-12-16). The village has a "Battle Arena" sign, which the player walks past.
ARENA = re.compile(r"\barena\b|\bpvp\b|\branked\b|find\s*(a\s*)?(match|opponent|battle)|\bopponent\b.*\bsearch|matchmaking|challenge", re.IGNORECASE)
ARENA_PX = (150, 130)  # the sign stands this far from the door

AGREE = re.compile(r"^(yes|confirm|accept|buy|purchase|ok)!?$", re.IGNORECASE)
WAY_OUT = re.compile(r"^(no|cancel|close|x|back)$", re.IGNORECASE)
DIALOG_PX = (120, 100)  # how far a dialog reaches beside and below its question

# Zones as fractions of the window image (x0, y0, x1, y1), measured on the fullscreen
# 1354x850 screenshot: the currency counters with their + (buy) buttons, the Virtue bar's
# + button, and the shop button.
NO_CLICK_ZONES = {
    "currency and shop buttons (top right)": (0.53, 0.0, 0.79, 0.12),
    "Get Miscrits (shop)": (0.67, 0.89, 0.76, 0.95),
}
# The moon icon at the left end of the Virtue bar, x 725-750 and y 41-65. The user approved
# spending Virtue on healing (2026-12-14); it refills with time. The + that buys Virtue is
# 135 px to the right, at (885, 52), and stays refused.
VIRTUE_ICON = (0.5355, 0.0483, 0.5539, 0.0764)

# Zones that apply only while a panel is up, because elsewhere free buttons sit there
# (TRAIN NOW is at about 694, 180). A panel is up when any of its patterns matches a line.
# The Inventory shows the three currencies across its top, each with a green + (buy)
# button at about (583, 185), (728, 185) and (874, 185); OCR reads no text on a +.
PANEL_ZONES = {
    "the Inventory's currency + buttons": ([r"^inventory$", r"^(relics|potions|packs|others)$"], (0.34, 0.19, 0.67, 0.25)),
    # The Train panel's right column has icon-only buttons: gear (957, 190), star (957, 226),
    # then either a yellow up arrow (957, 264) that buys stat points for Platinum, with the
    # XP hexagon (owned XP Tokens) under it at 305, or, on low-level miscrits, the XP
    # hexagon itself at 264. The third slot is allowed only when it shows the hexagon.
    "the Train panel's gear and star": ([r"choose a miscrit", r"evolve\s*now"], (0.69, 0.2, 0.725, 0.29)),
    "the Train panel's up arrow (buys stat points)": ([r"choose a miscrit", r"evolve\s*now"], (0.69, 0.29, 0.725, 0.338)),
}
# Zones a click may still go to when the picture there shows a known free button.
FREE_ICON = {
    "the Train panel's up arrow (buys stat points)": lambda image: _xp_hexagon(image, 0.7068, 0.3106),
}

BUTTON_MARGIN = (30, 12)  # how far a button reaches past its text, in screenshot px
NEAR_PX = 90  # text this close to the point must not slide between the two reads
MOVE_TOLERANCE_PX = 4
SETTLE_S = 0.15


def _zones(lines: list[Line]) -> dict[str, tuple[float, float, float, float]]:
    texts = [ln.text.strip() for ln in lines]
    zones = dict(NO_CLICK_ZONES)
    for name, (patterns, zone) in PANEL_ZONES.items():
        if any(re.search(p, t, re.IGNORECASE) for p in patterns for t in texts):
            zones[name] = zone
    return zones


def _xp_hexagon(png: bytes, fx: float, fy: float) -> bool:
    """Is the icon centered at (fx, fy) of the window the XP hexagon: pale blue
    (150, 172, 205 on average) or green (137, 171, 127)? The paid up arrow is yellow with a
    dark arrow (129, 133, 94), and panel art behind an empty slot is neither."""
    with Image.open(BytesIO(png)) as im:
        im = im.convert("RGB")
        cx, cy, r = fx * im.width, fy * im.height, 8 * im.width / 1354
        box = im.crop((round(cx - r), round(cy - r), round(cx + r), round(cy + r)))
        red, green, blue = np.asarray(box, dtype=float).reshape(-1, 3).mean(axis=0)
    pale_blue = red > 110 and green > red + 10 and blue > green + 15
    xp_green = red > 100 and green > red + 20 and green > blue + 25
    return pale_blue or xp_green


VIEW = (1354, 850)  # the fullscreen view every zone was measured on
VIEW_SLACK = 0.02  # MacBook screens differ by under 1%; a title bar or a resized window by more


def _inside(zone: tuple[float, float, float, float], x: float, y: float, width: int, height: int) -> bool:
    x0, y0, x1, y1 = zone
    return x0 * width <= x <= x1 * width and y0 * height <= y <= y1 * height


def in_no_click_zone(x: float, y: float, width: int, height: int) -> bool:
    """Will check always refuse (x, y)? For callers that can leave the button alone."""
    return any(_inside(zone, x, y, width, height) for zone in NO_CLICK_ZONES.values())


def check(lines: list[Line], x: float, y: float, width: int, height: int, png: bytes | None = None) -> None:
    """Refuses (x, y) if it could spend currency. png, the screenshot the lines came from,
    lets a zone allow a free icon it recognizes; without it, every zone refuses."""
    if abs(width / height / (VIEW[0] / VIEW[1]) - 1) > VIEW_SLACK:
        raise BridgeError(
            f"Refused: the game view is {width}x{height}, not the shape of the {VIEW[0]}x{VIEW[1]} "
            "fullscreen view the no-click zones were measured on, so a paid button could be "
            "anywhere. Put the game in fullscreen."
        )
    for name, zone in _zones(lines).items():
        if _inside(zone, x, y, width, height) and not _inside(VIRTUE_ICON, x, y, width, height):
            if png is not None and name in FREE_ICON and FREE_ICON[name](png):
                continue
            raise BridgeError(
                f"Refused: ({x:.0f}, {y:.0f}) is in the no-click zone for {name}, "
                "which can spend currency."
            )
    for block in blocks(lines):
        if ARENA.search(block.text) and block.contains(x, y, *ARENA_PX):
            raise BridgeError(f"Refused: ({x:.0f}, {y:.0f}) is by {block.text!r}: competitive battles are off limits.")
    priced = [block for block in blocks(lines) if PRICE.search(block.text)]
    for block in priced:
        if block.contains(x, y, *BUTTON_MARGIN):
            raise BridgeError(
                f"Refused: ({x:.0f}, {y:.0f}) is on {block.text!r}, which costs currency."
            )
    if not priced:
        return
    under = [ln for ln in lines if ln.contains(x, y, *BUTTON_MARGIN)]
    if any(AGREE.match(ln.text.strip()) for ln in under):
        raise BridgeError(
            f"Refused: ({x:.0f}, {y:.0f}) agrees to something while {priced[0].text!r} shows a price."
        )
    if any(WAY_OUT.match(ln.text.strip()) for ln in under):
        return
    for block in priced:
        dx, dy = DIALOG_PX
        if "?" in block.text and block.x - dx <= x <= block.x + block.w + dx and 0 <= y - (block.y + block.h) <= dy:
            raise BridgeError(
                f"Refused: ({x:.0f}, {y:.0f}) is under the priced question {block.text!r}."
            )


def _near(lines: list[Line], x: float, y: float) -> list[Line]:
    return [ln for ln in lines if abs(ln.center[0] - x) <= NEAR_PX and abs(ln.center[1] - y) <= NEAR_PX]


def _same(a: Line, b: Line) -> bool:
    """The same text, spaces aside: the OCR reads one still button as TRAIN NOW and TRAINNOW by
    turns, which kept free training refused for 33 s (gemma-4, 2026-12-16)."""
    return "".join(a.text.split()) == "".join(b.text.split())


def _at(line: Line, lines: list[Line]) -> bool:
    """Is the same text in the same place in the other read?"""
    return any(
        _same(o, line) and abs(o.x - line.x) <= MOVE_TOLERANCE_PX and abs(o.y - line.y) <= MOVE_TOLERANCE_PX
        for o in lines
    )


def _moving(a: list[Line], b: list[Line], x: float, y: float) -> bool:
    """Is the screen near x,y sliding between the two reads? It is if text near the point
    shows up somewhere else, or if the text under the point itself changed, came or went.
    Text that only changes in place, like a Level Up card's stats counting up, or that fades
    in beside the button, doesn't count: those cards kept a free Continue refused for 13 s."""
    near_a, near_b = _near(a, x, y), _near(b, x, y)
    for line in near_a:
        if _at(line, near_b):
            continue
        if any(_same(o, line) for o in near_b) or line.contains(x, y, *BUTTON_MARGIN):
            return True
    return any(line.contains(x, y, *BUTTON_MARGIN) and not _at(line, near_a) for line in near_b)


class PaidButtonGuard:
    def __init__(
        self,
        read: Callable[[bytes], list[Line]] = recognize,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.read = read
        self.sleep = sleep

    def __call__(self, shoot: Callable[[], Capture], x: float, y: float) -> None:
        first = shoot()
        lines = self.read(first.png)
        check(lines, x, y, first.width, first.height, first.png)
        self.sleep(SETTLE_S)
        second = shoot()
        again = self.read(second.png)
        check(again, x, y, second.width, second.height, second.png)
        if _moving(lines, again, x, y):
            raise BridgeError(
                f"Refused: the screen around ({x:.0f}, {y:.0f}) is still moving. "
                "Take a new screenshot once it settles and try again."
            )
