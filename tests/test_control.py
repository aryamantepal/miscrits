import pytest

from screenbridge.bridge import Bridge
from screenbridge.control import AWAY_S, MOUSE_NOTE, STILL_S, Hold, HeldUp, StopRequested, note_file


class World:
    """A fake game, mouse and clock. script: {second: function to run then}."""

    def __init__(self, tmp_path, script=None):
        self.now, self.front, self.at, self.bot = 0.0, True, (100.0, 100.0), (100.0, 100.0)
        self.script = dict(script or {})
        self.hold = Hold(
            tmp_path / "control", lambda: self.front, lambda: self.at, lambda: self.bot,
            clock=lambda: self.now, sleep=self.sleep, say=lambda s: None,
        )  # fmt: skip

    def sleep(self, s):
        self.now += s
        assert self.now < 100, "never came back"
        for when in [w for w in self.script if w <= self.now]:
            self.script.pop(when)()


def test_nothing_holds_the_bot_up_while_the_game_is_in_front(tmp_path):
    w = World(tmp_path)
    assert w.hold.wait() is False and w.now == 0


def test_leaving_the_game_pauses_until_resume_is_pressed(tmp_path):
    w = World(tmp_path)
    w.hold.wait()
    w.front = False
    w.script[30] = lambda: setattr(w, "front", True)  # coming back to play by hand isn't Resume
    w.script[50] = lambda: w.hold.set("run")
    assert w.hold.wait() is True
    assert w.now >= 50


def test_a_moment_out_of_front_is_not_leaving(tmp_path):
    w = World(tmp_path)
    w.hold.wait()
    w.front = False
    w.script[AWAY_S / 2] = lambda: setattr(w, "front", True)
    assert w.hold.wait() is False and w.hold.word() == "run"


def test_a_new_run_may_bring_the_game_up_once(tmp_path):
    w = World(tmp_path)
    w.front = False
    assert w.hold.wait() is False


def test_stop_ends_it_even_while_paused(tmp_path):
    w = World(tmp_path)
    w.hold.set("pause")
    w.script[5] = lambda: w.hold.set("stop")
    with pytest.raises(StopRequested):
        w.hold.wait()


def test_it_waits_for_a_hand_on_the_mouse_to_rest(tmp_path):
    w = World(tmp_path)
    w.at = (400.0, 400.0)
    w.script[2] = lambda: setattr(w, "at", (500.0, 400.0))
    assert w.hold.wait() is True
    assert w.now >= 2 + STILL_S
    assert w.hold.wait() is False  # the cursor may stay where the hand left it
    w.bot = w.at = (200.0, 200.0)  # the bot moves it
    assert w.hold.wait() is False
    w.at = (600.0, 600.0)  # and the hand again
    assert w.hold.wait() is True


def test_stop_works_with_a_hand_still_on_the_mouse(tmp_path):
    w = World(tmp_path)
    w.at = (400.0, 400.0)
    w.script[1] = lambda: w.hold.set("stop")
    with pytest.raises(StopRequested):
        w.hold.wait()
    assert w.now < 2


def test_input_planned_before_a_pause_is_dropped(tmp_path, monkeypatch):
    w = World(tmp_path)
    monkeypatch.setattr("screenbridge.permissions.require_accessibility", lambda: None)
    bridge = Bridge("Game")
    bridge.hold = w.hold
    monkeypatch.setattr(bridge, "window", lambda: pytest.fail("it must not touch the window"))
    w.at = (400.0, 400.0)
    with pytest.raises(HeldUp):
        bridge.click(1, 1)


def test_the_panel_is_told_when_the_bot_waits_for_the_mouse(tmp_path):
    w = World(tmp_path)
    w.at = (400.0, 400.0)
    seen = []
    w.script[1] = lambda: seen.append(note_file(w.hold.path).read_text())
    assert w.hold.wait() is True
    assert seen == [MOUSE_NOTE] and not note_file(w.hold.path).exists()


def test_a_resume_is_noted_so_the_team_is_checked_again(tmp_path):
    w = World(tmp_path)
    w.hold.set("pause")
    w.script[5] = lambda: w.hold.set("run")
    assert not w.hold.resumed
    w.hold.wait()
    assert w.hold.resumed
