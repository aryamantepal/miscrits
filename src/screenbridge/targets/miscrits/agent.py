"""GAME-SPECIFIC: a local agent that plays Miscrits through the bridge.

Each step: screenshot, read the text on screen, name the screen, act. Dialogs and menus
are handled by fixed rules. Battle moves come from a local Ollama model, which picks one
id from a menu of the buttons that are on screen, so it never invents coordinates. Every
click still passes through the paid-button guard in guard.py. What it learns (the
collection, damage per enemy species, quests) is kept between runs by state.py.

    screenbridge play --battles 3                 # qwen3:8b, reads the screen as text
    screenbridge play --battles 0 --minutes 120   # two hours, any number of battles
    screenbridge play --model none                # rules only, no model
"""

import difflib
import json
import os
import random
import signal
import re
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from ... import ollama
from ...bridge import Bridge
from ...capture import Capture
from ... import control
from ...control import HeldUp
from ...errors import BridgeError
from ...notify import Notifier
from ...ocr import Line, recognize
from . import screen as S
from . import spots
from . import team as T
from . import travel
from .guard import BUTTON_MARGIN, in_no_click_zone
from .roam import FOLDER as ROAM_FOLDER, HOME, MAX_HOPS, Roam, apart
from .travel import Where
from .runlog import RunLog
from .state import State

SYSTEM = """You choose the next move in a Miscrits battle (a creature-catching game).
You get the battle state as JSON and a menu of moves. Reply with JSON:
{"action": <one id from the menu>, "reason": <one short sentence>}.

Goals:
- If "capture" is in the menu, choose it: it is only offered when the chance is high
  and the player doesn't own this species yet.
- Otherwise pick the ability with the highest average in damage_vs_this_enemy, or in
  damage_vs_any when this enemy has no record (null).
"""

SETTLE_S = 0.6  # after an action, before the next screenshot
WAIT_S = 0.3  # after a step that only waited
HOVER_S = 0.45  # for the search tooltip to appear
SEARCH_TIMEOUT_S = 8.0  # a search spot that starts no battle by then is on cooldown
TURN_TIMEOUT_S = 8.0  # wait this long for a clicked move to play out
MAX_IDLE = 25  # consecutive unknown or loading screens before giving up
# The limits on how often something may happen in a row also need it to have gone on for this
# long: a step takes about 1 s, and the game itself can load or animate for longer.
IDLE_S, LOST_S, REPEAT_S, REFUSED_S = 120.0, 40.0, 20.0, 60.0
MAX_LOSSES = 2  # in one run, even with a healer
MAX_LOST = 8  # reads in a row with no known view during a healing trip
MAX_REPEAT = 6  # the same action on the same screen this many times in a row: stuck
MARGIN = 1.25  # a hit can do this much more than its average
WEAK = 15  # an ability averaging under this everywhere isn't worth measuring per enemy
HP_LOOKS = 3  # this many more looks at a wanted enemy's unread HP before playing on without it
MAX_REFUSED = 12  # this many refused clicks in a row: the guard won't let play go on
ROAM_HP = 60  # under this percent of its HP the fighter goes back to the first clearing
HOME_PX = 450  # this near to the first clearing is home
TEAM_LOOKS = 3  # tries at anything in My Miscrits that doesn't read or take
KEEP_SWAPS = 6  # most swaps per run that put kept miscrits back, in case a drop doesn't take
LEVEL_WAITS = 2  # reads to wait for a Level Up card's text to stop zooming in
OPEN_WAIT_S = 3.0  # after opening a panel from the overworld, wait this long before trying again
MAX_NO_SPOT = 20  # fruitless searches in a row: something covers the map, or the player is stuck
NO_TRAIN_TRIES = 3
TRAIN_EVERY = 8  # wins between visits to Train that happen whatever the summary says
SPOT_TRIES = 10  # candidates hovered per search attempt
STEPS_PER_BATTLE = 60  # the default step limit; a battle took about 20 steps in the logs
UNKNOWN_DISMISS_AFTER = 3  # unread screens in a row before trying their one plain button
DISMISS = r"^(continue|okay|ok|close|got it|done)!?$"
PAGE_SETTLE_S = 0.3  # the list redraws at once; portraits load later, but OCR needs no picture
LIST_MAX_PAGES = 30
CARD = (0.22, 0.1, 0.78, 0.78)  # the Captured! card, as fractions of the screen


@dataclass
class Config:
    model: str = "qwen3:8b"
    vision: bool = False
    battles: int = 3  # 0: no limit
    minutes: float | None = None  # stop at the first overworld screen after this long
    roam: int = 0  # on Mount Gemma, walk to new ground after this many wins; 0: never
    heal_at: int = 0  # go to the healer when the fighter is under this percent of its HP; 0: never
    max_steps: int | None = None  # None: STEPS_PER_BATTLE per battle, or none if battles is 0
    capture: bool = True
    capture_at: int = 80
    scan: bool = True  # read the whole collection on the first Train panel visit
    rotate: bool = False  # swap low-level miscrits into team slots 2-4 (see team.py)
    best: bool = False  # fill team slots the kept miscrits leave free: two elements first, then S+ to A
    keep: tuple[str, ...] = ()  # put these back on the team, and keep them until LEVEL_CAP
    skip: tuple[str, ...] = ()  # never swap these in (lower forms of lines owned evolved)
    claim: bool = True  # claim finished story chapters' rewards on the Questboard (free)
    dry_run: bool = False
    run_dir: Path | None = None
    state_path: Path | None = None
    notify: list[str] = field(default_factory=list)
    notify_every: int = 5  # battles between progress messages; 0 for none

    def step_limit(self) -> int | None:
        if self.max_steps:
            return self.max_steps
        return self.battles * STEPS_PER_BATTLE + 100 if self.battles else None


@dataclass
class Memory:
    battles: int = 0
    wins: int = 0
    trained: int = 0
    captured: list[str] = field(default_factory=list)  # new species this run
    levels: list[str] = field(default_factory=list)  # "Stalkra 5", level-ups this run
    quests: list[str] = field(default_factory=list)  # daily quests completed this run
    started: float = 0.0
    scanned: bool = False
    sweep: bool = False  # page down the Train list, training each READY row on the way
    page: int = 0  # Train list pages below the top
    page_seen: tuple | None = None  # the bench before the last ▼ click
    rotate_check: bool = False  # open My Miscrits at the next overworld screen
    team_pages: int = 0  # My Miscrits bench pages paged through this visit
    team_seen: tuple | None = None
    team_dropped: bool = False  # a swap is on the panel, waiting for Save
    team_reads: dict = field(default_factory=dict)  # (slot, name) -> level options per read
    team_best: dict = field(default_factory=dict)  # name -> best level read this visit
    team_names: list[str] = field(default_factory=list)  # slots 1-4 at the last look
    team_bench: dict = field(default_factory=dict)  # bench page -> its cards, this visit
    team_want: list = field(default_factory=list)  # (card, slot) swaps to make, best first
    team_hands: bool = True  # My Miscrits may be on any page: the agent didn't open it, or somebody used the mouse
    team_scanned: bool = False  # the whole bench was read this run
    team_short: int = 0  # looks at My Miscrits with a team name unread
    team_stuck: int = 0  # looks at a bench page that didn't change
    team_tries: int = 0  # swaps in a row that changed nothing
    team_look: tuple | None = None  # the team at the last swap
    team_settled: tuple | None = None  # a team the bench has nobody better for
    evolving: str | None = None  # who the last Level Up card said evolved
    keep_swaps: int = 0  # swaps that put a kept miscrit back, this run
    keep_more: bool = False  # a kept miscrit just went back: look for the next one
    leveled_for: int = -1  # the training whose level-up has been logged
    level_waits: int = 0  # reads waited on this Level Up card
    opened_at: float | None = None  # when the agent last opened a panel from the overworld
    swaps: list[str] = field(default_factory=list)
    quest_check: bool = False  # open the Questboard at the next overworld screen
    claimed: list[str] = field(default_factory=list)  # story chapters claimed this run
    unknown: int = 0  # unread screens in a row
    in_battle: bool = False
    capture_used: bool = False
    hp_looks: int = 0  # looks in a row at a wanted enemy whose HP couldn't be read
    prize: str | None = None  # the S or S+ rating of this battle's enemy, if it beats the owned copy
    card_noted: bool = False  # this battle's Captured! card is already counted
    idle_at: float = 0.0  # when the current row of idle, refused, repeated or lost steps began
    refused_at: float = 0.0
    repeat_at: float = 0.0
    lost_at: float = 0.0
    train_check: bool = False
    training: str | None = None  # the row clicked in the Train panel, to notice an evolution
    train_at: float | None = None  # when the map first showed without a readable Train button
    no_train: int = 0
    last_move: dict | None = None
    damage: list[dict] = field(default_factory=list)
    tried: set = field(default_factory=set)  # (enemy, ability) measured or attempted this run
    maxed: set = field(default_factory=set)  # kept names seen at the level cap
    abilities: list[str] = field(default_factory=list)
    cold: list[tuple[float, float]] = field(default_factory=list)
    search: tuple[float, float, float] | None = None
    no_spot: int = 0  # searches in a row that found nothing
    moved_at: float | None = None  # when the last battle move was clicked
    turn_passed: bool = True  # the screen left "It's your turn!" since that click
    idle: int = 0
    repeat: tuple[str, int] = ("", 0)  # (state + action + point, times in a row)
    refused: int = 0  # refused clicks in a row
    train_clicked: bool = False
    stop: str | None = None
    fighter: str | None = None  # who opens the battles
    hp: tuple[int, int] | None = None  # the fighter's, as last read
    hurt: bool = False  # go and heal before the next battle
    roaming: str | None = None  # "out" to new ground or "home", while walking
    roam_wins: int = 0  # wins when this patch was reached
    roam_at: Any = None  # travel.Where at the last look
    roam_hops: int = 0
    trip: str | None = None  # "to heal" or "back", while away from the search spots
    trip_home: tuple[int, int] | None = None  # the forest position to come back to
    here: Any = None  # travel.Where at the last overworld read
    lost: int = 0  # reads in a row that matched no known view, during a trip
    heal_clicked: bool = False
    heals: int = 0
    losses: int = 0
    no_heal: bool = False  # it didn't: stop after this battle
    check_heal: bool = False  # the next battle must show a healed fighter


