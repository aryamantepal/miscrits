"""GAME-SPECIFIC: read a Miscrits screenshot from its text (see ocr.py).

classify() names the screen; the helpers find the buttons and numbers the agent needs.
Regions are fractions of the window image, measured on the fullscreen 1354x850 capture.
"""

import re
from dataclasses import dataclass, field

from ...ocr import Line

# The close (X) button of the Train panel once it has slid into place.
TRAIN_PANEL_CLOSE = (0.7363, 0.1788)
# Where the camera keeps the player in the overworld.
PLAYER = (0.51, 0.45)

_STATES = [
    # (state, every pattern must match some line)
    ("disconnected", [r"disconnected|connect again"]),
    ("level_up", [r"is now level|^level up!?$"]),
    ("captured", [r"^captured!?$", r"^keep$"]),
    ("capture_used", [r"already used|attempt for"]),
    ("quest", [r"quest completed"]),
    ("win", [r"^you win!?$"]),
    ("lose", [r"you lose|you lost|defeat"]),
    ("new_ability", [r"new abilit|has learned \d+ new"]),
    ("train_panel", [r"choose a miscrit to train"]),
    ("battle_turn", [r"it'?s your turn", r"^abilities$"]),
    ("battle", [r"^abilities$", r"^[il]tems$"]),
    ("overworld", [r"questboard|campaign|global boss|get miscrits"]),
]


@dataclass
class Screen:
    state: str
    lines: list[Line]
    width: int
    height: int
    notes: dict = field(default_factory=dict)

    def find(self, pattern: str, region: tuple[float, float, float, float] | None = None) -> Line | None:
        found = self.find_all(pattern, region)
        return found[0] if found else None

    def find_all(self, pattern: str, region: tuple[float, float, float, float] | None = None) -> list[Line]:
        rx = re.compile(pattern, re.IGNORECASE)
        out = []
        for line in self.lines:
            if not rx.search(line.text.strip()):
                continue
            if region is not None:
                cx, cy = line.center
                x0, y0, x1, y1 = region
                if not (x0 * self.width <= cx <= x1 * self.width and y0 * self.height <= cy <= y1 * self.height):
                    continue
            out.append(line)
        return out

    def at(self, fx: float, fy: float) -> tuple[float, float]:
        return (fx * self.width, fy * self.height)


def classify(lines: list[Line], width: int, height: int) -> Screen:
    texts = [ln.text.strip() for ln in lines]
    for state, patterns in _STATES:
        if all(any(re.search(p, t, re.IGNORECASE) for t in texts) for p in patterns):
            return Screen(state, lines, width, height)
    if len(lines) < 3 or any(re.search(r"creatures|miscrits®", t, re.IGNORECASE) for t in texts):
        return Screen("loading", lines, width, height)
    return Screen("unknown", lines, width, height)


_HP = r"(\d+)\s*/\s*(\d+)\s*$"
_NAME = r"^[A-Za-z][A-Za-z .'-]{2,}$"


def _hp(screen: Screen, region) -> tuple[int, int] | None:
    found = sorted(screen.find_all(_HP, region), key=lambda ln: ln.y)
    if not found:
        return None
    m = re.search(_HP, found[0].text)
    return (int(m.group(1)), int(m.group(2)))


def battle(screen: Screen) -> dict:
    """The facts a battle decision needs: names, HP, capture chance, ability buttons."""
    skip = {"abilities", "items", "ltems", "xp"}
    enemy = [ln for ln in screen.find_all(_NAME, (0.6, 0.0, 1.0, 0.08)) if ln.text.lower() not in skip]
    mine = [ln for ln in screen.find_all(_NAME, (0.2, 0.0, 0.45, 0.08)) if ln.text.lower() not in skip]
    capture = screen.find(r"^capture!?$", (0.35, 0.0, 0.65, 0.2))
    chance = None
    if capture is not None:
        for ln in screen.find_all(r"(\d+)\s*%", (0.35, 0.0, 0.65, 0.25)):
            if 0 <= ln.y - capture.y <= 50 and "chance" not in ln.text.lower():
                chance = int(re.search(r"(\d+)\s*%", ln.text).group(1))
                break
    abilities = [
        ln for ln in screen.find_all(r"^[A-Z][A-Z '-]{2,}$", (0.2, 0.9, 0.8, 1.0))
        if ln.text.lower() not in skip
    ]  # fmt: skip
    return {
        "enemy": enemy[0].text if enemy else None,
        "enemy_hp": _hp(screen, (0.7, 0.0, 1.0, 0.1)),
        "mine": mine[0].text if mine else None,
        "my_hp": _hp(screen, (0.25, 0.04, 0.4, 0.08)),
        "capture": capture,
        "capture_chance": chance,
        "abilities": sorted(abilities, key=lambda ln: ln.x),
    }


def summary_name_lines(screen: Screen) -> list[Line]:
    """The player's in-game name on the win summary, so logs can leave it out."""
    head = screen.find(r"^summary:?$")
    if head is None:
        return []
    return [
        ln for ln in screen.lines
        if 15 <= ln.y - head.y <= 70 and ln.center[0] < screen.width / 2 and not re.search(r"xp|\d", ln.text, re.I)
    ]  # fmt: skip


def ready_rows(screen: Screen) -> list[Line]:
    """Name lines of Train-panel rows that say READY TO TRAIN."""
    rows = []
    for ready in screen.find_all(r"ready to train"):
        above = [
            ln for ln in screen.lines
            if 5 <= ready.y - ln.y <= 40 and ln.x < ready.x and re.match(_NAME, ln.text.strip())
            and ln.text.strip().lower() != "xp"
        ]  # fmt: skip
        if above:
            rows.append(max(above, key=lambda ln: ln.y))
    return rows


def captured_name(screen: Screen) -> str | None:
    rating = screen.find(r"^rating")
    if rating is None:
        return None
    above = [ln for ln in screen.lines if 5 <= rating.y - ln.y <= 45 and re.match(_NAME, ln.text.strip())]
    return max(above, key=lambda ln: ln.y).text.strip() if above else None


def owned_names(screen: Screen) -> list[str]:
    """Miscrit names in the Train panel's list column (the team and part of the collection)."""
    names = []
    for ln in screen.find_all(_NAME, (0.28, 0.2, 0.4, 0.8)):
        text = ln.text.strip()
        if text.lower() not in {"xp", "filters", "ready to train"} and not text.lower().startswith(("capture", "choose")):
            names.append(text)
    return names
