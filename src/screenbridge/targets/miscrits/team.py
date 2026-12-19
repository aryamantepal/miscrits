"""GAME-SPECIFIC: team rotation, so the whole collection levels up, not just four miscrits.

Every team member gets the same XP from a battle, fought or not, and only slot 1 fights.
So slot 1 keeps the strongest miscrit, and slots 2-4 go to the lowest levels. When one of
them trains up past the bench, the lowest bench miscrit takes its place.

The swap itself, as found by the miscrits-player session (2026-12-14 15:55 UTC):
My Miscrits (top bar) opens "Click and Drag to Change the Order of Your Party". A bench
card dragged slowly (1.5 s; 300-700 ms does nothing) onto a team portrait replaces that
slot, and Save (green, bottom right) keeps the change and closes the panel. The bench is
sorted by level, highest first, 12 cards a page, with ▶/◀ to page it.

What not to level (the user, 2026-12-14): a spare copy of a species owned at a higher
level, or a lower form of a line whose later form is owned (Dark Quirk, with a Dark
Subterhuge owned). The game shows no evolution lines, so those come in as skip names.
"""

import difflib
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PIL import Image

from ...ocr import Line
from .evolutions import DUAL, LINES, VARIANTS
from .screen import MAX_LEVEL_TEXT

MARGIN = 2  # swap only for a bench miscrit at least this many levels below a team member
LEVEL_CAP = 35  # the game shows "MAX LEVEL" here, and the miscrit earns no more XP
MAX_LEVEL = 60  # a reading above this has a stray digit on its end
DRAG_MS = 1500


# Settled layout of the panel, as fractions of the 1354x850 screen.
TEAM_DROP = [(0.3131, 0.341), (0.4387, 0.341), (0.5628, 0.341), (0.6869, 0.341)]  # portraits
BENCH_NEXT = (0.7703, 0.6412)  # ▶; greyed out on the last page
CLOSE = (0.7541, 0.2024)
OPEN = (0.4055, 0.0365)  # "My Miscrits" in the overworld's top bar
_TEAM_NAMES = (0.39, 0.415)  # the band the team's names sit in
_BENCH_ROWS = (0.522, 0.614, 0.708)  # bench name rows, ±_ROW
_ROW = 0.012
_NAME = r"^[A-Za-z][A-Za-z .'-]{2,}$"
_NOT_NAMES = {"xp", "filters", "manage", "my teams", "save", "my miscrits", "replace", "ace"}


@dataclass
class Card:
    name: str
    level: int | None
    x: float  # where to grab it, or drop onto it, in screenshot pixels
    y: float
    options: frozenset[int] = frozenset()  # team cards: every level this read can mean
    maxed: bool = False  # at LEVEL_CAP
    rating: str | None = None  # "S+", "A", ...; None if unread


# The rating is a letter on the portrait's bottom left corner, too small for the OCR. Each
# letter has its own colour, and a "+" sits to its lower right, over the card's pale ground.
# Measured on 2026-12-15 at 1356x848; D and F haven't been seen, so they read as None.
_GRADES = {"S": (204, 82, 32), "A": (230, 66, 54), "B": (80, 178, 64), "C": (205, 105, 232)}
# Where names start in the four team and bench columns. The OCR can be 4 px off, which is
# enough to take the foot of an A for a "+".
_NAME_COLUMNS = {"team": (400, 568, 736, 904), "bench": (408, 571, 734, 897)}
_GRADE_TOL, _LETTER_PX, _PLUS_PX = 48, 14, 2
BEST_FIRST = ("S+", "S", "A+", "A", "B+", "B", "C+", "C")


def read_rating(im: Image.Image, name: Line) -> str | None:
    """The rating on a My Miscrits card, from the screenshot and the card's name line."""
    k = im.width / 1356
    columns = _NAME_COLUMNS["team" if name.y < _TEAM_NAMES[1] * im.height else "bench"]
    start = min(columns, key=lambda x: abs(name.x / k - x))
    if abs(name.x / k - start) > 12:
        return None  # the panel isn't where it should be
    left, top = (start - 53) * k, name.center[1] + 11 * k

    def count(box: tuple[int, int, int, int]) -> dict[str, int]:
        found = dict.fromkeys(_GRADES, 0)
        for y in range(box[1], box[3]):
            for x in range(box[0], box[2]):
                at = (round(left + x * k), round(top + y * k))
                if not (0 <= at[0] < im.width and 0 <= at[1] < im.height):
                    continue
                pixel = im.getpixel(at)[:3]
                near = {g: math.dist(pixel, colour) for g, colour in _GRADES.items()}
                grade = min(near, key=near.get)
                if near[grade] <= _GRADE_TOL:
                    found[grade] += 1
        return found

    letter = count((3, 6, 12, 17))
    grade = max(letter, key=letter.get)
    if letter[grade] < _LETTER_PX:
        return None
    return grade + ("+" if count((14, 13, 18, 18))[grade] >= _PLUS_PX else "")