def menu_schema(ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": ids}, "reason": {"type": "string"}},
        "required": ["action", "reason"],
    }


def _clear_point(screen: S.Screen, line: Line) -> tuple[float, float]:
    """A point on line's row, as far from the text below it as can be. A Train row's short
    name sits just above the XP bar's "XP" label, which flickers in and out of the OCR
    while the bar shimmers. With the click at the name's middle, the guard saw that label
    come and go under it and refused the click, even on reads that had missed the label.
    So the name's top edge goes first, then any point no other text's margin reaches."""
    others = [o for o in screen.lines if o is not line]
    cx, cy = line.x + line.w / 2, line.y + line.h / 2
    for x, y in [(cx, line.y + 1), (cx, cy), (line.x + line.w + 6, line.y + 1)]:
        if not any(o.contains(x, y, *BUTTON_MARGIN) for o in others):
            return x, y
    return cx, cy


class Agent:
    def __init__(
        self,
        bridge: Bridge,
        config: Config,
        read: Callable[[bytes], list[Line]] = recognize,
        ask: Callable[..., dict] = ollama.chat_json,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        say: Callable[[str], None] = print,
        state: State | None = None,
        notify: Callable[[str, str, Path | None], list[str]] | None = None,
        atlas: travel.Atlas | None = None,
        roam: Roam | None = None,
    ):
        self.bridge = bridge
        self.config = config
        self.read = read
        self.ask = ask
        self.sleep = sleep
        self.clock = clock
        self.say = say
        self.state = state if state is not None else State.load(config.state_path)
        self._notify = notify
        self.atlas = atlas
        self.roam = roam
        self.mem = Memory()
        self.log = RunLog(config.run_dir)
        self.entry: dict = {}

    # -- loop ---------------------------------------------------------------------------

    def run(self) -> dict:
        """Play until a stop condition; always save what was learned and report the end."""
        try:
            self._loop()
        except KeyboardInterrupt:
            self.mem.stop = "stopped by you"
        except BridgeError as exc:  # the window went away, or permissions were revoked
            self.mem.stop = f"error: {exc}"
        except Exception as exc:
            self.mem.stop = f"crashed: {exc!r}"
            raise
        finally:
            self.finish()
        return self.summary()

    def _loop(self) -> None:
        self.mem.started = self.clock()
        self.mem.train_check = self.config.scan  # open Train first: read the collection
        self.mem.rotate_check = self.config.rotate or self.config.best or bool(self.config.keep)
        self.mem.quest_check = self.config.claim
        self.state.count("runs")
        self.notify("Miscrits bot started", self._plan())
        limit = self.config.step_limit()
        step = 0
        while True:
            step += 1
            if limit and step > limit:
                self.mem.stop = f"reached the step limit ({limit})"
                return
            self.entry = {}
            shot = self.bridge.screenshot()
            hold = getattr(self.bridge, "hold", None)
            if hold and hold.resumed:  # the team may be another one now, with nobody left to train
                hold.resumed = False
                self.mem.rotate_check = self.config.rotate or self.config.best or bool(self.config.keep)
                self.mem.train_check, self.mem.team_settled, self.mem.search = True, None, None
                self.mem.team_hands, self.mem.team_want = True, []
            screen = S.classify(self.read(shot.png), shot.width, shot.height)
            self.mem.idle = self.mem.idle + 1 if screen.state in ("unknown", "loading") else 0
            if self.mem.idle == 1:
                self.mem.idle_at = self.clock()
            self.mem.unknown = self.mem.unknown + 1 if screen.state == "unknown" else 0
            try:
                getattr(self, f"on_{screen.state}")(screen, shot)
            except HeldUp as exc:  # look again: the screen may have changed meanwhile
                self.entry = {"action": "wait", "why": str(exc)}
                self.mem.team_hands = True
                self.mem.idle = self.mem.refused = self.mem.lost = 0
                self.mem.repeat = (None, 0)
                self.mem.search = None
            self.log.write(step, shot, screen, {"actor": "agent", **self.entry})
            self.say(f"{step:4d} {screen.state:12s} {self.entry.get('action', 'wait')}")
            if self.mem.idle > MAX_IDLE and self.clock() - self.mem.idle_at >= IDLE_S:
                self.mem.stop = f"stuck: {self.mem.idle} screens in a row it could not read"
            self._check_progress(screen)
            if self.mem.stop:
                return
            self.sleep(WAIT_S if self.entry.get("action", "wait") == "wait" else SETTLE_S)

    def summary(self) -> dict:
        m = self.mem
        return {
            "stopped": m.stop, "minutes": self._minutes(), "battles": m.battles, "wins": m.wins,
            "captured": m.captured, "trained": m.trained, "levels": m.levels, "quests": m.quests,
            "owned": len(self.state.owned), "swaps": m.swaps, "heals": m.heals, "chapters": m.claimed, "damage": m.damage,
        }  # fmt: skip

    def checkpoint(self) -> None:
        """Save the state file and summary.json, so a crash loses at most one battle."""
        try:
            self.state.save()
            if self.config.run_dir:
                self.config.run_dir.mkdir(parents=True, exist_ok=True)
                (self.config.run_dir / "summary.json").write_text(json.dumps(self.summary(), indent=2) + "\n")
        except OSError as exc:  # a full disk mustn't end a battle half-way
            self.say(f"     could not save progress: {exc}")

    def finish(self) -> None:
        self.log.close()
        self.checkpoint()
        self.notify("Miscrits bot stopped", f"{self.mem.stop}\n{self._progress()}")

    def notify(self, title: str, body: str, image: Path | None = None) -> None:
        if self._notify is None:
            return
        self.say(f"     notify: {title}")
        self.entry.setdefault("notified", []).append(title)
        for error in self._notify(title, body, image):
            self.say(f"     notify failed: {error}")

    def _minutes(self) -> float:
        return round((self.clock() - self.mem.started) / 60, 1) if self.mem.started else 0.0

    def _plan(self) -> str:
        c = self.config
        parts = [f"{c.battles} battles" if c.battles else None, f"{c.minutes:g} minutes" if c.minutes else None]
        limit = " or ".join(p for p in parts if p) or "until stopped"
        return f"Playing for {limit}. Knows {len(self.state.owned)} miscrits you own."

    def _progress(self) -> str:
        m = self.mem
        new = ", ".join(m.captured) or "none"
        return (
            f"{m.battles} battles, {m.wins} won, in {self._minutes():g} min. New miscrits: {new}. "
            f"Trainings: {m.trained}. Quests done: {len(m.quests)}."
            + (f" Team swaps: {len(m.swaps)}." if self.config.rotate else "")
        )

    def _check_progress(self, screen: S.Screen) -> None:
        # Only input counts: waiting through a long load or turn is progress-neutral,
        # and MAX_IDLE and SEARCH_TIMEOUT_S already bound it.
        if self.entry.get("action", "wait") == "wait":
            return
        # A refused click did nothing, so it isn't a repeat: the screen was still moving.
        # Refusals have their own, longer limit.
        if "refused" in self.entry:
            self.mem.refused += 1
            if self.mem.refused == 1:
                self.mem.refused_at = self.clock()
            if self.mem.refused >= MAX_REFUSED and self.clock() - self.mem.refused_at >= REFUSED_S:
                self.mem.stop = f"refused {self.mem.refused} times in a row: {self.entry['refused']}"
            return
        self.mem.refused = 0
        key = f"{screen.state} {self.entry['action']} {self.entry.get('point')}"
        last, count = self.mem.repeat
        count = count + 1 if key == last else 1
        self.mem.repeat = (key, count)
        if count == 1:
            self.mem.repeat_at = self.clock()
        if count >= MAX_REPEAT and self.clock() - self.mem.repeat_at >= REPEAT_S:
            self.mem.stop = f"no progress: {key!r} {count} times in a row"

    # -- actions ------------------------------------------------------------------------

    def click(self, x: float, y: float, what: str) -> bool:
        self.entry.update(action=f"click {what}", point=[round(x), round(y)])
        if self.config.dry_run:
            return True
        try:
            self.bridge.click(x, y)
            return True
        except HeldUp:
            raise
        except BridgeError as exc:  # the guard refused, or another app is on top
            self.entry["refused"] = str(exc)
            self.say(f"     refused: {exc}")
            return False

    def drag(self, start: tuple[float, float], end: tuple[float, float], what: str, ms: int) -> bool:
        self.entry.update(action=f"drag {what}", point=[round(start[0]), round(start[1])], to=[round(end[0]), round(end[1])])
        if self.config.dry_run:
            return True
        try:
            self.bridge.drag(*start, *end, duration_ms=ms)
            return True
        except HeldUp:
            raise
        except BridgeError as exc:
            self.entry["refused"] = str(exc)
            self.say(f"     refused: {exc}")
            return False

    def click_line(self, line: Line, what: str | None = None) -> bool:
        return self.click(*line.center, what or repr(line.text))

    def wait(self, why: str) -> None:
        self.entry.update(action="wait", why=why)

    # -- screens ------------------------------------------------------------------------

    def _dismiss(self, screen: S.Screen, pattern: str, what: str) -> None:
        button = screen.find(pattern)
        if button:
            self.click_line(button, what)
        else:
            self.wait(f"no {what} button yet")

    def on_disconnected(self, screen: S.Screen, shot: Capture) -> None:
        self._dismiss(screen, r"^retry$", "Retry")

    def on_level_up(self, screen: S.Screen, shot: Capture) -> None:
        if self.mem.train_clicked:
            self.mem.trained += 1
            self.state.count("trained")
            self.mem.train_clicked = False
            self.mem.rotate_check = self.config.rotate or self.config.best or bool(self.config.keep)  # it may have outgrown the bench
        evolved = S.evolved(screen)
        if evolved:
            self.mem.evolving, self.mem.training = evolved, None
            if self.mem.leveled_for != self.mem.trained:
                self.mem.leveled_for = self.mem.trained
                self.mem.levels.append(f"{evolved} evolved")
        up = S.level_up(screen)
        if up:
            name, raw = up
            old, self.mem.training = self.mem.training, None
            if old and not T.named(old, (name,)) and difflib.SequenceMatcher(None, old, name).ratio() < 0.8:
                self.state.evolved[old] = name
            level = S.read_level(raw, self.state.level(name))
            if level is not None:
                self.state.saw(name, level)
                if level >= T.LEVEL_CAP and (self.config.keep or self.config.best):
                    self.mem.rotate_check = True  # its slot can go to the next kept miscrit
                # One card per training, shown for a few reads; two Mechs can both reach 3.
                if self.mem.leveled_for != self.mem.trained:
                    self.mem.leveled_for = self.mem.trained
                    self.mem.levels.append(f"{name} {level}")
        # The card zooms in: its first frames read as one garbled line ("Wardantswow/lovele"),
        # and the guard refuses Continue while the text moves. Give it a moment.
        if self.mem.leveled_for != self.mem.trained and self.mem.level_waits < LEVEL_WAITS:
            self.mem.level_waits += 1
            self.wait("the Level Up card is still zooming in")
            return
        self.mem.level_waits = 0
        self._dismiss(screen, r"^continue$", "Continue")

    def on_new_ability(self, screen: S.Screen, shot: Capture) -> None:
        # The card also says "Click an Ability to Enchant": leave the abilities alone.
        self._dismiss(screen, r"^continue$", "Continue")

    def on_quest(self, screen: S.Screen, shot: Capture) -> None:
        text = S.quest_text(screen)
        if text and text not in self.mem.quests:
            self.mem.quests.append(text)
            self.state.quest_done(text)
            daily = screen.find(r"daily quest completed") is not None
            self.notify("Daily quest done" if daily else "Story quest step done", text)
            self.mem.quest_check = self.config.claim  # it may have finished a chapter
        self._dismiss(screen, r"^okay$|^ok$", "Okay")

    def on_rank_up(self, screen: S.Screen, shot: Capture) -> None:
        self.mem.opened_at = None  # it covers the panel that was opening
        self._dismiss(screen, r"^okay$", "Okay (rank up)")

    def on_questboard(self, screen: S.Screen, shot: Capture) -> None:
        self.mem.opened_at = None
        if S.chapter_claimable(screen):
            claim = screen.find(r"^claim$")
            title = S.chapter_title(screen) or "a chapter"
            if claim and self.click_line(claim, f"Claim ({title})"):
                if title not in self.mem.claimed:
                    self.mem.claimed.append(title)
                    self.notify("Story chapter reward claimed", title)
            elif not claim:
                self.wait("no Claim button read yet")
            return
        self.mem.quest_check = False  # nothing to claim: the current chapter is still open
        self.click(*screen.at(*S.QUESTBOARD_CLOSE), "close the Questboard")

    def on_spawn_list(self, screen: S.Screen, shot: Capture) -> None:
        self._dismiss(screen, r"^close$", "Close")

    def on_daily_rewards(self, screen: S.Screen, shot: Capture) -> None:
        self.mem.opened_at = None
        self.click(*screen.at(*S.DAILY_REWARDS_CLOSE), "close Daily Rewards")

    def on_chapter_complete(self, screen: S.Screen, shot: Capture) -> None:
        self._dismiss(screen, r"^continue$", "Continue")

    def on_captured(self, screen: S.Screen, shot: Capture) -> None:
        name = S.captured_name(screen)
        if name and not self.mem.card_noted:  # the card stays up for a few looks
            self.mem.card_noted = True
            rating = S.captured_rating(screen)
            self.mem.captured.append(name)
            self.state.add_capture(name, rating)
            self.state.count("captures")
            title = f"New miscrit: {name}" + (f" (rating {rating})" if rating else "")
            self.notify(title, self._progress(), self._card_picture(shot, name))
        self._dismiss(screen, r"^keep$", "Keep")

    def on_capture_used(self, screen: S.Screen, shot: Capture) -> None:
        self.mem.stop = "the paid capture-retry dialog is open; close it by hand"
        self.wait(self.mem.stop)

    def on_win(self, screen: S.Screen, shot: Capture) -> None:
        if self.mem.in_battle:
            self.mem.in_battle = False
            self.mem.battles += 1
            self.mem.wins += 1
            self.mem.train_check = True
            self._record_damage(None)
            self.state.count("battles")
            self.state.count("wins")
            self._battle_over()
        self._dismiss(screen, r"^continue$", "Continue")
        # Decided on the frame Continue is clicked on, the last one. A run's first visit
        # also reads the collection, so that one always happens.
        if self.mem.scanned or not self.config.scan:
            # and every few wins anyway, in case READY TO TRAIN went unread
            self.mem.train_check = not S.nothing_to_train(screen) or self.mem.wins % TRAIN_EVERY == 0

    def on_lose(self, screen: S.Screen, shot: Capture) -> None:
        if self.mem.in_battle:
            self.mem.in_battle = False
            self.mem.battles += 1
            self.state.count("battles")
            self.state.count("losses")
            self.mem.losses += 1
        self.mem.hurt = True
        if not (self.atlas and self.config.heal_at) or self.mem.losses >= MAX_LOSSES:
            self.mem.stop = "lost a battle; heal the team before running again"
        self._dismiss(screen, r"^continue$", "Continue")

    def _card_picture(self, shot: Capture, name: str) -> Path | None:
        """The middle of the screen, where the Captured! card sits; the player name isn't there."""
        if not self.config.run_dir:
            return None
        path = self.config.run_dir / f"captured-{len(self.mem.captured):02d}-{name.replace(' ', '_')}.jpg"
        with Image.open(BytesIO(shot.png)) as im:
            w, h = im.size
            box = (int(CARD[0] * w), int(CARD[1] * h), int(CARD[2] * w), int(CARD[3] * h))
            im.convert("RGB").crop(box).save(path, quality=85)
        return path

    def _battle_over(self) -> None:
        self.checkpoint()
        every = self.config.notify_every
        if every and self.mem.battles % every == 0:
            self.notify(f"Miscrits bot: {self.mem.battles} battles", self._progress())

    def on_train_panel(self, screen: S.Screen, shot: Capture) -> None:
        cover = screen.find(r"^continue$|^okay$")
        if cover:  # a card lies over the panel, whose text still shows through
            self.click_line(cover, cover.text)
            return
        rows = S.collection_rows(screen)
        for row in rows:
            if row.name:
                self.state.saw(row.name, row.level, row.team)
        if self.config.scan and not self.mem.scanned:
            self._scan(screen)
            return
        free = screen.find(r"^train\s*now$")  # the OCR can drop the space
        if free:
            if self.click_line(free, "TRAIN NOW (free)"):
                self.mem.train_clicked = True
            return
        ready = S.ready_rows(screen)
        if ready:  # re-read this page after each one: training re-sorts the list
            x, y = _clear_point(screen, ready[0])
            if self.click(x, y, f"{ready[0].text} (ready to train)"):
                self.mem.training = ready[0].text.strip()
            return
        if self.mem.sweep and self._next_page(screen, rows):
            return
        self.mem.train_check = False
        self.click(*screen.at(*S.TRAIN_PANEL_CLOSE), "close Train panel")

    def _next_page(self, screen: S.Screen, rows: list[S.Row]) -> bool:
        """Page the bench down for the sweep; False at the end. The panel reopens at the top of
        the list, so there's no paging back up."""
        mem = self.mem
        shown = S.bench_page(rows)
        if S.list_ended(rows) or shown == mem.page_seen or mem.page >= LIST_MAX_PAGES:
            mem.sweep, mem.page_seen, mem.page = False, None, 0
            return False
        mem.page_seen = shown
        mem.page += 1
        self.click(*screen.at(*S.LIST_DOWN), f"next page of the list ({mem.page})")
        return True

    def _page(self, screen: S.Screen, arrow: tuple[float, float], times: int) -> None:
        for _ in range(times if not self.config.dry_run else 0):
            self.bridge.click(*screen.at(*arrow))
            self.sleep(PAGE_SETTLE_S)

    def on_team_panel(self, screen: S.Screen, shot: Capture) -> None:
        """One swap per visit, then Save: after a drop, the bench page doesn't refresh until
        the panel is saved and reopened, so a second swap would read a stale bench."""
        mem = self.mem
        mem.opened_at = None
        filters = screen.find(r"close filters$")
        if filters and not mem.team_dropped:  # the open sidebar shifts the panel off centre
            self.click_line(filters, "Close Filters (it shifts the team panel)")
            return
        if not T.settled(screen.lines, screen.width):
            self.wait("My Miscrits is sliding in, or a drop is settling")
            return
        if mem.team_dropped:
            save = screen.find(r"^save$")
            if save and self.click_line(save, "Save"):
                self._team_done()
            elif not save:
                self.wait("no Save button read yet")
            return
        with Image.open(BytesIO(shot.png)) as im:
            team, bench = T.cards(screen.lines, screen.width, screen.height, im.convert("RGB"))
        for card in team + bench:
            self.state.rated(card.name, card.rating)
            if card.maxed:
                self.state.saw(card.name, T.LEVEL_CAP)
        if self.config.best:
            self._best_team(screen, team, bench)
            return
        reads = [mem.team_reads.setdefault((i, c.name), []) for i, c in enumerate(team)]
        for read, card in zip(reads, team, strict=True):
            read.append(card.options)
        mem.maxed |= {k for k in self._family() for c in team + bench if c.maxed and T.named(c.name, (k,))}
        keep = self._keep()
        # One form on the team is enough: don't go looking for what it was or will be.
        on = {k for k in keep if any(T.named(c.name, (k,)) for c in team)}
        keep = tuple(k for k in keep if k in on or not any(k in T.later_forms(o) or o in T.later_forms(k) for o in on))
        kept = T.plan_keep(team, bench, keep) if mem.keep_swaps < KEEP_SWAPS else None
        if kept:
            if self._swap(screen, team, *kept):
                mem.keep_swaps += 1
                mem.keep_more = True
            return
        if not self.config.rotate and not T.waiting(team, keep):
            self.click(*screen.at(*T.CLOSE), "close My Miscrits (the kept miscrits are on the team)")
            self._team_done()
            return
        T.note_best(mem.team_best, bench)
        shown = tuple(c.name for c in bench)
        if not T.last_page(screen.lines) and shown != mem.team_seen and mem.team_pages < LIST_MAX_PAGES:
            mem.team_seen = shown
            mem.team_pages += 1
            self.click(*screen.at(*T.BENCH_NEXT), f"next bench page ({mem.team_pages})")
            return
        if not self.config.rotate:
            self.click(*screen.at(*T.CLOSE), "close My Miscrits (no kept miscrit on the bench)")
            self._team_done()
            return
        if any(len(read) < 2 for read in reads):  # the team's XP numbers misread now and then
            self.wait("reading the team's levels once more")
            return
        for read, card in zip(reads, team, strict=True):
            card.level = T.agree(read)
        plan = T.plan_swap(team, bench, keep=keep, skip=self.config.skip, best=mem.team_best, owned=self.state.owned)
        if plan is None:
            self.entry["team"] = [(c.name, c.level) for c in team]
            self.click(*screen.at(*T.CLOSE), "close My Miscrits (no swap needed)")
            self._team_done()
            return
        self._swap(screen, team, *plan)

    def _keep(self) -> tuple[str, ...]:
        """The kept miscrits that still earn XP."""
        done = self.mem.maxed
        keep = tuple(
            k for k in self._family()
            if k not in done and self.state.level(k) != T.LEVEL_CAP and not self._outgrown(k)
        )  # fmt: skip
        return keep

    def _line(self, name: str) -> str:
        """The first form of name's line: from the table, and as seen in the game."""
        for _ in self.state.evolved:
            old = next((o for o, n in self.state.evolved.items() if T.named(name, (n,)) and not T.named(name, (o,))), None)
            if old is None:
                break
            name = old
        return T.line_of(name)

    def _note_evolved(self, team: list[T.Card]) -> None:
        """The Level Up card says who evolved, not into what: that's the one slot whose name
        changed. Defilio became Vit at level 10 and was benched as a stranger (overnight-3)."""
        names = [c.name for c in team]
        old, before = self.mem.evolving, self.mem.team_names
        self.mem.evolving, self.mem.team_names = None, names
        if not old or len(before) != len(names):
            return
        changed = [(was, now) for was, now in zip(before, names, strict=True) if not T.named(now, (was,))]
        if len(changed) == 1 and T.named(changed[0][0], (old,)):
            self.state.evolved[changed[0][0]] = changed[0][1]
            self.say(f"     {changed[0][0]} evolved into {changed[0][1]}")

    def _best_team(self, screen: S.Screen, team: list[T.Card], bench: list[T.Card]) -> None:
        """--best: a miscrit stays on the team until it's at the level cap. Then the whole bench is
        read, and the best card on it takes the slot. It goes by the cards on screen, since the
        remembered names include forms that have evolved away: those held slots 3 and 4 for 5
        hours while the miscrits in them earned nothing (overnight-3, 2026-12-16)."""
        mem = self.mem

        def close(why: str, again: bool = False) -> None:
            if self.click(*screen.at(*T.CLOSE), f"close My Miscrits ({why})"):
                mem.keep_more = again
                self._team_done()

        if mem.team_hands:
            # Left on page 3 by hand, it hid Cryptile on page 1, and a level 6 Squibee was
            # picked (2026-12-16). Opened afresh, the list starts at page 1.
            mem.team_hands = False
            close("it may be on any page: starting over", again=True)
            return
        if len(team) != len(T.TEAM_DROP):  # a name not read would shift the slot numbers
            mem.team_short += 1
            if mem.team_short <= TEAM_LOOKS:
                self.wait("not all four team names read yet")
            else:
                close("the team can't be read")
            return
        self._note_evolved(team)
        capped = [self._line(n) for n, e in self.state.owned.items() if (e.get("level") or 0) >= T.LEVEL_CAP]
        free = T.free_slots(team, capped, self._line)
        # Names asked for with --keep also take the slots of miscrits nobody asked for.
        asked = [self._line(k) for k in self.config.keep]
        there = [self._line(c.name) for c in team]
        missing = [k for k in asked if not T.named(k, capped + there)]
        soft = [i for i in range(1, len(team)) if i not in free and not T.named(there[i], asked)][: max(0, len(missing) - len(free))]
        look = (tuple(c.name for c in team), len(mem.captured))
        if not free and not soft and not mem.team_want and mem.team_scanned:
            close("everyone on the team still earns XP")
            return
        if look == mem.team_settled:
            close("nobody better on the bench")
            return
        want, slot = mem.team_want[0] if mem.team_want else (None, 0)
        card = want and next(
            (c for c in bench if T.named(c.name, (want.name,)) and c.level == want.level
             and (c.rating is None or c.rating == want.rating)), None
        )
        mem.team_bench[mem.team_pages] = bench
        shown = tuple(c.name for c in bench)
        if not card:
            if not T.last_page(screen.lines) and mem.team_pages < LIST_MAX_PAGES:
                if shown != mem.team_seen:
                    if self.click(*screen.at(*T.BENCH_NEXT), f"next bench page ({mem.team_pages + 1})"):
                        mem.team_seen, mem.team_stuck = shown, 0
                        mem.team_pages += 1
                    return
                if mem.team_stuck < TEAM_LOOKS:
                    mem.team_stuck += 1
                    self.wait("the next bench page isn't up yet")
                    return
            if want:
                mem.team_want, mem.team_tries = [], mem.team_tries + 1
                if mem.team_tries >= TEAM_LOOKS:
                    mem.team_settled, mem.team_tries = look, 0
                close(f"{want.name} wasn't found again")
                return
            taken = capped + [self._line(c.name) for i, c in enumerate(team) if i not in free]
            cards = [c for page in mem.team_bench.values() for c in page]
            for c in cards:  # a rating is missed now and then
                c.rating = c.rating or self.state.owned.get(c.name, {}).get("rating")
            mem.team_scanned = True
            for i in [*free, *soft]:  # all the slots from one read of the bench
                pick = T.best_card(cards, taken, self.config.keep, self._line)
                if pick is None or i in soft and not T.named(self._line(pick.name), missing):
                    break
                mem.team_want.append((pick, i))
                taken.append(self._line(pick.name))
            for i in range(1, len(team)):  # the further trained copy is the one to finish
                if i not in free and i not in [slot for _, slot in mem.team_want]:
                    twin = T.further_copy(team[i], cards, self._line)
                    if twin:
                        mem.team_want.append((twin, i))
            if not mem.team_want:
                mem.team_settled = look
                close("nobody better on the bench")
                return
            card, slot = mem.team_want[0]
            if not any(c is card for c in bench):  # on an earlier page, and there's only a way forward
                close(f"going back for {card.name}", again=True)
                return
        if self._swap(screen, team, card, slot):
            mem.team_want = mem.team_want[1:]
            mem.keep_more = True
            mem.team_tries = mem.team_tries + 1 if look == mem.team_look else 0
            mem.team_look = look
            if mem.team_tries >= TEAM_LOOKS:  # the drops don't take
                mem.team_settled, mem.team_tries = look, 0

    def _outgrown(self, name: str) -> bool:
        """Its final form is already owned at the level cap (a Dark Quirk, with a level 35 Dark
        Subterhuge): more XP only makes a second copy."""
        later = T.later_forms(name)
        return bool(later) and any(
            (entry.get("level") or 0) >= T.LEVEL_CAP and T.named(owned, later[-1:]) for owned, entry in self.state.owned.items()
        )

    def _family(self) -> tuple[str, ...]:
        """The kept names, each with what it evolves into: at level 30 Wriggledon became
        Weylani, and a miscrit nobody named went to the bench."""
        return tuple(dict.fromkeys(n for k in self.config.keep for n in self._forms(k)))

    def _forms(self, name: str) -> tuple[str, ...]:
        """name and what it evolves into: from the table, and as seen in Level Up cards."""
        forms = [name, *T.later_forms(name)]
        for old, new in self.state.evolved.items():  # in the order they were seen
            if T.named(old, forms) and new not in forms:
                forms.append(new)
        return tuple(forms)

    def _swap(self, screen: S.Screen, team: list[T.Card], card: T.Card, slot: int) -> bool:
        out = team[slot]
        swap = f"{card.name} (level {card.level}) in for {out.name} (level {out.level})"
        if not self.drag((card.x, card.y), screen.at(*T.TEAM_DROP[slot]), swap, T.DRAG_MS):
            return False
        self.mem.team_dropped = True
        self.mem.swaps.append(swap)
        return True

    def _team_done(self) -> None:
        # after a kept miscrit goes back, look again: another may still be on the bench
        self.mem.rotate_check, self.mem.keep_more = self.mem.keep_more, False
        self.mem.team_dropped = False
        self.mem.team_pages, self.mem.team_seen = 0, None
        self.mem.team_reads, self.mem.team_best = {}, {}
        self.mem.team_bench, self.mem.team_short, self.mem.team_stuck = {}, 0, 0

    def on_battle(self, screen: S.Screen, shot: Capture) -> None:
        if not self.mem.in_battle:
            self._start_battle(screen)
        self.mem.turn_passed = True
        self.wait("opponent's turn or animation")

    def on_battle_turn(self, screen: S.Screen, shot: Capture) -> None:
        if not self.mem.in_battle:
            self._start_battle(screen)
            if self.config.capture and not self.state.collection_read:
                self.say("     no capture this battle: the whole collection hasn't been read yet")
        mem = self.mem
        if not mem.turn_passed and mem.moved_at and self.clock() - mem.moved_at < TURN_TIMEOUT_S:
            self.wait("the last move is still playing out")
            return
        b = S.battle(screen)
        self._note_hp(b)
        self._record_damage(b)
        self._note_rating(b)
        if self._hp_unread(b):
            self.wait("the enemy's HP isn't read yet")
            return
        # The 4th ability can sit where the overworld has Get Miscrits. The guard refuses it
        # there, so leave it off the menu instead of asking again and again.
        abilities = {
            self._ability(ln.text): ln for ln in b["abilities"]
            if not in_no_click_zone(*ln.center, screen.width, screen.height)
        }  # fmt: skip
        menu = [{"id": f"ability:{name}", "does": f"use {name}"} for name in abilities]
        if self._may_capture(b):
            menu.append({"id": "capture", "does": f"free capture attempt, {b['capture_chance']}% chance"})
        if not menu:
            self.wait("no ability buttons read")
            return
        state = {
            "enemy": b["enemy"], "enemy_hp": b["enemy_hp"], "my_miscrit": b["mine"], "my_hp": b["my_hp"],
            "capture_chance": b["capture_chance"], "capture_at": self.config.capture_at,
            "already_owned": self.state.owns(b["enemy"]),
            "damage_vs_this_enemy": {n: self.state.average(n, b["enemy"]) for n in abilities},
            "damage_vs_any": {n: self.state.average(n) for n in abilities},
        }  # fmt: skip
        hunt = self._hunt(b, list(abilities))
        if hunt == "capture" and "capture" not in [m["id"] for m in menu]:
            menu.append({"id": "capture", "does": "free capture attempt: any attack would knock it out"})
        untried = None if hunt or any(m["id"] == "capture" for m in menu) else self._untried(b, list(abilities)) or self._fresh(b, list(abilities))
        if hunt:
            choice, reason, source = hunt, f"looks like an {mem.prize}: catch it" if mem.prize else "a species we don't own: catch it before it faints", "rules"
        elif untried:
            choice, reason, source = f"ability:{untried}", "no damage record yet: measure it", "explore"
        elif self._clear_best(b, list(abilities), menu):
            choice, reason, source = self.default_choice(state, menu), "best damage on this enemy", "rules"
        else:
            choice, reason, source = self.decide(state, menu, shot)
        self.entry.update(decision={
            "choice": choice, "reason": reason, "by": source, "state": state, "menu": [m["id"] for m in menu],
        })  # fmt: skip
        if choice == "capture":
            if self.click_line(b["capture"], "Capture!"):
                self.mem.capture_used = True
                self.mem.last_move = None
                self._moved()
            return
        name = choice.removeprefix("ability:")
        if self.click_line(abilities[name], name):
            self.mem.last_move = {"enemy": b["enemy"], "ability": name, "hp_before": b["enemy_hp"]}
            self.mem.tried.add((b["enemy"], name))
            self._moved()

    def on_overworld(self, screen: S.Screen, shot: Capture) -> None:
        mem = self.mem
        mem.in_battle = False
        # Walking into someone opens their dialogue, which covers the map and stops all walking:
        # the Cave Guard ended a run after 274 wins (day-3, 2026-12-16).
        leave = screen.find(r"^leave$", (0.2, 0.2, 0.9, 0.7))
        if leave:
            if mem.search:
                mem.cold.append(mem.search[:2])
                mem.search = None
            self.click_line(leave, "Leave (a dialogue)")
            return
        if mem.train_check:
            button = screen.find(r"^train$", (0.3, 0.0, 0.6, 0.1))
            if button:
                mem.train_at, mem.no_train = None, 0
                self.click_line(button, "Train")
                if self.config.dry_run:  # the panel won't open: don't ask again every step
                    mem.train_check = False
                return
            # The map shows up before its top bar does. Giving up on the first look skipped 14
            # trainings in one run (hunt-6, 2026-12-15).
            if mem.train_at is None:
                mem.train_at = self.clock()
            if self.clock() - mem.train_at < OPEN_WAIT_S:
                self.wait("no Train button read yet")
                return
            mem.train_at, mem.no_train = None, mem.no_train + 1
            if mem.no_train >= NO_TRAIN_TRIES:  # don't hang on it; the next win asks again
                mem.train_check, mem.no_train = False, 0
        if self._budget_spent():  # no rotating or claiming after the last battle
            return
        if mem.opened_at is not None and self.clock() - mem.opened_at < OPEN_WAIT_S:
            self.wait("a panel is opening")  # the Questboard says Loading... for about 1 s
            return
        mem.opened_at = None
        if mem.rotate_check:
            mem.opened_at = self.clock()
            if self.click(*screen.at(*T.OPEN), "My Miscrits (team rotation)"):
                mem.team_hands = False
            if self.config.dry_run:
                mem.rotate_check = False
            return
        if self.atlas and self._travel(shot):
            return
        if mem.quest_check:
            mem.opened_at = self.clock()
            self.click(*screen.at(*S.QUESTBOARD), "Questboard (claim finished chapters)")
            if self.config.dry_run:
                mem.quest_check = False
            return
        if mem.search:
            x, y, t = mem.search
            if self.clock() - t < SEARCH_TIMEOUT_S:
                self.wait("walking to the search spot")
                return
            mem.cold.append((x, y))  # no battle started: that spot is on cooldown
            mem.search = None
        if self.roam and self._roam(shot):
            return
        self._search(screen, shot)

    def _roam(self, shot: Capture) -> bool:
        """Walk to new ground every few wins, or back to the easy clearing when the fighter is
        low. False to go on searching: there's nowhere to go, or this isn't Mount Gemma."""
        mem, hp = self.mem, self.mem.hp
        low = bool(hp) and 100 * hp[0] < ROAM_HP * hp[1]
        if mem.roaming is None and not low and mem.wins - mem.roam_wins < self.config.roam:
            return False
        here = self.roam.locate(shot.png)
        if here is None:
            mem.roaming, mem.roam_wins = None, mem.wins
            return False
        self.entry["where"] = [here.place, here.x, here.y]
        if low and mem.roaming != "home":
            if apart(here, Where(here.place, *HOME, 0)) < HOME_PX:
                mem.roaming, mem.roam_wins = None, mem.wins
                return False
            mem.roaming, mem.roam_hops, mem.roam_at = "home", 0, None
            self.say("     low HP: walking back to the first clearing")
        elif mem.roaming is None:
            mem.roaming, mem.roam_hops, mem.roam_at = "out", 0, None
        if mem.roam_at is None or apart(mem.roam_at, here) > 8:
            mem.roam_at = here
            self.wait("walking to another patch")
            return True
        self.roam.arrived(here)
        there = mem.roaming == "out" and not self.roam.again and self.roam.is_new(here)
        step = None
        if not there and mem.roam_hops < MAX_HOPS:
            step = self.roam.homeward(here) if mem.roaming == "home" else self.roam.outward(here)
        if step is None:
            self.roam.settle(here)
            self.say(f"     now at {here.x}, {here.y} on the mountain")
            mem.roaming, mem.roam_wins, mem.cold = None, mem.wins, []
            return False
        mem.roam_hops += 1
        mem.roam_at = None
        self.click(*step, f"the ground ({'back to the first clearing' if mem.roaming == 'home' else 'to new ground'})")
        return True

    # -- the healing trip ---------------------------------------------------------------

    def _note_hp(self, b: dict) -> None:
        """Keep the fighter's HP, and plan a trip if it's low or another miscrit had to step in."""
        mem, mine, hp = self.mem, b["mine"], b["my_hp"]
        if not self.config.heal_at or not mine or not hp or not hp[1]:
            return
        if mem.fighter is None:
            mem.fighter = mine
        same = difflib.SequenceMatcher(None, mine.casefold(), mem.fighter.casefold()).ratio() > 0.7
        if same:
            mem.hp = hp
        mem.hurt = mem.hurt or not same or 100 * hp[0] < self.config.heal_at * hp[1]

    def _travel(self, shot: Capture) -> bool:
        """Keep track of where the player is, and take the next step of a healing trip.
        False if there's nothing to do: the player is where the search spots are."""
        mem, before = self.mem, self.mem.here
        here = mem.here = self.atlas.locate(shot.png)
        if here is None:
            if not (mem.trip or mem.hurt):
                return False
            mem.lost += 1
            if mem.lost == 1:
                mem.lost_at = self.clock()
            if mem.lost >= MAX_LOST and self.clock() - mem.lost_at >= LOST_S:
                if mem.trip is None and not mem.losses:
                    # No known way to the healer from here. The fighter wins HP back as it
                    # plays, and the rest of the team can step in, so go on until a loss.
                    mem.hurt, mem.lost = False, 0
                    self.say("     no known way to the healer from here: playing on")
                    return False
                mem.stop = "hurt, and lost on the way to the healer" if mem.hurt else "lost on the way back"
            self.wait("no known view here yet")
            return True
        mem.lost = 0
        self.entry["where"] = [here.place, here.x, here.y]
        if mem.trip is None:
            if mem.hurt and mem.no_heal:
                mem.stop = "the last visit to the healer didn't heal the fighter"
                self.wait(mem.stop)
                return True
            if mem.hurt:
                mem.trip, mem.heal_clicked = "to heal", False
                if here.place == travel.FOREST:
                    mem.trip_home = (here.x, here.y)
            elif here.place != travel.FOREST:
                mem.trip = "back"  # it wandered out, or the run started here
            else:
                return False
            mem.search = None
        elif before and before.place == here.place and abs(before.x - here.x) + abs(before.y - here.y) > 8:
            self.wait("walking")
            return True
        back = mem.trip == "back"
        if back and here.place == travel.FOREST:
            home = mem.trip_home or (self.atlas.nodes[travel.SPOTS].x, self.atlas.nodes[travel.SPOTS].y)
            step = self.atlas.toward(here, home)
            if step is None:
                mem.trip, mem.search = None, None
                mem.cold = []
                return False
            self.click(*step, "the ground (back to the search spots)")
            return True
        door = {
            (travel.FOREST, False): "to the kingdom", (travel.KINGDOM, False): "to the chapel",
            (travel.TEMPLE, False): "the healer", (travel.TEMPLE, True): "to the kingdom",
            (travel.KINGDOM, True): "to the forest",
        }[here.place, back]  # fmt: skip
        spot = travel.DOORS[here.place, door]
        step = self.atlas.toward(here, spot.near) if spot.near else None
        if step:
            self.click(*step, f"the ground ({door})")
        else:
            self.click(*travel.on_screen(here, spot.at, hop=False), door)
        return True

    def on_healer(self, screen: S.Screen, shot: Capture) -> None:
        mem = self.mem
        text = " ".join(ln.text for ln in screen.lines if ln.x > 0.6 * screen.width and ln.y > 0.28 * screen.height)
        self.entry["healer"] = text[:300]
        heal = screen.find(r"^heal my miscrits$")
        if heal and mem.trip == "to heal" and not mem.heal_clicked:
            if not re.search(r"for\s*10\s*virtue", text, re.IGNORECASE):
                mem.stop = "the healer's price isn't 10 Virtue any more"
                self.wait(mem.stop)
            elif self.click_line(heal, "Heal My Miscrits (10 Virtue)"):
                mem.heal_clicked = True
            return
        if mem.heal_clicked and mem.trip == "to heal":
            mem.trip, mem.hurt, mem.check_heal = "back", False, True
            mem.heals += 1
            self.notify("Healed the team", f"Trip {mem.heals} to the healer")
        self._dismiss(screen, r"^leave\W*$|^goodbye\W*$", "Leave the healer")

    def _budget_spent(self) -> bool:
        mem, c = self.mem, self.config
        if c.battles and mem.battles >= c.battles:
            mem.stop = f"done: {mem.battles} battles"
        elif c.minutes and self.clock() - mem.started >= c.minutes * 60:
            mem.stop = f"done: {c.minutes:g} minutes"
        else:
            return False
        self.wait(mem.stop)
        return True

    def on_loading(self, screen: S.Screen, shot: Capture) -> None:
        self.wait("loading")

    def on_unknown(self, screen: S.Screen, shot: Capture) -> None:
        # A popup the agent has no rule for. If it stays, and it has one plain button, press it.
        if self.mem.unknown >= UNKNOWN_DISMISS_AFTER:
            buttons = screen.find_all(DISMISS)
            if len(buttons) == 1:
                self.click_line(buttons[0], f"{buttons[0].text} (unfamiliar screen)")
                return
        self.wait("unknown screen")

    def _scan(self, screen: S.Screen) -> None:
        """Page through the Train panel's list with its ▼ button, noting every miscrit, then
        go back up. Training waits for the sweep that follows: it re-sorts the list by level,
        which would make a scan skip a row. Bench miscrits can be READY with no glow on Train."""
        self.mem.scanned = True
        down = screen.at(*S.LIST_DOWN)
        rows = S.collection_rows(screen)
        seen = {r.name for r in rows if r.name}
        ready = {ln.text for ln in S.ready_rows(screen)}
        self.entry.update(action="scan collection", point=[round(down[0]), round(down[1])])
        pages, shown, end = 0, S.bench_page(rows), S.list_ended(rows)
        try:
            while not self.config.dry_run and not end and pages < LIST_MAX_PAGES:
                self.bridge.click(*down)
                pages += 1
                self.sleep(PAGE_SETTLE_S)
                shot = self.bridge.screenshot()
                page = S.classify(self.read(shot.png), shot.width, shot.height)
                if page.state != "train_panel":
                    break  # a card came up, or the panel closed
                rows = S.collection_rows(page)
                for row in rows:
                    if row.name:
                        self.state.saw(row.name, row.level, row.team)
                        seen.add(row.name)
                ready |= {ln.text for ln in S.ready_rows(page)}
                end = S.list_ended(rows) or S.bench_page(rows) == shown
                shown = S.bench_page(rows)
            if end or S.list_ended(S.collection_rows(screen)):
                self.state.collection_read = datetime.now(UTC).isoformat(timespec="seconds")
            self._page(screen, S.LIST_UP, pages)
        except BridgeError as exc:
            self.entry["refused"] = str(exc)
        self.mem.sweep = bool(ready)
        self.entry["scan"] = {"names": len(seen), "pages": pages, "ready": sorted(ready)}

    # -- helpers ------------------------------------------------------------------------

    def _may_capture(self, b: dict) -> bool:
        """The capture rules live here, not in the prompt: a small model ignored them."""
        return self._wanted(b) and (b["capture_chance"] or 0) >= self.config.capture_at

    def _wanted(self, b: dict) -> bool:
        """Is this a species to catch, with the battle's one free attempt still unused?"""
        return bool(
            self.config.capture
            and b["enemy"]
            and b["capture"] is not None
            and not self.mem.capture_used
            and (self.mem.prize or b["enemy"] not in self.mem.captured and not self.state.owns(b["enemy"]))
            and self.state.collection_read is not None  # else a "new" species may be owned
        )

    def _hp_unread(self, b: dict) -> bool:
        """Look again before choosing on a wanted enemy with unread HP: _hunt would use up the one
        free capture at any chance. An Opigum's 56% went that way on "7V/115" (gemma-2)."""
        if b["enemy_hp"] or not self._wanted(b) or self._may_capture(b):
            self.mem.hp_looks = 0
            return False
        self.mem.hp_looks += 1
        return self.mem.hp_looks <= HP_LOOKS

    def _note_rating(self, b: dict) -> None:
        """At full HP the capture chance gives the rating away."""
        hp, name, chance = b["enemy_hp"], b["enemy"], b["capture_chance"]
        if not name or not hp or hp[0] != hp[1] or not chance or self.mem.prize:
            return
        rating = self.state.wild_rating(name, chance)
        if rating:
            self.entry["wild_rating"] = rating
        if self.state.upgrade(name, rating):
            self.mem.prize = rating
            self.say(f"     {name} looks like an {rating} ({chance}% at full HP): catching it")

    def _hunt(self, b: dict, abilities: list[str]) -> str | None:
        """What to do on a species we don't own, or a better copy of one: capture once the chance is good; until then the
        hardest hit it will survive; if every hit would knock it out, capture at any chance, as
        it is free. A level 35 fighter knocked out 50 HP rares in one hit, so nothing was caught."""
        if not self._wanted(b):
            return None
        if self._may_capture(b):
            return "capture"
        power = {n: self.state.average(n, b["enemy"]) or self.state.average(n) for n in abilities}
        hits = {n: p for n, p in power.items() if p and p >= WEAK}
        if not hits:
            return None  # nothing measured yet
        hp = b["enemy_hp"][0] if b["enemy_hp"] else 0  # unread: don't risk a hit
        safe = [n for n, p in hits.items() if p * MARGIN < hp]
        return f"ability:{max(safe, key=hits.get)}" if safe else "capture"

    def _moved(self) -> None:
        self.mem.moved_at = self.clock()
        self.mem.turn_passed = False

    def _start_battle(self, screen: S.Screen) -> None:
        b = S.battle(screen)
        self.entry["battle_start"] = {k: b[k] for k in ("enemy", "enemy_hp", "mine", "my_hp")}
        self._note_hp(b)
        if self.mem.check_heal and b["my_hp"]:
            self.mem.check_heal = False
            if self.mem.hurt:
                self.mem.no_heal = True
        self.mem.in_battle = True
        self.mem.capture_used = False
        self.mem.hp_looks = 0
        self.mem.prize, self.mem.card_noted = None, False
        self.mem.last_move = None
        self.mem.search = None
        self.mem.cold = []
        self.mem.moved_at = None
        self.mem.turn_passed = True

    def _ability(self, text: str) -> str:
        """One name per ability, though the OCR reads MIGHTY BASH as MGHTY BASH at times."""
        name = " ".join(text.upper().split())
        known = self.mem.abilities + [a for hits in self.state.damage.values() for a in hits]
        match = difflib.get_close_matches(name, known, n=1, cutoff=0.8)
        if match:
            return match[0]
        self.mem.abilities.append(name)
        return name

    def _untried(self, b: dict, abilities: list[str]) -> str | None:
        """An ability to measure on this enemy, or None. In code, because the model picked the
        one recorded ability 147 times out of 147. Each is tried once per enemy species and
        run, at the enemy's full HP (a knockout measures little) and with my HP over half.
        One that does next to nothing everywhere (BASTION only raises defense) is left out."""
        enemy, hp, mine = b["enemy"], b["enemy_hp"], b["my_hp"]
        if not enemy or not hp or hp[0] < hp[1] or not mine or 2 * mine[0] < mine[1]:
            return None
        for name in abilities:
            if (enemy, name) in self.mem.tried or self.state.average(name, enemy) is not None:
                continue
            overall = self.state.average(name)
            if overall is None or overall >= WEAK:
                return name
        return None

    def _fresh(self, b: dict, abilities: list[str]) -> str | None:
        """When nothing measured on this enemy does damage, an ability not yet measured on it,
        at any HP; else None. A bench miscrit that comes in mid-battle has no record, and one
        stat move read as 0 damage was the best known, so it was used until the run stopped."""
        enemy = b["enemy"]
        known = [a for a in (self.state.average(n, enemy) for n in abilities) if a is not None]
        if not enemy or not known or max(known) >= WEAK:
            return None
        for name in abilities:
            overall = self.state.average(name)
            if self.state.average(name, enemy) is None and (enemy, name) not in self.mem.tried:
                if overall is None or overall >= WEAK:
                    return name
        return None

    def _clear_best(self, b: dict, abilities: list[str], menu: list[dict]) -> bool:
        """An ability has a good record on this enemy, so the best one is a lookup. Asking the
        model took about 4 s a turn, and it named the highest number all 147 times."""
        if not b["enemy"] or self.config.vision or any(m["id"] == "capture" for m in menu):
            return False
        return any((self.state.average(n, b["enemy"]) or 0) >= WEAK for n in abilities)

    def _record_damage(self, b: dict | None) -> None:
        move = self.mem.last_move
        if not move or not move["hp_before"]:
            return
        if b is None:  # the battle ended: the last move knocked the enemy out
            after = 0
        elif b["enemy_hp"] and b["enemy"] == move["enemy"]:
            after = b["enemy_hp"][0]
        else:
            return
        damage = move["hp_before"][0] - after
        if damage < 0:  # the enemy healed, or its HP was misread: not the move's doing
            self.mem.last_move = None
            return
        if damage:  # the fight moves on, so the same move again isn't a stuck loop
            self.mem.repeat = ("", 0)
        hit = {"enemy": move["enemy"], "ability": move["ability"], "damage": damage}
        self.mem.damage.append(hit if after else {**hit, "knockout": True})
        if move["enemy"] and after:
            self.state.hit(move["enemy"], move["ability"], damage)
        elif move["enemy"]:
            self.state.knockout(move["enemy"], move["ability"], move["hp_before"])
        self.mem.last_move = None

    def default_choice(self, state: dict, menu: list[dict]) -> str:
        ids = [m["id"] for m in menu]
        if "capture" in ids:
            return "capture"
        abilities = [i for i in ids if i.startswith("ability:")]
        for enemy in (state["enemy"], None):
            scored = [(self.state.average(i.removeprefix("ability:"), enemy), i) for i in abilities]
            scored = [(s, i) for s, i in scored if s is not None]
            if scored:
                return max(scored)[1]
        return abilities[0] if abilities else ids[0]

    def decide(self, state: dict, menu: list[dict], shot: Capture) -> tuple[str, str, str]:
        fallback = self.default_choice(state, menu)
        if self.config.model == "none":
            return fallback, "rules only (--model none)", "rules"
        ids = [m["id"] for m in menu]
        try:
            reply = self.ask(
                self.config.model,
                SYSTEM,
                json.dumps({"state": state, "menu": menu}),
                menu_schema(ids),
                images=[shot.png] if self.config.vision else None,
            )
        except ollama.OllamaError as exc:
            return fallback, f"model failed ({exc}); used the rules", "rules"
        action = reply.get("action") if isinstance(reply, dict) else None
        if action not in ids:
            return fallback, f"model chose {action!r}, not on the menu; used the rules", "rules"
        return action, str(reply.get("reason", ""))[:200], self.config.model

    def _spots(self, png: bytes, player: tuple[float, float]) -> list[tuple[float, float]]:
        """Every object that stands out from the grass, in random order: rocks, logs, flowers
        and glows have their own miscrits, and the nearest first kept to the same few stumps."""
        found = spots.objects(png, player)
        random.shuffle(found)
        return found

    def _search(self, screen: S.Screen, shot: Capture) -> None:
        player = screen.at(*S.PLAYER)
        found = [
            c for c in self._spots(shot.png, player)
            if (c[0] - player[0]) ** 2 + (c[1] - player[1]) ** 2 > 50**2
            and all((c[0] - x) ** 2 + (c[1] - y) ** 2 > 30**2 for x, y in self.mem.cold)
        ]  # fmt: skip
        hovered = []
        for x, y in found[:SPOT_TRIES]:
            hovered.append([round(x), round(y)])
            if self.config.dry_run:
                continue
            try:
                self.bridge.move(x, y)
            except HeldUp:
                raise
            except BridgeError as exc:  # something lies over that point: try the next one
                self.entry["refused"] = str(exc)
                continue
            self.sleep(HOVER_S)
            after = self.bridge.screenshot()
            tips = [ln for ln in self.read(after.png) if "search for miscrit" in ln.text.lower()]
            if any(abs(t.center[0] - x) < 200 and abs(t.center[1] - y) < 120 for t in tips):
                self.entry["hovered"] = hovered
                self.mem.no_spot = 0
                if self.click(x, y, "search spot"):
                    self.mem.search = (x, y, self.clock())
                return
        self.entry["hovered"] = hovered
        self.mem.cold = []  # the view is about to change
        self.mem.no_spot += 1
        if self.mem.no_spot >= MAX_NO_SPOT:
            self.mem.stop = f"stuck: no search spot found {MAX_NO_SPOT} times in a row"
            return
        key = random.choice("wasd")
        self.entry.update(action=f"explore: {key} x6", why="no search spot found nearby")
        if not self.config.dry_run:
            self.bridge.key([key] * 6, interval_ms=120)
            self.entry.pop("refused", None)  # a spot under the panel was skipped, but this did go through


