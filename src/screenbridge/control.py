"""Let the person at the Mac stop the bot: a small Pause / Stop panel, and manners.

The bot used to pull the game to the front before every step, so leaving it took many tries.
With a Hold on the bridge, the bot:
- pauses when the game stops being the front app, and never brings it back by itself;
- waits while somebody is moving the mouse;
- follows the panel's Pause, Resume and Stop buttons.

The panel is a separate process (AppKit needs its own main thread). The two talk through a
small file: "run", "pause" or "stop". A second one, note_file(), tells the panel what the bot
is waiting for.
"""

import math
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from .errors import BridgeError

AWAY_S = 2.0  # not in front for this long: the person left (a load or a busy game is shorter)
STILL_S = 3.0  # the mouse has to rest this long before the bot takes it back
HAND_PX = 25.0  # further than this from where the bot left the cursor: a hand moved it
POLL_S = 0.1


MOUSE_NOTE = "Waiting for your mouse"


def note_file(path: Path) -> Path:
    return path.with_suffix(".note")


class HeldUp(BridgeError):
    """The bot had to wait before this input, so the screen it was based on is old."""


class StopRequested(KeyboardInterrupt):
    """The Stop button."""


class Hold:
    def __init__(
        self, path: Path, in_front: Callable[[], bool], cursor: Callable[[], tuple[float, float]],
        left_at: Callable[[], tuple[float, float] | None], clock=time.monotonic, sleep=time.sleep, say=print,
    ):  # fmt: skip
        self.path, self.in_front, self.cursor, self.left_at = path, in_front, cursor, left_at
        self.clock, self.sleep, self.say = clock, sleep, say
        self.seen_front = False  # until then the bridge may bring the game up: the run was just started
        self.rested: tuple[float, float] | None = None
        self.resumed = False  # a pause ended: the person may have changed things in the game
        self.set("run")

    def set(self, word: str) -> None:
        new = self.path.with_suffix(".new")
        new.write_text(word)
        new.replace(self.path)

    def word(self) -> str:
        try:
            return self.path.read_text().strip()
        except OSError:
            return "run"

    def wait(self) -> bool:
        """Return once the bot may go on; True if it had to wait."""
        waited = self._mouse()
        if self._left():
            self.set("pause")
        word = self.word()
        if word == "pause":
            waited = True
            self.say("     paused: press Resume on the panel to go on")
            while (word := self.word()) == "pause":
                self.sleep(POLL_S)
            self.resumed = True
            self.seen_front = False  # Resume was pressed: the game may come up again
            self.rested = self.cursor()
            self.say("     resumed" if word != "stop" else "     stopping")
        if word == "stop":
            raise StopRequested
        return waited

    def _left(self) -> bool:
        if self.in_front():
            self.seen_front = True
            return False
        if not self.seen_front:
            return False
        end = self.clock() + AWAY_S
        while self.clock() < end:
            if self.word() != "run":
                return False
            self.sleep(POLL_S)
            if self.in_front():
                return False
        return True

    def _mouse(self) -> bool:
        home = self.rested or self.left_at()
        at = self.cursor()
        if self.rested is not None and self.left_at() is not None and math.dist(at, self.left_at()) <= HAND_PX:
            self.rested = None  # the bot has moved the cursor since
            return False
        if home is None or math.dist(at, home) <= HAND_PX:
            return False
        since = self.clock()
        self.say("     waiting: the mouse is in use")
        note = note_file(self.path)
        note.write_text(MOUSE_NOTE)
        try:
            while self.word() == "run" and self.clock() - since < STILL_S:
                self.sleep(POLL_S)
                now = self.cursor()
                if math.dist(now, at) > 2:
                    at, since = now, self.clock()
        finally:
            note.unlink(missing_ok=True)
        self.rested = at
        return True


def start(app: str, say=print) -> tuple[Hold, subprocess.Popen]:
    """A Hold for the app, and the panel that steers it."""
    from . import events, window

    def in_front() -> bool:
        found = window.running_app(app)
        if found is None:
            return True  # the game is gone: let the bridge report that
        pid = int(found.processIdentifier())
        return window.is_frontmost(pid) and window.pick_window(window.on_screen_windows(), app, "app") is not None

    path = Path(tempfile.mkdtemp(prefix="screenbridge-")) / "control"
    hold = Hold(path, in_front, events.cursor, lambda: events.last_point, say=say)
    panel = subprocess.Popen([sys.executable, "-m", "screenbridge.control", str(path)])
    return hold, panel


def panel_main(path: Path, seconds: float | None = None) -> None:
    import AppKit
    import Foundation
    import objc

    parent = os.getppid()
    began = time.monotonic()

    def put(word: str) -> None:
        new = path.with_suffix(".new")
        new.write_text(word)
        new.replace(path)

    class Panel(AppKit.NSObject):
        def toggle_(self, sender):
            put("run" if path.read_text().strip() == "pause" else "pause")
            self.tick_(None)

        def stop_(self, sender):
            put("stop")
            self.tick_(None)

        def tick_(self, timer):
            if os.getppid() != parent or (seconds and time.monotonic() - began > seconds):
                AppKit.NSApp.terminate_(None)
                return
            try:
                word = path.read_text().strip()
            except OSError:
                return
            try:
                playing = note_file(path).read_text().strip() or "Bot is playing"
            except OSError:
                playing = "Bot is playing"
            self.label.setStringValue_({"run": playing, "pause": "Bot is paused"}.get(word, "Stopping…"))
            self.button.setTitle_("Resume" if word == "pause" else "Pause")

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    screen = AppKit.NSScreen.screens()[0].frame()
    # Bottom left: the bot never needs to click there, on the map or in a battle.
    frame = Foundation.NSMakeRect(screen.origin.x + 12, screen.origin.y + 12, 220, 74)
    style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
    win = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        frame, style, AppKit.NSBackingStoreBuffered, False
    )
    win.setLevel_(AppKit.NSStatusWindowLevel)
    win.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
        | AppKit.NSWindowCollectionBehaviorStationary
    )  # fmt: skip
    win.setHidesOnDeactivate_(False)
    win.setBackgroundColor_(AppKit.NSColor.windowBackgroundColor())
    target = Panel.alloc().init()
    label = AppKit.NSTextField.labelWithString_("Bot is playing")
    label.setFrame_(Foundation.NSMakeRect(12, 48, 196, 18))
    button = AppKit.NSButton.buttonWithTitle_target_action_("Pause", target, objc.selector(target.toggle_, signature=b"v@:@"))
    button.setFrame_(Foundation.NSMakeRect(8, 8, 102, 34))
    stop = AppKit.NSButton.buttonWithTitle_target_action_("Stop", target, objc.selector(target.stop_, signature=b"v@:@"))
    stop.setFrame_(Foundation.NSMakeRect(110, 8, 102, 34))
    for view in (label, button, stop):
        win.contentView().addSubview_(view)
    target.label, target.button = label, button
    win.orderFrontRegardless()
    print(f"panel window {win.windowNumber()}", flush=True)
    Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(0.3, target, "tick:", None, True)
    app.run()


if __name__ == "__main__":
    panel_main(Path(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else None)
