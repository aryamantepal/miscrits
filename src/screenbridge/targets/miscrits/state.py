"""GAME-SPECIFIC: what the agent remembers between runs, in one JSON file.

    ~/.screenbridge/miscrits.json   (screenbridge play --state PATH to move it, or none)

- owned: every miscrit seen in the player's collection or captured, with its level and
  whether it was on the team when last seen. The agent doesn't capture these again, and
  captures nothing until collection_read says a scan reached the end of the list.
- damage: what each ability did to each enemy species, the last DAMAGE_KEEP hits. Files
  from before DAMAGE_RULES 2 counted knockouts as full hits, so their damage is dropped.
- chances: the lowest capture chance read at full HP for each species. It gives the rarity
  away, and with it the rating a wild miscrit has (see rating_from_chance).
- quests: daily quests the game reported as completed.
- totals: runs, battles, wins, captures and trainings over all runs.

Only what the screen showed goes in. Nothing here is read from the game's own files.
"""

import difflib
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .screen import MAX_LEVEL_TEXT
from .team import LEVEL_CAP, BEST_FIRST, later_forms, named

DEFAULT_PATH = Path.home() / ".screenbridge" / "miscrits.json"
DAMAGE_KEEP = 10
DAMAGE_RULES = 2


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# The capture chance at full HP of an S+, for a common, a rare and an epic, and how much more
# the next ratings have. Our own catches fit: a rare at 21% was an A, one at 24% a B.
# From players (steamcommunity.com/app/3628960/discussions/0/592899368055507530/). 414 reads
# in our logs fit: no common was under 27, no rare under 17. Exotics and up show about 1%.
TOP_CHANCES = (27, 17, 7)
STEPS = {0: "S+", 1: "S", 3: "A+", 4: "A"}
RATINGS = tuple(STEPS.values())  # best first; the ones worth a second copy


def _rank(rating: str | None) -> int:
    return BEST_FIRST.index(rating) if rating in BEST_FIRST else len(BEST_FIRST)


def rating_from_chance(chance: int, lowest: int) -> str | None:
    """"S+", "S", "A+" or "A" for a wild miscrit at full HP, else None. lowest is the species' lowest
    chance so far: 27% is an S+ for a common, but a poor rare."""
    top = next((t for t in TOP_CHANCES if min(chance, lowest) >= t), None)
    return STEPS.get(chance - top) if top is not None else None


@dataclass
class State:
    owned: dict[str, dict] = field(default_factory=dict)
    captured: list[dict] = field(default_factory=list)
    damage: dict[str, dict[str, list[int]]] = field(default_factory=dict)
    damage_rules: int = DAMAGE_RULES
    chances: dict[str, int] = field(default_factory=dict)
    evolved: dict[str, str] = field(default_factory=dict)  # "Wriggledon": "Weylani", as seen
    quests: list[dict] = field(default_factory=list)
    totals: dict[str, int] = field(default_factory=dict)
    collection_read: str | None = None  # when a scan last reached the end of the list
    path: Path | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, path: Path | None) -> "State":
        if path is None or not path.exists():
            return cls(path=path)
        try:
            data = json.loads(path.read_text())
            known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "path"}
            if known.get("damage_rules") != DAMAGE_RULES:
                known.update(damage={}, damage_rules=DAMAGE_RULES)
            known["owned"] = {n: v for n, v in known.get("owned", {}).items() if not MAX_LEVEL_TEXT.match(n)}
            return cls(**known, path=path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            # A damaged file must not block every later run: keep it aside and start over.
            aside = path.with_name(path.name + ".bad")
            os.replace(path, aside)
            print(f"screenbridge: {path} could not be read ({exc}); moved it to {aside}", file=sys.stderr)
            return cls(path=path)

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {k: v for k, v in asdict(self).items() if k != "path"}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, self.path)  # a crash mid-write never leaves half a file

    # -- collection ---------------------------------------------------------------------

    def owns(self, name: str | None) -> bool:
        """Close spellings count: the OCR reads "Dark Subterhuge" as "Dark Subterhud" at times."""
        if not name:
            return False
        names = [n.lower() for n in self.owned]
        return bool(difflib.get_close_matches(name.lower(), names, n=1, cutoff=0.88))

    def level(self, name: str) -> int | None:
        return self.owned.get(name, {}).get("level")

    def saw(self, name: str, level: int | None = None, team: bool | None = None) -> None:
        entry = self.owned.setdefault(name, {})
        entry["seen"] = _now()
        if level is not None and level <= LEVEL_CAP:  # a "125" was a 25: it made Corrasaur look maxed
            entry["level"] = level
        if team is not None:
            entry["team"] = team

    def add_capture(self, name: str, rating: str | None) -> None:
        self.captured.append({"name": name, "rating": rating, "time": _now()})
        self.saw(name, level=None if self.level(name) else 1, team=None)  # a second copy: keep the level

    def wild_rating(self, name: str, chance: int) -> str | None:
        """Note the capture chance read at full HP, and give the rating it stands for."""
        lowest = self.chances[name] = min(chance, self.chances.get(name, chance))
        return rating_from_chance(chance, lowest)

    def rated(self, name: str, rating: str | None) -> None:
        """Keep the best rating read for a miscrit in My Miscrits."""
        entry = self.owned.setdefault(name, {})
        if rating in BEST_FIRST and BEST_FIRST.index(rating) < _rank(entry.get("rating")):
            entry["rating"] = rating

    def upgrade(self, name: str, rating: str | None) -> bool:
        """Is this an A or better that beats every copy whose rating is known, in any form? An S
        Dark Quirk is no use next to an S+ Dark Subterhuge. With none known, only an S or S+
        is worth it."""
        line = (name, *later_forms(name))
        known = [c["rating"] for c in self.captured if named(c["name"], line)]
        known += [entry.get("rating") for owned, entry in self.owned.items() if named(owned, line)]
        known = [k for k in known if k]
        if not known:
            return rating in ("S+", "S")
        return rating in RATINGS and all(_rank(rating) < _rank(k) for k in known)

    # -- battle -------------------------------------------------------------------------

    def hit(self, enemy: str, ability: str, damage: int) -> None:
        hits = self.damage.setdefault(enemy, {}).setdefault(ability, [])
        hits.append(damage)
        del hits[:-DAMAGE_KEEP]

    def knockout(self, enemy: str, ability: str, hp_before: tuple[int, int]) -> None:
        """A knockout only shows that the hit does at least the HP that was left. Count it
        when that raises the average, or as a first record when it took the enemy's full HP."""
        left, full = hp_before
        average = self.average(ability, enemy)
        if left >= full if average is None else left > average:
            self.hit(enemy, ability, left)

    def average(self, ability: str, enemy: str | None = None) -> float | None:
        """Mean damage of ability against enemy, or against every enemy when enemy is None."""
        tables = [self.damage.get(enemy, {})] if enemy else list(self.damage.values())
        # Below 0, the enemy healed or its HP was misread: that says nothing about the ability.
        hits = [d for table in tables for d in table.get(ability, []) if d >= 0]
        return round(sum(hits) / len(hits), 1) if hits else None

    # -- the rest -----------------------------------------------------------------------

    def quest_done(self, text: str) -> None:
        self.quests.append({"quest": text, "time": _now()})

    def count(self, key: str, n: int = 1) -> None:
        self.totals[key] = self.totals.get(key, 0) + n