def default_run_dir() -> Path:
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%MZ")
    return Path("runs") / f"{stamp}-agent"


@contextmanager
def keep_awake(enabled: bool = True) -> Iterator[None]:
    """Hold off display and system sleep while playing: a locked screen can't be captured."""
    proc = None
    if enabled:
        try:
            proc = subprocess.Popen(
                ["caffeinate", "-dims", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )  # fmt: skip
        except OSError:
            proc = None
    try:
        yield
    finally:
        if proc:
            proc.terminate()


def play(bridge: Bridge, config: Config) -> dict[str, Any]:
    notifier = Notifier(config.notify)  # a bad --notify fails here, before any input
    atlas = None
    if config.heal_at:
        atlas = travel.Atlas(grown=config.state_path.parent / "atlas" if config.state_path else None)
    roam = None
    if config.roam:
        grown = config.state_path.parent / "atlas-gemma" if config.state_path else None
        roam = Roam(travel.Atlas(ROAM_FOLDER, grown=grown))
    agent = Agent(bridge, config, notify=notifier.send if config.notify else None, atlas=atlas, roam=roam)
    if config.dry_run:
        return agent.run()
    bridge.hold, panel = control.start(bridge.window_name)
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # end tidily: save, then stop
    try:
        with keep_awake():
            return agent.run()
    finally:
        panel.terminate()