def named(name: str, names: tuple[str, ...] | list[str]) -> bool:
    """name is one of names, case aside. The panel cuts long names short ("Dark Subterhu..."),
    so a cut name matches any name it starts."""
    full = name.casefold().strip()
    for other in (n.casefold().strip() for n in names):
        a, b = full.rstrip(".…"), other.rstrip(".…")
        if a == b or (a != full and len(a) >= 6 and b.startswith(a)) or (b != other and len(b) >= 6 and a.startswith(b)):
            return True
        # one misread letter in a long name: "Bllghted Dandylion"
        if min(len(a), len(b)) >= 12 and difflib.SequenceMatcher(None, a, b).ratio() > 0.92:
            return True
    return False


def later_forms(name: str) -> tuple[str, ...]:
    """What name evolves into, in order; () for a final form, an unknown name, or a cut name
    that fits more than one miscrit."""
    variant = next((f"{v} " for v in VARIANTS if name.casefold().startswith(f"{v} ".casefold())), "")
    found = [
        tuple(variant + later for later in line[i + 1 :])
        for line in LINES
        for i, form in enumerate(line)
        if named(name, (variant + form,))
    ]
    return found[0] if len(found) == 1 else ()


def line_of(name: str) -> str:
    """One name for every form of a miscrit: its first form, or itself if the line is unknown."""
    variant = next((f"{v} " for v in VARIANTS if name.casefold().startswith(f"{v} ".casefold())), "")
    found = {variant + line[0] for line in LINES for form in line if named(name, (variant + form,))}
    return found.pop() if len(found) == 1 else name


def worth(name: str, rating: str | None, level: int | None) -> tuple | None:
    """Sort key for who to train next, best first, or None for not worth it. The user's order
    (2026-12-16): two elements, then S+ to A, Blighted ones before others of the same rating."""
    first = line_of(name)
    dual = any(named(first.removeprefix(f"{v} "), DUAL) for v in ("", *VARIANTS))
    if not dual and rating not in BEST_FIRST[:4]:
        return None
    rank = BEST_FIRST.index(rating) if rating in BEST_FIRST else len(BEST_FIRST)
    return (not dual, rank, not name.startswith("Blighted"), -(level or 0))


def free_slots(team: list[Card], capped: Iterable[str], line: Callable[[str], str] = line_of) -> list[int]:
    """Slots 2-4 (as indexes) whose XP is wasted: at the level cap, or another copy or form of a
    line that's at the cap (capped) or already on the team. Of two on the team, the higher
    level stays."""
    taken, free = [*capped, line(team[0].name)], []
    for i, c in sorted(enumerate(team[1:], 1), key=lambda p: -(p[1].level or 0)):
        if c.maxed or named(line(c.name), taken):
            free.append(i)
        else:
            taken.append(line(c.name))
    return sorted(free)


def best_card(
    bench: list[Card], taken: Iterable[str], first: tuple[str, ...] = (), line: Callable[[str], str] = line_of
) -> Card | None:
    """The bench card to train next: the names in first, in order, then by worth. Never one at
    the cap, or of a line in taken."""
    taken, ranked = list(taken), []
    for i, c in enumerate(bench):
        if c.maxed or (c.level or 0) >= LEVEL_CAP or named(line(c.name), taken):
            continue
        asked = next((n for n, k in enumerate(first) if named(line(c.name), (line(k),))), None)
        value = worth(c.name, c.rating, c.level)
        if asked is not None:
            ranked.append(((0, asked, *(value or (True, len(BEST_FIRST) + 1, True, 0))), i))
        elif value:
            ranked.append(((1, 0, *value), i))
    return bench[min(ranked)[1]] if ranked else None


