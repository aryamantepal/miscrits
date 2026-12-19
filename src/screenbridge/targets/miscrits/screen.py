"""GAME-SPECIFIC: read a Miscrits screenshot from its text (see ocr.py).

classify() names the screen; the helpers find the buttons and numbers the agent needs.
Regions are fractions of the window image, measured on the fullscreen 1354x850 capture.
"""

import re
from dataclasses import dataclass, field

from ...ocr import Line

# The close (X) button of the Train panel once it has slid into place.
TRAIN_PANEL_CLOSE = (0.7363, 0.1788)
# The X of the Daily Rewards popup.
DAILY_REWARDS_CLOSE = (0.7275, 0.2475)
# Where the camera keeps the player in the overworld.
PLAYER = (0.51, 0.45)
# The Questboard (story quests): its icon in the left bar, and the open book's X.
QUESTBOARD = (0.0369, 0.4588)
QUESTBOARD_CLOSE = (0.5598, 0.2741)

_STATES = [
    # (state, every pattern must match some line)
    ("disconnected", [r"disconnected|connect again"]),
    ("level_up", [r"is now level|^level up!?$"]),
    ("captured", [r"^captured!?$", r"^keep$"]),
    ("capture_used", [r"already used|attempt for"]),
    ("quest", [r"quest completed"]),
    # The player's own rank, over the overworld after a training or a win.
    ("rank_up", [r"^rank up!?$", r"^okay$"]),
    ("win", [r"^you win!?$"]),
    # Whole lines only: quest text like "Defeat the Magicite Novice" isn't a lost battle.
    ("lose", [r"^(you lose|you lost|defeat|defeated)!?$"]),
    ("new_ability", [r"^new abilities!?$|has learned \d+ new"]),
    ("chapter_complete", [r"rewards have been added"]),
    # The map icon's list of what spawns in this area today: a popup over the overworld.
    ("spawn_list", [r"can be found today"]),
    # Opens by itself over the overworld when the day changes. Its X has no text.
    ("daily_rewards", [r"^daily rewards$", r"collect rewards"]),
    ("questboard", [r"story quest"]),
    ("healer", [r"^miscrit healer$"]),  # his dialog, in the chapel
    ("team_panel", [r"change the order of your party"]),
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
        # The OCR drops spaces now and then ("It's yourturn!"), so every space is optional.
        loose = [p.replace(" ", r"\s*") for p in patterns]
        if all(any(re.search(p, t, re.IGNORECASE) for t in texts) for p in loose):
            return Screen(state, lines, width, height)
    if len(lines) < 3 or any(re.search(r"creatures|miscrits®", t, re.IGNORECASE) for t in texts):
        return Screen("loading", lines, width, height)
    return Screen("unknown", lines, width, height)


_HP = r"(\d+)\s*/\s*(\d+)\W*$"  # the OCR adds stray dots: "21/92."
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


def nothing_to_train(screen: Screen) -> bool:
    """The win summary shows the XP gains and no READY TO TRAIN. The gains appear last: before
    them, the bars still show the old XP and no READY, so that frame says nothing."""
    return bool(screen.find(r"^\+\s*\d+\s*xp")) and not screen.find(r"ready")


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
    # The OCR drops spaces ("READY TOTRAIN") and cuts the end off ("READY TO TR"). The
    # name starts about 30 px left of READY; the left menu's "Daily Quests" can sit at the
    # same height further left, so only the list's own column counts.
    for ready in screen.find_all(r"^ready\s*to\s*tr"):
        above = [
            ln for ln in screen.lines
            if 5 <= ready.y - ln.y <= 40 and ready.x - 80 <= ln.x < ready.x and re.match(_NAME, ln.text.strip())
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


def chapter_claimable(screen: Screen) -> bool:
    """A finished chapter says "Chapter complete! Claim your rewards"; an open one says
    "Complete all 6 steps in this chapter to earn:". The Claim button shows in both."""
    return screen.find(r"claim your rewards|claim to begin") is not None


def chapter_title(screen: Screen) -> str | None:
    head = screen.find(r"story quest")
    above = [ln for ln in screen.lines if 20 <= head.y - ln.y <= 70] if head else []
    return max(above, key=lambda ln: ln.h).text.strip() if above else None


def captured_rating(screen: Screen) -> str | None:
    rating = screen.find(r"^rating")
    if rating is None:
        return None
    m = re.search(r"rating\s*:?\s*([A-F][+-]?|S[+-]?)", rating.text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def level_up(screen: Screen) -> tuple[str, str] | None:
    """(name, what follows "level") from "Stalkra is now level 5!". The tail is raw: the OCR
    has read "5!" as "S!", "32!" as "321", "4!" as "49" and "7!" as "7.". read_level() sorts
    it out."""
    for ln in screen.find_all(r"is now level"):
        m = re.match(r"^(.+?) is now level (\S+)$", ln.text.strip())
        if m:
            return m.group(1), m.group(2)
    return None


def evolved(screen: Screen) -> str | None:
    """The old name from "Defilio has Evolved!". The card doesn't say the new one."""
    for ln in screen.find_all(r"has evolved"):
        m = re.match(r"^(.+?) has evolved", ln.text.strip(), re.IGNORECASE)
        if m:
            return m.group(1)
    return None


_DIGITS = str.maketrans({"S": "5", "s": "5", "O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "B": "8"})


def read_level(raw: str, before: int | None) -> int | None:
    """The new level from a Level Up card's tail, or None when unsure.

    - "N!" is sure.
    - The OCR reads the "!" as "1" or "9" ("2!" as "21", "4!" as "49", "32!" as "321"), so
      two or more digits ending in one of those lose it, unless the whole number is the old
      level + 1.
    - A bare one-digit number with the old level unknown is taken as read: a new miscrit's
      first level-up ("Warrian is now level 2", the "!" lost).
    - Anything else ("7.", a bare "2" for a known level 6) must be the old level + 1. That
      also rejects the card's exit frames, which misread ("7." became "2.").

    before is a hint, not proof: duplicates share a name (a level 1 and a level 7 Stalkra).
    """
    mark = raw[-1] if raw and raw[-1] in "!.|," else ""
    digits = raw.rstrip("!.|,").translate(_DIGITS)
    if not digits.isdigit():
        return None
    if mark == "!":
        return int(digits)
    if before is not None and int(digits) == before + 1:
        return before + 1
    if not mark and len(digits) >= 2 and digits[-1] in "19":
        return int(digits[:-1])
    if not mark and len(digits) == 1 and before is None:
        return int(digits)
    return None


def quest_text(screen: Screen) -> str | None:
    """The quest named on a "Daily Quest Completed" popup, its wrapped lines joined."""
    head = screen.find(r"quest completed")
    if head is None:
        return None
    # Daily popups put the task under the heading; story ones put a title to its right.
    body = [
        ln for ln in screen.lines
        if 10 <= ln.y - head.y <= 90 and -60 <= ln.x - head.x <= 300
        and not re.search(r"complete!?$|^okay$|^\d+$", ln.text, re.I)
    ]  # fmt: skip
    return " ".join(ln.text.strip() for ln in sorted(body, key=lambda ln: ln.y)) or None


# The Train panel's list: the team's 4 rows stay put, and the bench below them (sorted by
# level, highest first) pages 6 rows at a time with these arrow buttons. The mouse wheel
# and dragging do nothing there. The bench ends in "Capture more Miscrits!" filler rows.
LIST_DOWN = (0.2245, 0.7765)
LIST_UP = (0.2245, 0.4824)
_LIST = (0.28, 0.2, 0.42, 0.8)
TEAM_SIZE = 4
_NOT_NAMES = ("xp", "filters", "ready", "choose", "my miscrits")


# The level cap shows "MAX LEVEL" where the XP was. The OCR also reads it as MAXLEVEL,
# MAXILEVEL, "MAX LEVEL-" and "MAX LEVELT", which all look like miscrit names.
MAX_LEVEL_TEXT = re.compile(r"^\W*MAX.{0,2}LEVEL", re.I)


@dataclass
class Row:
    name: str | None  # None for an empty team slot ("Capture more Miscrits!")
    level: int | None
    team: bool  # the first TEAM_SIZE rows, on every page
    line: Line


def collection_rows(screen: Screen) -> list[Row]:
    """The rows of the Train panel's list (the player's miscrits), top to bottom."""
    slots: list[tuple[Line, str | None]] = []
    for ln in screen.find_all(r".", _LIST):
        text = ln.text.strip()
        low = text.lower()
        if low.startswith("capture more"):
            slots.append((ln, None))
        elif re.match(_NAME, text) and not low.startswith(_NOT_NAMES) and not MAX_LEVEL_TEXT.match(text):
            slots.append((ln, text))
    slots.sort(key=lambda slot: slot[0].y)
    return [
        Row(name, _level_near(screen, ln), i < TEAM_SIZE, ln)
        for i, (ln, name) in enumerate(slots)
    ]


def bench_page(rows: list[Row]) -> tuple:
    """What the bench shows right now, to tell one page from the next."""
    return tuple((r.name, r.level) for r in rows[TEAM_SIZE:])


def list_ended(rows: list[Row]) -> bool:
    """The bench's filler rows show up only on its last page."""
    return any(r.name is None for r in rows[TEAM_SIZE:])


def _level_near(screen: Screen, name: Line) -> int | None:
    """The level badge sits on the portrait's corner, just left of and below the name."""
    for ln in screen.lines:
        if re.fullmatch(r"\d{1,3}", ln.text.strip()) and name.x - 30 <= ln.center[0] <= name.x + 2:
            if 12 <= ln.y - name.y <= 40:
                return int(ln.text)
    return None