def further_copy(card: Card, bench: list[Card], line: Callable[[str], str] = line_of) -> Card | None:
    """Another copy or form of card on the bench that's further along and rated no worse: the
    one to train instead. A level 7 Nessy was trained with a level 27 Cryptile on the bench."""
    rank = lambda c: BEST_FIRST.index(c.rating) if c.rating in BEST_FIRST else len(BEST_FIRST)  # noqa: E731
    copies = [
        c for c in bench
        if not c.maxed and c.level and card.level and c.level > card.level + MARGIN
        and rank(c) <= rank(card) and named(line(c.name), (line(card.name),))
    ]  # fmt: skip
    return max(copies, key=lambda c: c.level, default=None)


def note_best(best: dict[str, int], seen: list[Card]) -> None:
    """Keep the highest level read for each name, to spot spare copies."""
    for c in seen:
        if c.level is not None:
            best[c.name.casefold()] = max(c.level, best.get(c.name.casefold(), 0))


def waiting(team: list[Card], keep: tuple[str, ...]) -> list[str]:
    """The kept names not read on the team, in keep order; none if kept miscrits fill slots
    2-4. A team with a name missing from the read doesn't count as full."""
    if len(team) == len(TEAM_DROP) and all(named(c.name, keep) for c in team[1:]):
        return []
    return [k for k in keep if not any(named(c.name, (k,)) for c in team)]


def plan_keep(team: list[Card], bench: list[Card], keep: tuple[str, ...]) -> tuple[Card, int] | None:
    """Put a kept miscrit back on the team: (bench card, slot index), or None. The first
    name in keep that's on this page takes the first of slots 2-4 that holds no kept
    miscrit; slot 1 is the fighter and never changes. Of several copies on the page, the best
    rated one goes in. Leave maxed miscrits out of keep."""
    if len(team) != len(TEAM_DROP):  # a name not read would shift the slot numbers
        return None
    free = [i for i, c in enumerate(team) if i > 0 and not named(c.name, keep)]
    rank = lambda c: BEST_FIRST.index(c.rating) if c.rating in BEST_FIRST else len(BEST_FIRST)  # noqa: E731
    copies = next((found for k in waiting(team, keep) if (found := [c for c in bench if named(c.name, (k,))])), [])
    card = min(copies, key=rank, default=None)
    return (card, free[0]) if card and free else None


def plan_swap(
    team: list[Card], bench: list[Card], margin: int = MARGIN,
    keep: tuple[str, ...] = (), skip: tuple[str, ...] = (), best: dict[str, int] | None = None,
    owned: Iterable[str] = (),
) -> tuple[Card, int] | None:  # fmt: skip
    """One swap toward the lowest levels: (bench card, team slot index), or None.

    The lowest-level bench card replaces the highest-level team member in slots 2-4, if it
    is at least margin levels lower. Slot 1 is the fighter and never changes, and kept
    miscrits never leave. Unwanted miscrits (skip names, and spare copies: below the best
    level in best, the team or this page, or a lower form of a miscrit in owned, the team or
    this page) never come in, and go out first, margin or not.
    """
    best = dict(best or {})
    note_best(best, team + bench)
    have = {*owned, *(c.name for c in team + bench)}

    def unwanted(c: Card) -> bool:
        if named(c.name, skip) or c.level < best.get(c.name.casefold(), 0):
            return True
        later = later_forms(c.name)
        return bool(later) and any(named(name, later) for name in have)

    bench = [c for c in bench if c.level is not None and not unwanted(c)]
    slots = [(i, c) for i, c in enumerate(team) if i > 0 and c.level is not None and not named(c.name, keep)]
    if not bench or not slots:
        return None
    low = min(reversed(bench), key=lambda c: c.level)  # ties: the last one, lowest in the sort
    slot, high = max(slots, key=lambda s: (unwanted(s[1]), s[1].level))
    return (low, slot) if unwanted(high) or low.level <= high.level - margin else None


def level_from_xp(xp_max: int | None) -> int | None:
    """The level, from the XP a miscrit needs for the next one. That depends on the level
    alone: 10 at level 1, 14 at 2, 157 at 12, 878 at 32. xp ≈ 0.75 L² + 3.5 L + 5 fits all
    15 levels seen. The level badges are too small for the OCR; the XP numbers aren't."""
    if not xp_max or xp_max < 5:
        return None
    return max(1, round((-3.5 + math.sqrt(12.25 + 3 * (xp_max - 5))) / 1.5))


def _xp_max(lines: list[Line], name: Line) -> int | None:
    """The XP line sits about 42 px under the name: "cur/max", often with a stray mark."""
    for ln in lines:
        if 30 <= ln.y - name.y <= 55 and name.x - 15 <= ln.x <= name.x + 140:
            m = re.match(r"^\d+\s*/\s*(\d+)", ln.text.strip())
            if m:
                return int(m.group(1))
    return None


def _maxed(lines: list[Line], name: Line) -> bool:
    return any(
        MAX_LEVEL_TEXT.match(ln.text) and 30 <= ln.y - name.y <= 55 and name.x - 15 <= ln.x <= name.x + 140
        for ln in lines
    )


def _level(xp_max: int | None, ceiling: float = MAX_LEVEL) -> int | None:
    """The OCR tacks a stray digit onto XP numbers ("9791" for 979, "101" for 10). A level
    above the ceiling means one: try again without the last digit."""
    for xp in (xp_max, xp_max // 10 if xp_max and xp_max >= 100 else None):
        level = level_from_xp(xp)
        if level is not None and level <= ceiling:
            return level
    return None


def level_options(xp_max: int | None) -> frozenset[int]:
    """Every level an XP read can mean: as read, and without a stray last digit."""
    levels = {level_from_xp(xp) for xp in (xp_max, xp_max // 10 if xp_max and xp_max >= 100 else None)}
    return frozenset(level for level in levels if level is not None and level <= MAX_LEVEL)


def agree(reads: list[frozenset[int]]) -> int | None:
    """A team slot's level from all its reads in one visit. Unlike the bench, the team has
    no level order to catch a stray digit, and one read of a level 3 says "70/201" (level 14)
    where the next says "0/20". The level every read allows wins; if more than one does,
    the reads all said the same, so the number as read (the highest). None if they disagree."""
    reads = [r for r in reads if r]
    common = frozenset.intersection(*reads) if reads else frozenset()
    return max(common) if common else None


def settled(lines: list[Line], width: int) -> bool:
    """The panel fades and slides in from the left for about 0.5 s, and right after a drop
    every portrait says "Drag Here to Replace". Read it only when neither is going on."""
    head = next((ln for ln in lines if "change the order" in ln.text.lower()), None)
    if head is None or abs(head.center[0] - width / 2) > 20:
        return False
    return not any(re.search(r"drag here|replace", ln.text, re.I) for ln in lines)


def cards(lines: list[Line], width: int, height: int, im: Image.Image | None = None) -> tuple[list[Card], list[Card]]:
    """(team, bench on this page), each card with its level, the point to drag it by and,
    given the screenshot, its rating."""
    def is_name(ln: Line) -> bool:
        text = ln.text.strip()
        if text.lower() in _NOT_NAMES or MAX_LEVEL_TEXT.match(text):
            return False
        return bool(re.match(_NAME, text)) and 0.25 * width < ln.x < 0.75 * width

    team, bench = [], []
    for ln in lines:
        if not is_name(ln):
            continue
        xp, maxed = _xp_max(lines, ln), _maxed(lines, ln)
        rating = read_rating(im, ln) if im else None
        if _TEAM_NAMES[0] * height <= ln.y <= _TEAM_NAMES[1] * height:
            level, options = (LEVEL_CAP, frozenset({LEVEL_CAP})) if maxed else (_level(xp), level_options(xp))
            team.append(Card(ln.text.strip(), level, ln.x + 27, 0.341 * height, options, maxed, rating))
        elif any(abs(ln.y - row * height) <= _ROW * height for row in _BENCH_ROWS):
            bench.append(Card(ln.text.strip(), xp, ln.x + 22, ln.y + 21, maxed=maxed, rating=rating))
    team.sort(key=lambda c: c.x)
    bench.sort(key=lambda c: (round(c.y / 40), c.x))  # reading order: row by row
    ceiling: float = MAX_LEVEL  # the bench is sorted by level, highest first
    for card in bench:
        # level held the raw XP until now
        card.level = LEVEL_CAP if card.maxed else _level(card.level, ceiling)
        if card.level is not None:
            ceiling = card.level
    return team, bench


def last_page(lines: list[Line]) -> bool:
    return any("capture more" in ln.text.lower() for ln in lines)
