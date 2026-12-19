import itertools
import json

import pytest

from screenbridge.targets.miscrits.screen import Screen
from PIL import Image

from conftest import blank_capture, load_screen
from screenbridge.errors import BridgeError
from screenbridge.ocr import Line
from screenbridge.ollama import OllamaError
from screenbridge.targets.miscrits import guard
from screenbridge.targets.miscrits import screen as S
from screenbridge.targets.miscrits import team as T
from screenbridge.targets.miscrits.agent import Agent, Config
from screenbridge.targets.miscrits.runlog import RunLog
from screenbridge.targets.miscrits.state import State


def ticking(step=100):
    """A clock on which each look is step seconds after the last."""
    return itertools.count(0, step).__next__


class FakeBridge:
    def __init__(self, refuse: bool = False):
        self.clicks: list[tuple[float, float]] = []
        self.scrolls: list[int] = []
        self.drags: list = []
        self.refuse = refuse

    def screenshot(self):
        return blank_capture()

    def click(self, x, y, button="left", count=1):
        if self.refuse:
            raise BridgeError("Refused: test")
        self.clicks.append((round(x), round(y)))

    def move(self, x, y):
        pass

    def key(self, keys, interval_ms=80):
        pass

    def scroll(self, x, y, notches):
        self.scrolls.append(notches)

    def drag(self, x1, y1, x2, y2, button="left", duration_ms=300):
        self.drags.append(((round(x1), round(y1)), (round(x2), round(y2)), duration_ms))


def make_agent(screens, ask=None, refuse=False, state=None, clock=None, notify=None, **config):
    """screens: fixture names, or lists of Lines for made-up screens."""
    queue = [load_screen(n)[0] if isinstance(n, str) else n for n in screens]
    config.setdefault("max_steps", len(queue))
    config.setdefault("scan", False)
    config.setdefault("claim", False)
    bridge = FakeBridge(refuse)
    agent = Agent(
        bridge,
        Config(**config),
        read=lambda png: queue.pop(0),
        ask=ask or (lambda *a, **k: pytest.fail("the model should not be asked")),
        sleep=lambda s: None,
        clock=clock or (lambda: 100.0),
        say=lambda s: None,
        state=state if state is not None else State(collection_read="2026-12-14T15:00:00+00:00"),
        notify=notify,
    )
    return agent, bridge


def center(name, text):
    return tuple(round(v) for v in next(ln for ln in load_screen(name)[0] if ln.text == text).center)


def test_battle_move_comes_from_the_model_menu():
    asked = {}

    def ask(model, system, user, schema, images=None):
        asked.update(user=json.loads(user), schema=schema)
        return {"action": "ability:BRIMSTONE", "reason": "try it"}

    agent, bridge = make_agent(["battle_turn"], ask=ask)
    agent.mem.captured = ["Mech"]
    agent.run()
    assert bridge.clicks == [center("battle_turn", "BRIMSTONE")]
    assert "capture" not in asked["schema"]["properties"]["action"]["enum"]
    assert asked["user"]["state"]["enemy"] == "Mech"


@pytest.mark.parametrize("ask", [
    lambda *a, **k: {"action": "ability:FLY", "reason": "made up"},
    lambda *a, **k: (_ for _ in ()).throw(OllamaError("down")),
])  # fmt: skip
def test_bad_or_missing_model_reply_falls_back_to_rules(ask):
    agent, bridge = make_agent(["battle_turn"], ask=ask)
    agent.mem.captured = ["Mech"]  # so the rules attack instead of capturing
    agent.run()
    assert bridge.clicks == [center("battle_turn", "MGHTY BASH")]
    assert agent.mem.last_move["ability"] == "MGHTY BASH"


def test_free_training_is_clicked_and_paid_panel_is_closed():
    agent, bridge = make_agent(["train_free", "level_up", "train_paid"], model="none")
    agent.run()
    close = tuple(round(v) for v in (S.TRAIN_PANEL_CLOSE[0] * 1354, S.TRAIN_PANEL_CLOSE[1] * 850))
    assert bridge.clicks == [center("train_free", "TRAIN NOW"), center("level_up", "Continue"), close]
    assert agent.mem.trained == 1


def test_the_new_ability_card_over_the_panel_is_dismissed():
    # In the first live run the panel's TRAIN NOW showed through this card, and the
    # agent clicked it 80 times. The card's Continue must win.
    agent, bridge = make_agent(["new_ability"], model="none")
    agent.run()
    assert bridge.clicks == [center("new_ability", "Continue")]


def test_the_same_action_over_and_over_stops_the_agent():
    agent, bridge = make_agent(["quest"] * 8, model="none", clock=ticking())
    result = agent.run()
    assert result["stopped"].startswith("no progress") and len(bridge.clicks) == 6


def test_a_win_counts_and_leads_to_the_train_panel():
    agent, bridge = make_agent(["battle_wait", "win", "overworld"], model="none", battles=5)
    agent.run()
    assert agent.mem.battles == 1 and agent.mem.wins == 1
    assert bridge.clicks[-1] == center("overworld", "Train")


def test_the_agent_stops_after_its_battles():
    agent, bridge = make_agent(["overworld"], model="none", battles=2)
    agent.mem.battles = 2
    result = agent.run()
    assert result["stopped"] == "done: 2 battles" and bridge.clicks == []


def test_a_refused_click_is_logged_and_play_goes_on(tmp_path):
    agent, bridge = make_agent(["quest", "battle_wait"], model="none", refuse=True, run_dir=tmp_path)
    result = agent.run()
    steps = [json.loads(line) for line in (tmp_path / "steps.jsonl").read_text().splitlines()]
    assert steps[0]["refused"] == "Refused: test"
    assert result["stopped"] == "reached the step limit (2)"


def test_dry_run_sends_no_input():
    agent, bridge = make_agent(["battle_turn", "quest"], model="none", dry_run=True)
    agent.run()
    assert bridge.clicks == []


def test_damage_is_recorded_from_the_next_turn():
    agent, _ = make_agent([], model="none")
    agent.mem.last_move = {"enemy": "Mech", "ability": "MIGHTY BASH", "hp_before": (92, 92)}
    agent._record_damage({"enemy": "Mech", "enemy_hp": (29, 92)})
    assert agent.mem.damage == [{"enemy": "Mech", "ability": "MIGHTY BASH", "damage": 63}]


def test_a_knockout_counts_only_when_it_says_something():
    agent, _ = make_agent([], model="none")

    def knock_out(ability, hp):
        agent.mem.last_move = {"enemy": "Mech", "ability": ability, "hp_before": hp}
        agent._record_damage(None)
        return agent.state.average(ability, "Mech")

    assert knock_out("BRIMSTONE", (14, 92)) is None  # it took what was left: no record
    agent.state.hit("Mech", "MGHTY BASH", 66)
    assert knock_out("MGHTY BASH", (14, 92)) == 66
    assert knock_out("MGHTY BASH", (80, 92)) == 73  # at least 80, so the average is too low
    assert knock_out("BRIMSTONE", (92, 92)) == 92
    assert agent.mem.damage[0] == {"enemy": "Mech", "ability": "BRIMSTONE", "damage": 14, "knockout": True}


def at_full_hp(hp="92/92"):
    lines = load_screen("battle_turn")[0]
    return [Line(hp, ln.x, ln.y, ln.w, ln.h) if ln.x > 800 and ln.y < 90 and "/" in ln.text else ln for ln in lines]


def test_unrecorded_abilities_are_measured_at_full_hp_before_the_model_chooses():
    state = State()
    for ability, damage in (("MGHTY BASH", 63), ("BASTION", 0)):
        state.hit("Aebex", ability, damage)
    state.hit("Mech", "MGHTY BASH", 63)
    asked = lambda *a, **k: {"action": "ability:MGHTY BASH", "reason": "best"}  # noqa: E731
    agent, bridge = make_agent([at_full_hp()], ask=asked, state=state, capture=False)
    agent.run()  # BASTION did nothing to Aebex, so it isn't tried on Mech
    assert bridge.clicks == [center("battle_turn", "BRIMSTONE")]
    b = {"enemy": "Mech", "enemy_hp": (92, 92), "my_hp": (166, 168)}
    assert agent._untried(b, ["MGHTY BASH", "BASTION", "BRIMSTONE"]) is None  # once per run
    assert agent._untried(b, ["DEBILITATE"]) == "DEBILITATE"
    assert agent._untried({**b, "enemy_hp": (60, 92)}, ["DEBILITATE"]) is None
    assert agent._untried({**b, "my_hp": (80, 168)}, ["DEBILITATE"]) is None


def test_old_damage_and_max_level_names_are_dropped_from_the_state_file(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"owned": {"MAX LEVEL-": {}, "MAXLEVEL": {}, "Kingly": {"level": 20}},
                                "damage": {"Mech": {"MGHTY BASH": [66, 14]}}, "totals": {"wins": 3}}))  # fmt: skip
    state = State.load(path)
    assert list(state.owned) == ["Kingly"] and state.damage == {} and state.totals == {"wins": 3}
    state.hit("Mech", "MGHTY BASH", 66)
    state.save()
    assert State.load(path).damage == {"Mech": {"MGHTY BASH": [66]}}


def test_ocr_spellings_of_one_ability_share_a_name():
    agent, _ = make_agent([], model="none")
    assert agent._ability("MIGHTY BASH") == agent._ability("MGHTY BASH") == "MIGHTY BASH"


def test_run_log_hides_the_player_name(tmp_path):
    lines = [Line("You Win!", 398, 194, 86, 18), Line("Summary:", 630, 230, 94, 18),
             Line("someplayer", 480, 272, 60, 16), Line("Continue", 646, 638, 64, 16)]  # fmt: skip
    shot = blank_capture()
    log = RunLog(tmp_path)
    log.write(1, shot, S.classify(lines, 1354, 850), {"action": "click Continue"})
    log.close()
    record = json.loads((tmp_path / "steps.jsonl").read_text())
    assert "someplayer" not in json.dumps(record)
    with Image.open(tmp_path / "0001.jpg") as im:
        assert max(im.getpixel((255, 140))) < 30  # the name's box, at half size, is black


def test_species_seen_in_the_train_panel_are_not_captured_again():
    state = State(collection_read="earlier")
    state.saw("Mech")
    agent, bridge = make_agent(["train_select", "battle_turn"], model="none", state=state)
    agent.run()
    assert {"Afterburn", "Stalkra", "Aebex", "Terrapig"} <= set(state.owned)
    assert state.owned["Afterburn"] == {"seen": state.owned["Afterburn"]["seen"], "level": 31, "team": True}
    assert state.owned["Terrapig"]["team"] is False
    assert bridge.clicks[-1] == center("battle_turn", "MGHTY BASH")  # attack, not capture


def test_a_capture_is_remembered_by_the_next_run(tmp_path):
    path = tmp_path / "state.json"
    first, _ = make_agent(["captured"], model="none", state=State.load(path))
    first.run()
    assert State.load(path).captured[0]["name"] == "Mech"
    state = State.load(path)
    state.collection_read = "earlier"  # so only ownership can stop the capture
    second, bridge = make_agent(["battle_turn"], model="none", state=state)
    second.run()
    assert bridge.clicks == [center("battle_turn", "MGHTY BASH")]


def test_damage_carries_over_and_drives_the_rules():
    state = State()
    state.hit("Mech", "BRIMSTONE", 9)
    state.hit("Mech", "MGHTY BASH", 63)
    agent, bridge = make_agent(["battle_turn"], model="none", state=state, capture=False)
    agent.run()
    assert bridge.clicks == [center("battle_turn", "MGHTY BASH")]


TEAM = ["Afterburn", "Ancestrike", "Stalkra", "Aebex"]
DOWN = (round(S.LIST_DOWN[0] * 1354), round(S.LIST_DOWN[1] * 850))
UP = (round(S.LIST_UP[0] * 1354), round(S.LIST_UP[1] * 850))


def panel(*bench, ready=(), fillers=0):
    """A made-up Train panel: the team, then bench rows 47 px apart, then filler rows."""
    lines = [Line("Choose a Miscrit to Train", 344, 168, 170, 18)]
    lines += [Line(name, 404, 196 + 47 * i, 8 * len(name), 12) for i, name in enumerate(TEAM)]
    for i, name in enumerate(list(bench) + [None] * fillers):
        y = 404 + 47 * i
        if name is None:
            lines.append(Line("Capture more Miscrits!", 360, y, 150, 14))
            continue
        lines.append(Line(name, 404, y, 8 * len(name), 12))
        if name in ready:
            lines.append(Line("READY TO TRAIN", 430, y + 22, 92, 12))
    return lines


def test_the_collection_scan_pages_to_the_end_and_back():
    page1 = panel("Dark Flamaroo", "Flintback", "Huffenpuff", "Hydroseal", "Prawnja", "Nero", ready={"Nero"})
    page2 = panel("Nessy", "Rexie", fillers=4)
    state = State()
    agent, bridge = make_agent(["train_select", page1, page2], model="none", state=state, scan=True, max_steps=1)
    agent.run()
    assert bridge.clicks == [DOWN, DOWN, UP, UP]
    assert {"Afterburn", "Blighted Dandylion", "Nero", "Rexie"} <= set(state.owned)
    assert state.owned["Afterburn"]["team"] and not state.owned["Nero"]["team"]
    assert agent.entry["scan"] == {"names": 18, "pages": 2, "ready": ["Aebex", "Nero"]}
    assert agent.mem.sweep and state.collection_read is not None


def test_a_page_that_repeats_ends_the_scan():
    same = panel("Nessy", "Rexie", "Mech", "Vexie", "Whik", "Flue")
    agent, bridge = make_agent([same, same, same], model="none", scan=True, max_steps=1)
    agent.run()
    assert bridge.clicks == [DOWN, UP]
    assert agent.entry["scan"]["pages"] == 1 and not agent.mem.sweep


def test_the_sweep_trains_ready_bench_rows_page_by_page():
    first = panel("Dark Subterhuge", "Terrapig", "Queenie", "Wriggledon", "Dandylion", "Flintback")
    second = panel("Prawnja", "Nero", "Defilio", ready={"Nero"}, fillers=3)
    trained = panel("Nero", "Prawnja", "Defilio", fillers=3)  # trained: it moved, no longer READY
    agent, bridge = make_agent([first, second, trained], model="none")
    agent.mem.scanned, agent.mem.sweep = True, True
    agent.run()
    nero = next(ln for ln in second if ln.text == "Nero")
    close = tuple(round(v) for v in (S.TRAIN_PANEL_CLOSE[0] * 1354, S.TRAIN_PANEL_CLOSE[1] * 850))
    assert bridge.clicks == [DOWN, (round(nero.center[0]), round(nero.y + 1)), close]  # the name's top edge
    assert not agent.mem.sweep and agent.mem.page == 0


def test_a_time_limit_stops_on_the_overworld():
    times = iter([0.0])
    agent, bridge = make_agent(["overworld"], model="none", battles=0, minutes=1,
                               clock=lambda: next(times, 61.0))  # fmt: skip
    result = agent.run()
    assert result["stopped"] == "done: 1 minutes" and bridge.clicks == []


def test_an_unfamiliar_popup_with_one_plain_button_is_dismissed():
    popup = [Line("Something new happened", 500, 300, 200, 20), Line("Here is a reward", 500, 340, 200, 20),
             Line("Well done", 500, 380, 100, 20), Line("Continue", 640, 500, 80, 20)]  # fmt: skip
    agent, bridge = make_agent([popup] * 3, model="none")
    agent.run()
    assert bridge.clicks == [(680, 510)]


def test_an_unfamiliar_popup_with_two_buttons_is_left_alone():
    popup = [Line("Something new happened", 500, 300, 200, 20), Line("Okay", 500, 500, 80, 20),
             Line("Well done", 500, 380, 100, 20), Line("Close", 640, 500, 80, 20)]  # fmt: skip
    agent, bridge = make_agent([popup] * 4, model="none")
    agent.run()
    assert bridge.clicks == []


def test_levels_are_kept_only_when_the_reading_is_sure():
    state = State()
    state.saw("Stalkra", level=1)  # the fixture says "Stalkra is now level 2", without the "!"
    agent, _ = make_agent(["level_up"], model="none", state=state)
    agent.run()
    assert state.level("Stalkra") == 2 and agent.mem.levels == ["Stalkra 2"]
    state.saw("Stalkra", level=30)  # 2 can't follow 30: a misread
    agent, _ = make_agent(["level_up"], model="none", state=state)
    agent.run()
    assert state.level("Stalkra") == 30


def test_notifications_on_start_capture_battles_and_stop(tmp_path):
    sent = []
    agent, _ = make_agent(["battle_turn", "captured", "win", "quest"], model="none", notify_every=1,
                          run_dir=tmp_path, notify=lambda title, body, image: sent.append((title, image)) or [])  # fmt: skip
    agent.run()
    assert [title for title, _ in sent] == ["Miscrits bot started", "New miscrit: Mech (rating A)",
                                            "Miscrits bot: 1 battles", "Daily quest done", "Miscrits bot stopped"]  # fmt: skip
    picture = sent[1][1]
    assert picture == tmp_path / "captured-01-Mech.jpg" and picture.exists()
    assert [image for _, image in sent if image] == [picture]


def test_the_summary_is_saved_after_each_battle(tmp_path):
    agent, _ = make_agent(["battle_wait", "win"], model="none", run_dir=tmp_path, battles=0, max_steps=None)
    agent.config.max_steps = 2
    agent.run()
    assert json.loads((tmp_path / "summary.json").read_text())["battles"] == 1


def test_waiting_through_a_long_turn_is_not_a_stuck_loop():
    agent, bridge = make_agent(["battle_wait"] * 10, model="none")
    result = agent.run()
    assert result["stopped"] == "reached the step limit (10)"


def test_nothing_is_captured_before_the_whole_collection_is_read():
    # The first live run read one page, missed two Mechs further down, and caught a third.
    agent, bridge = make_agent(["battle_turn"], model="none", state=State())
    agent.run()
    assert bridge.clicks == [center("battle_turn", "MGHTY BASH")]


def test_a_scan_cut_short_does_not_count_as_read():
    state = State()
    agent, _ = make_agent(["train_select", load_screen("battle_wait")[0]], model="none", state=state, scan=True,
                          max_steps=1)  # fmt: skip
    agent.run()
    assert state.collection_read is None


def test_hp_with_a_stray_dot_still_records_damage():
    # runs/2026-12-14T1549Z-agent: Mech's HP read "21/92.", and both hits went unrecorded.
    lines = [ln for ln in load_screen("battle_turn")[0] if not ("/" in ln.text and ln.x > 800)]
    turn = [*lines, Line("21/92.", 1180, 40, 50, 12)]
    agent, _ = make_agent([turn], model="none", capture=False)
    agent.mem.in_battle = True
    agent.mem.last_move = {"enemy": "Mech", "ability": "MGHTY BASH", "hp_before": (92, 92)}
    agent.run()
    assert agent.mem.damage[0] == {"enemy": "Mech", "ability": "MGHTY BASH", "damage": 71}


def team_screen():
    """The last bench page, with page 1's team strip, whose levels all read."""
    first, last = load_screen("team_p1")[0], load_screen("team_last")[0]
    return [ln for ln in first if ln.y < 420] + [ln for ln in last if ln.y >= 420]


def test_rotation_pages_to_the_lowest_and_swaps_one_then_saves():
    from screenbridge.targets.miscrits import team as T
    agent, bridge = make_agent(["overworld", "team_sliding", "team_p1", team_screen(), "team_drop", "team_p1"],
                               model="none", rotate=True)  # fmt: skip
    agent.run()
    point = lambda f: (round(f[0] * 1354), round(f[1] * 850))  # noqa: E731
    save = center("team_p1", "Save")
    assert bridge.clicks == [point(T.OPEN), point(T.BENCH_NEXT), save]
    assert bridge.drags == [((428, 623), point(T.TEAM_DROP[1]), 1500)]
    assert agent.mem.swaps == ["Stalkra (level 1) in for Prawnja (level 6)"]
    assert not agent.mem.rotate_check


def test_rotation_closes_the_panel_when_no_swap_helps():
    from screenbridge.targets.miscrits import team as T
    agent, bridge = make_agent(["team_last", "team_last"], model="none", rotate=True)
    agent.run()
    assert bridge.clicks == [(round(T.CLOSE[0] * 1354), round(T.CLOSE[1] * 850))] and bridge.drags == []


def test_a_kept_miscrit_goes_back_on_the_team_then_the_panel_reopens():
    from screenbridge.targets.miscrits import team as T
    agent, bridge = make_agent(["overworld", "team_p1", "team_drop", "team_p1", "overworld"], model="none",
                               keep=("Dark Subterhuge",))  # fmt: skip
    agent.run()
    point = lambda f: (round(f[0] * 1354), round(f[1] * 850))  # noqa: E731
    assert bridge.clicks == [point(T.OPEN), center("team_p1", "Save"), point(T.OPEN)]
    assert bridge.drags == [((430, 465), point(T.TEAM_DROP[1]), 1500)]
    assert agent.mem.swaps == ["Dark Subterhu... (level 34) in for Prawnja (level 6)"]


def test_without_rotate_the_panel_closes_once_the_kept_miscrits_are_on():
    from screenbridge.targets.miscrits import team as T
    agent, bridge = make_agent(["team_p1"], model="none", keep=("Afterburn", "Prawnja"))
    agent.run()
    assert bridge.clicks == [(round(T.CLOSE[0] * 1354), round(T.CLOSE[1] * 850))] and bridge.drags == []
    assert not agent.mem.rotate_check


def test_a_finished_chapter_is_claimed_and_an_open_one_closed():
    sent = []
    agent, bridge = make_agent(["overworld", "questboard_claim", "questboard_open"], model="none", claim=True,
                               notify=lambda title, body, image: sent.append((title, body)) or [])  # fmt: skip
    agent.run()
    point = lambda f: (round(f[0] * 1354), round(f[1] * 850))  # noqa: E731
    assert bridge.clicks == [point(S.QUESTBOARD), center("questboard_claim", "Claim"), point(S.QUESTBOARD_CLOSE)]
    assert agent.mem.claimed == ["A New Beginning"] and not agent.mem.quest_check
    assert ("Story chapter reward claimed", "A New Beginning") in sent


def test_no_rotation_or_questboard_after_the_last_battle():
    agent, bridge = make_agent(["overworld"], model="none", rotate=True, claim=True, battles=3)
    agent.mem.battles = 3
    result = agent.run()
    assert result["stopped"] == "done: 3 battles" and bridge.clicks == []


def test_each_step_says_what_screen_it_led_to(tmp_path):
    agent, _ = make_agent(["quest", "battle_wait"], model="none", run_dir=tmp_path)
    agent.run()
    steps = [json.loads(line) for line in (tmp_path / "steps.jsonl").read_text().splitlines()]
    assert [(s["state"], s["next_state"]) for s in steps] == [("quest", "battle"), ("battle", None)]
    assert steps[0]["actor"] == "agent" and steps[0]["frame"] == "0001.jpg"
    assert steps[0]["frame_scale"] == 0.5 and steps[0]["screen"] == [1354, 850]


def test_lines_matching_the_local_redact_pattern_are_hidden(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREENBRIDGE_REDACT", "someplayer")
    lines = [Line("Questboard", 30, 400, 80, 16), Line("someplayer123", 600, 20, 90, 16)]
    log = RunLog(tmp_path)
    log.write(1, blank_capture(), S.classify(lines, 1354, 850), {})
    log.close()
    assert "someplayer" not in (tmp_path / "steps.jsonl").read_text()


def test_a_recorded_hand_click_logs_the_screen_before_and_after(tmp_path, monkeypatch):
    from screenbridge.targets.miscrits import runlog

    screens = iter([["quest"], ["battle_wait"]])
    monkeypatch.setattr(runlog, "AFTER_S", 0)
    monkeypatch.setattr(runlog, "recognize", lambda png: load_screen(next(screens)[0])[0])

    class Bridge:
        def screenshot(self):
            return blank_capture()

    result = runlog.recorded(Bridge(), tmp_path, {"action": "click", "point": [676, 517], "why": "Okay"},
                             lambda: {"clicked": True})  # fmt: skip
    record = json.loads((tmp_path / "steps.jsonl").read_text())
    assert result["next_state"] == "battle" and record["actor"] == "cli"
    assert (record["state"], record["next_state"], record["why"]) == ("quest", "battle", "Okay")


def test_a_ready_row_is_clicked_clear_of_the_flickering_xp_label():
    from screenbridge.targets.miscrits.agent import _clear_point

    lines = [Line("Mech", 404, 242, 36, 12), Line("XP", 400, 260, 18, 16), Line("READY TO TRAIN", 428, 264, 96, 16)]
    assert _clear_point(S.classify(lines, 1354, 850), lines[0]) == (422, 243)  # above the label's margin
    assert _clear_point(S.classify(lines[::2], 1354, 850), lines[0]) == (422, 243)  # a read without it too


def test_refused_clicks_are_not_repeats_but_have_their_own_limit():
    agent, _ = make_agent(["quest"] * 14, model="none", refuse=True, max_steps=14, clock=ticking())
    result = agent.run()
    assert result["stopped"].startswith("refused 12 times in a row")


def test_a_panel_still_loading_is_not_clicked_again():
    agent, bridge = make_agent(["overworld", "overworld", "questboard_open"], model="none", claim=True,
                               clock=lambda: 0.0)  # fmt: skip
    agent.run()
    assert bridge.clicks.count((round(S.QUESTBOARD[0] * 1354), round(S.QUESTBOARD[1] * 850))) == 1


def test_two_miscrits_of_one_name_reaching_one_level_are_both_logged():
    card = [Line("Level Up!", 600, 300, 100, 20), Line("Mech is now level 3!", 560, 340, 180, 16),
            Line("Continue", 646, 520, 64, 16)]  # fmt: skip
    agent, _ = make_agent([], model="none")
    agent.mem.train_clicked = True
    agent.on_level_up(S.classify(card, 1354, 850), None)  # the first Mech: shown for two reads
    agent.on_level_up(S.classify(card, 1354, 850), None)
    agent.mem.train_clicked = True  # the second Mech's training
    agent.on_level_up(S.classify(card, 1354, 850), None)
    assert agent.mem.levels == ["Mech 3", "Mech 3"] and agent.mem.trained == 2


def test_a_zooming_level_up_card_is_read_before_continue():
    head = [Line("Level Up!", 462, 152, 90, 18), Line("Continue", 646, 686, 64, 16)]
    zooming = head + [Line("Wardantswow/lovele", 504, 180, 297, 58)]
    clear = head + [Line("Warrian is now level 2!", 560, 190, 180, 16)]
    agent, bridge = make_agent([zooming, clear], model="none")
    agent.mem.train_clicked = True
    agent.run()
    assert agent.mem.levels == ["Warrian 2"] and bridge.clicks == [(678, 694)]


def test_an_unreadable_level_up_card_is_still_dismissed():
    card = [Line("Level Up!", 462, 152, 90, 18), Line("Continue", 646, 686, 64, 16)]
    agent, bridge = make_agent([card] * 3, model="none")
    agent.mem.train_clicked = True
    agent.run()
    assert bridge.clicks == [(678, 694)] and agent.mem.levels == []


def test_the_spawn_list_popup_is_closed():
    agent, bridge = make_agent(["spawn_list"], model="none")
    agent.run()
    assert bridge.clicks == [center("spawn_list", "Close")]


def win(*gains, ready=False):
    """The win summary, with the text the XP bars show at that moment."""
    lines = [ln for ln in load_screen("win")[0] if "xp" not in ln.text.lower() and "READY" not in ln.text]
    lines += [Line(g, 440, 320 + 30 * i, 60, 14) for i, g in enumerate(gains)]
    return lines + ([Line("READY TO TRAIN", 440, 480, 90, 10)] if ready else [])


@pytest.mark.parametrize("summary, visits", [
    (win("+38xp", "+38xp", "+38xp"), False),
    (win("+38xp", "+38xp", ready=True), True),
    (win("27/29", "0/29"), True),  # 2056Z step 2350: the gains weren't up yet, and three could train
])  # fmt: skip
def test_the_train_panel_is_skipped_only_when_the_summary_shows_nothing_to_train(summary, visits):
    agent, bridge = make_agent(["battle_wait", summary, "overworld"], model="none", battles=5)
    agent.run()
    assert (bridge.clicks[-1] == center("overworld", "Train")) is visits


def test_the_first_train_visit_happens_even_with_nothing_to_train():
    agent, _ = make_agent(["battle_wait", win("+38xp")], model="none", battles=5, scan=True)
    agent.run()
    assert agent.mem.train_check  # it reads the collection


def test_the_model_is_not_asked_when_the_best_move_is_on_record():
    state = State()
    for ability, damage in (("MGHTY BASH", 40), ("BRIMSTONE", 63)):
        state.hit("Mech", ability, damage)
    agent, bridge = make_agent(["battle_turn"], state=state, capture=False)  # asking fails the test
    agent._untried = lambda *a: None
    agent._fresh = lambda *a: None
    agent.run()
    assert bridge.clicks == [center("battle_turn", "BRIMSTONE")]
    b = {"enemy": "Mech"}
    assert not agent._clear_best(b, ["BASTION"], [])  # nothing on record for it
    assert not agent._clear_best({"enemy": None}, ["BRIMSTONE"], [])  # that average is over every enemy
    assert not agent._clear_best(b, ["BRIMSTONE"], [{"id": "capture"}])


@pytest.mark.parametrize("hps, stuck", [([92 - 5 * i for i in range(8)], False), ([92] * 8, True)])
def test_one_move_many_times_is_stuck_only_if_the_enemy_loses_no_hp(hps, stuck):
    state = State()
    state.hit("Mech", "MGHTY BASH", 63)
    screens = [s for hp in hps for s in (at_full_hp(f"{hp}/92"), "battle_wait")]
    agent, bridge = make_agent(screens, state=state, model="none", capture=False, clock=ticking())
    agent._untried = lambda *a: None
    agent._fresh = lambda *a: None
    result = agent.run()
    assert result["stopped"].startswith("no progress") is stuck
    assert len(bridge.clicks) == (6 if stuck else 8)


def test_an_open_filter_sidebar_is_closed_before_reading_the_team():
    # As read on 2026-12-15: the sidebar shifts the panel right, so it never looks settled.
    shifted = [
        Line("My Miscrits", 478, 141, 112, 21, 1.0),
        Line("Filter Miscrits", 224, 138, 124, 18, 1.0),
        Line("Click and Drag to Change the Order of Your Party", 594, 176, 412, 20, 1.0),
        Line("F Close Filters", 468, 690, 100, 14, 1.0),
        Line("Save", 1052, 690, 36, 12, 1.0),
    ]
    agent, bridge = make_agent([shifted], model="none", keep=("Kingly",))
    agent.run()
    assert bridge.clicks == [(518, 697)]
    assert bridge.drags == []


def test_training_does_not_cancel_the_kept_team_check():
    agent, _ = make_agent(["level_up"], model="none", keep=("Kingly",))
    agent.mem.train_clicked = True
    agent.on_level_up(S.Screen("level_up", load_screen("level_up")[0], 1354, 850), blank_capture())
    assert agent.mem.rotate_check


def test_an_ability_in_a_no_click_zone_is_never_offered():
    # As read on 2026-12-15: DEBILITATE sits where the overworld has Get Miscrits.
    lines = [
        Line("Afterburn", 362, 34, 54, 10), Line("194/194", 430, 54, 54, 16), Line("Capture!", 630, 98, 102, 22),
        Line("36%", 660, 126, 36, 16), Line("Abilities", 324, 726, 74, 18), Line("Items", 480, 725, 52, 19),
        Line("It's your turn!", 618, 724, 84, 12), Line("MIGHTY BASH", 346, 786, 122, 18),
        Line("Stalkra", 914, 34, 40, 10), Line("121/121", 992, 54, 44, 14), Line("BRIMSTONE", 746, 786, 100, 19),
        Line("DEBILITATE", 940, 783, 100, 21),
    ]  # fmt: skip
    agent, bridge = make_agent([lines], model="none")
    agent.run()
    assert len(bridge.clicks) == 1
    assert bridge.clicks[0] != (990, 794)
    assert bridge.clicks[0][0] < 900


@pytest.mark.parametrize("label, free", [("TRAIN NOW", True), ("TRAINNOW", True), ("TRAIN for 5", False), ("TRAINfor5", False)])
def test_train_now_is_read_with_or_without_its_space(label, free):
    # "TRAINNOW" as read on 2026-12-15, when the agent reselected Kingly until it stopped.
    lines = [
        Line("Choose a Miscrit to Train", 344, 168, 170, 16), Line("Kingly", 404, 288, 42, 12),
        Line("READY TO TRAIN", 432, 308, 90, 16), Line(label, 642, 170, 108, 18),
    ]  # fmt: skip
    agent, bridge = make_agent([lines], model="none")
    agent.run()
    assert ((696, 179) in bridge.clicks) == free
    assert agent.mem.train_clicked == free


def test_the_rank_up_card_is_dismissed_and_the_guard_allows_it():
    # As read on 2026-12-15: the card covers the map, whose text still shows through.
    lines = [
        Line("My", 538, 22, 24, 10), Line("Train", 586, 26, 34, 12), Line("Rank Up!", 582, 266, 92, 20),
        Line("Evolved Genesis", 630, 300, 118, 18), Line("Your Rankis", 620, 482, 100, 16),
        Line("You gained 1 Platinum!", 622, 514, 140, 14), Line("Okay", 654, 566, 46, 18),
        Line("Get Miscrits", 928, 772, 86, 16),
    ]  # fmt: skip
    guard.check(lines, 677, 575, 1356, 848)  # raises if it would refuse
    agent, bridge = make_agent([lines], model="none", keep=("Kingly",))
    agent.run()
    assert bridge.clicks == [(677, 575)]


def test_a_move_that_does_nothing_gives_way_to_an_unmeasured_one():
    # As read on 2026-12-15: Wriggledon came in for a fainted Afterburn and used SACRED
    # (Stones, a stat move) until the run stopped.
    lines = [
        Line("Wriggledon", 360, 34, 62, 10), Line("110/158", 440, 56, 44, 12), Line("Nessy", 914, 34, 32, 10),
        Line("60/127", 996, 56, 40, 10), Line("Abilities", 324, 726, 74, 19), Line("Items", 480, 726, 52, 19),
        Line("It's your turn!", 650, 724, 84, 12), Line("SACRED", 370, 778, 74, 18), Line("WALLOP", 756, 786, 78, 18),
    ]  # fmt: skip
    state = State(collection_read="2026-12-14T15:00:00+00:00")
    state.hit("Nessy", "SACRED", 0)
    agent, bridge = make_agent([lines], model="none", state=state)
    agent.run()
    assert bridge.clicks == [(795, 795)]


@pytest.mark.parametrize(("hp", "wanted"), [
    ("92/92", "ability:MGHTY BASH"),  # it survives a hit of 52
    ("49/92", "capture"),  # it wouldn't: use the free attempt, whatever the chance
])  # fmt: skip
def test_a_new_species_is_caught_before_it_is_knocked_out(hp, wanted):
    state = State(collection_read="earlier")
    state.hit("Mech", "MGHTY BASH", 52)
    agent, _ = make_agent([at_full_hp(hp)], state=state, model="none", capture_at=101)
    agent.run()
    assert agent.entry["decision"]["choice"] == wanted
    assert agent.mem.capture_used == (wanted == "capture")


def test_the_free_capture_is_tried_once_and_never_on_an_owned_species():
    state = State(collection_read="earlier")
    state.hit("Mech", "MGHTY BASH", 52)
    b = {"enemy": "Mech", "enemy_hp": None, "my_hp": (168, 168), "capture": object(), "capture_chance": 21}
    agent, _ = make_agent([], state=state)
    assert agent._hunt(b, ["MGHTY BASH"]) == "capture"  # HP unread: don't risk a hit
    agent.mem.capture_used = True  # a second click would open the paid retry
    assert agent._hunt(b, ["MGHTY BASH"]) is None
    agent.mem.capture_used = False
    state.saw("Mech")
    assert agent._hunt(b, ["MGHTY BASH"]) is None


def test_a_good_capture_chance_is_taken_without_asking_the_model():
    agent, bridge = make_agent(["battle_turn"])  # asking fails the test
    agent.run()
    assert bridge.clicks == [center("battle_turn", "Capture!")]
    assert agent.mem.capture_used


def test_a_fast_row_of_refusals_is_given_time():
    agent, _ = make_agent(["quest"] * 14, model="none", refuse=True, max_steps=14, clock=ticking(0.1))
    assert agent.run()["stopped"].startswith("reached the step limit")


def test_an_enemy_that_heals_does_not_spoil_the_damage_record():
    # runs/hunt-1: Nessy's -50s made MIGHTY BASH (about 40) look worse than BRIMSTONE (10).
    state = State(damage={"Nessy": {"MIGHTY BASH": [-51, 52, -46, 32], "BRIMSTONE": [10]}})
    assert state.average("MIGHTY BASH", "Nessy") == 42
    agent, _ = make_agent([], state=state)
    agent.mem.last_move = {"enemy": "Nessy", "ability": "MIGHTY BASH", "hp_before": (60, 127)}
    agent._record_damage({"enemy": "Nessy", "enemy_hp": (110, 127)})
    assert state.damage["Nessy"]["MIGHTY BASH"] == [-51, 52, -46, 32] and agent.mem.last_move is None


def test_hurt_with_no_known_way_to_the_healer_plays_on_until_a_loss():
    class Nowhere:
        def locate(self, png):
            return None

    def look(agent, times=12):
        agent.mem.hurt = True
        return [agent._travel(blank_capture()) for _ in range(times)]

    agent, _ = make_agent([], clock=ticking())
    agent.atlas = Nowhere()
    assert False in look(agent) and agent.mem.stop is None
    agent.mem.losses = 1
    look(agent)
    assert agent.mem.stop.startswith("hurt, and lost")


def test_a_kept_miscrit_is_still_kept_after_it_evolves():
    agent, _ = make_agent([], keep=("Terrapig", "Blighted Dandylion"))
    assert agent._keep() == ("Terrapig", "Coraswine", "Blighted Dandylion", "Blighted Pawthorne", "Blighted Bloomane")
    agent.mem.maxed = {"Coraswine"}
    assert "Coraswine" not in agent._keep()


def test_the_daily_rewards_popup_is_closed_and_the_guard_allows_it():
    # As read on 2026-12-15: it opened over the map at midnight UTC, whose text still showed.
    lines = [
        Line("Daily Rewards", 390, 182, 144, 20), Line("Come back every day to collect rewards!", 460, 222, 438, 22),
        Line("Day 3", 628, 268, 64, 22), Line("10000 Gold", 616, 308, 88, 16), Line("Day 7", 806, 270, 64, 20),
        Line("Bronze Crate", 764, 312, 150, 22), Line("3-Day Streak", 422, 610, 100, 14),
        Line("Get Miscrits", 928, 770, 86, 19),
    ]  # fmt: skip
    x, y = 0.7275 * 1356, 0.2475 * 848
    guard.check(lines, x, y, 1356, 848)  # raises if it would refuse
    agent, bridge = make_agent([lines], model="none")
    agent.run()
    assert bridge.clicks == [pytest.approx((x, y), abs=2)]


def test_a_search_that_never_finds_a_spot_stops_the_run(monkeypatch):
    agent, _ = make_agent(["overworld"] * 60, model="none")
    monkeypatch.setattr(agent, "_spots", lambda png, player: [])
    agent.run()
    assert agent.mem.stop.startswith("stuck: no search spot")


def test_training_waits_for_the_top_bar_to_appear():
    # hunt-6 step 3054: READY TO TRAIN on the win summary, then a map without its top bar.
    bare = [ln for ln in load_screen("overworld")[0] if ln.text != "Train"]
    agent, bridge = make_agent([bare, bare, "overworld"], model="none", scan=True)  # scan: the run starts by opening Train
    agent.run()
    assert bridge.clicks == [center("overworld", "Train")]


def test_a_top_bar_that_never_reads_does_not_hang_the_run(monkeypatch):
    bare = [ln for ln in load_screen("overworld")[0] if ln.text != "Train"]
    agent, _ = make_agent([bare] * 12, model="none", clock=ticking(5), scan=True)
    monkeypatch.setattr(agent, "_spots", lambda png, player: [])
    agent.run()
    assert not agent.mem.train_check


def test_a_miscrit_whose_final_form_is_maxed_is_not_kept():
    state = State(collection_read="2026-12-14T15:00:00+00:00")
    state.saw("Dark Sub terhuge", 35)  # as the OCR saved it
    state.saw("Bloomane", 35)  # another miscrit than the Blighted one
    agent, _ = make_agent(["overworld"], model="none", state=state, keep=("Dark Quirk", "Dark Kinkoon", "Blighted Dandylion"))
    assert not any("Kinkoon" in k or "Quirk" in k or "Centaurpede" in k for k in agent._keep())
    assert "Blighted Pawthorne" in agent._keep()


def test_input_dropped_for_a_pause_just_looks_again(monkeypatch):
    from screenbridge.control import HeldUp

    agent, bridge = make_agent(["spawn_list", "spawn_list"], model="none")
    real, calls = bridge.click, []

    def click(x, y):
        calls.append((x, y))
        if len(calls) == 1:
            raise HeldUp("paused")
        return real(x, y)

    monkeypatch.setattr(bridge, "click", click)
    agent.run()
    assert len(bridge.clicks) == 1 and agent.mem.refused == 0


def wild(chance, hp=(92, 92), enemy="Charix"):
    return {"enemy": enemy, "enemy_hp": hp, "capture": object(), "capture_chance": chance, "my_hp": (190, 194)}


def test_a_better_copy_of_an_owned_species_is_caught():
    state = State(collection_read="2026-12-14T15:00:00+00:00")
    state.saw("Charix", 12)
    state.hit("Charix", "MIGHTY BASH", 60)
    agent, _ = make_agent([], model="none", state=state)
    agent._note_rating(wild(21))
    assert agent.mem.prize is None and not agent._wanted(wild(21))
    agent._note_rating(wild(17))
    assert agent.mem.prize == "S+"
    assert agent._hunt(wild(17), ["MIGHTY BASH"]) == "ability:MIGHTY BASH"  # weaken it first
    assert agent._hunt(wild(70, (40, 92)), ["MIGHTY BASH"]) == "capture"  # a hit would knock it out
    state.add_capture("Charix", "S+")
    assert state.level("Charix") == 12  # the older copy's level stays
    agent.mem.prize = None
    agent._note_rating(wild(17))
    assert agent.mem.prize is None  # nothing beats an S+


def test_the_chance_is_only_a_rating_at_full_hp():
    state = State(collection_read="2026-12-14T15:00:00+00:00")
    state.saw("Mech", 12)
    agent, _ = make_agent([], model="none", state=state)
    agent._note_rating(wild(27, (60, 92), "Mech"))
    assert agent.mem.prize is None and state.chances == {}


def card(name, level, rating=None):
    return T.Card(name, level, 0, 0, maxed=level == 35, rating=rating)


def test_best_takes_kept_names_then_dual_types_then_ratings_from_the_cards():
    bench = [
        card("Edison Ray", 35, "S+"), card("Hoggus", 27, "S"), card("Dark Kinkoon", 12, "S"), card("Vit", 10, "A"),
        card("Nessy", 7, "S+"), card("Hydroseal", 8, "C"), card("Kiloray", 1, "S+"),
    ]  # fmt: skip
    taken = ["Kiloray", "Dark Quirk"]
    assert T.best_card(bench, taken).name == "Vit"
    assert T.best_card(bench, taken, ("Opigum",)).name == "Hoggus"  # asked for by its first form
    assert T.best_card(bench, [*taken, "Defilio"]).name == "Nessy"
    assert T.best_card([c for c in bench if c.name in ("Edison Ray", "Hydroseal", "Kiloray")], taken) is None


def test_maxed_miscrits_and_second_copies_free_their_slots():
    team = [card("Afterburn", 35), card("Edison Ray", 32), card("Dark Kang Fu", 35), card("Vit", 10)]
    assert T.free_slots(team, ["Kiloray"]) == [1, 2]
    assert T.free_slots(team, []) == [2]


def test_an_evolved_team_member_is_recognised_by_its_slot():
    agent, _ = make_agent([], model="none", best=True)
    agent.mem.team_names = ["Afterburn", "Oldform", "Nessy", "Hoggus"]
    agent.on_level_up(Screen("level_up", [Line("Oldform has Evolved!", 570, 180, 212, 22)], 1356, 848), None)
    agent._note_evolved([card(n, 10) for n in ("Afterburn", "Newform", "Nessy", "Hoggus")])
    assert agent.state.evolved == {"Oldform": "Newform"} and agent._line("Newform") == "Oldform"


def best_visits(agent, pages, team, steps=40):
    """Play My Miscrits with a made-up bench until the agent is content; the team it leaves."""
    at = 0
    agent.mem.team_hands = False
    for _ in range(steps):
        agent.entry, lines = {}, [Line("capture more", 0, 0, 9, 9)] if at == len(pages) - 1 else []
        screen = Screen("team_panel", lines, 1356, 848)
        if agent.mem.team_dropped:
            agent._team_done()
            at = 0
        else:
            agent._best_team(screen, team, pages[at])
        did = agent.entry.get("action", "")
        if "next bench" in did:
            at += 1
        elif "close" in did:
            at = 0
            if not agent.mem.rotate_check:
                return [c.name for c in team]
        elif " in for " in did:
            new = next(c for c in pages[at] if did.startswith(f"drag {c.name} "))
            slot = next(i for i, c in enumerate(team) if f"in for {c.name} " in did and i)
            page = pages[at]
            page[page.index(new)], team[slot] = team[slot], new
    raise AssertionError("never settled")


def test_the_morning_of_the_16th_fills_all_three_wasted_slots():
    state = State()
    state.saw("Edison Ray", 35)
    state.saw("Defilio", 9)  # evolved away: a name that must not hold a slot
    agent, _ = make_agent([], model="none", state=state, best=True, keep=("Defilio", "Opigum"))
    team = [card("Afterburn", 35), card("Edison Ray", 32), card("Dark Kang Fu", 35), card("Blighted Bloomane", 35)]
    state.saw("Dark Kang Fu", 35)
    pages = [
        [card("Edison Ray", 35, "S+"), card("Hoggus", 27, "S"), card("Vit", 10, "A")],
        [card("Nessy", 7, "S+"), card("Mech", 7, "A")], [card("Kiloray", 1, "A"), card("Statikat", 1, "S")],
    ]  # fmt: skip
    assert best_visits(agent, pages, team) == ["Afterburn", "Vit", "Hoggus", "Nessy"]
    assert len(agent.mem.swaps) == 3


def test_a_kept_name_takes_the_slot_of_one_nobody_asked_for():
    agent, _ = make_agent([], model="none", best=True, keep=("Corrasaur", "Cryptile", "Simbel"))
    team = [card("Afterburn", 35), card("Corrasaur", 25), card("Squibee", 6), card("Zeusicus", 35)]
    pages = [[card("Edison Ray", 32, "S+"), card("Cryptile", 27), card("Simbel", 13, "S+")], [card("Flue", 6, "S")]]
    assert sorted(best_visits(agent, pages, team)) == ["Afterburn", "Corrasaur", "Cryptile", "Simbel"]
    assert agent.mem.swaps and all("Edison" not in s for s in agent.mem.swaps)


def test_the_further_trained_copy_takes_over_at_the_start_of_a_run():
    agent, _ = make_agent([], model="none", best=True)
    team = [card("Afterburn", 35), card("Corrasaur", 25, "A"), card("Kiloray", 1, "S+"), card("Electroflyte", 12, "A")]
    pages = [[card("Luminaire", 27, "S+")], [card("Flue", 6, "S")]]
    team[3] = card("Nessy", 7, "S+")
    assert best_visits(agent, pages, team) == ["Afterburn", "Corrasaur", "Luminaire", "Nessy"]


def test_my_miscrits_is_reopened_after_somebody_used_the_mouse():
    agent, _ = make_agent([], model="none", best=True)
    agent.mem.team_hands, agent.entry = True, {}
    team = [card("Afterburn", 35), card("Poggle", 35), card("Zeusicus", 35), card("Vit", 10)]
    agent._best_team(Screen("team_panel", [], 1356, 848), team, [card("Squibee", 6, "S")])
    assert "close" in agent.entry["action"] and agent.mem.rotate_check and not agent.mem.swaps


def test_an_impossible_level_is_not_remembered():
    state = State()
    state.saw("Corrasaur", 25)
    state.saw("Corrasaur", 125)
    assert state.level("Corrasaur") == 25


def test_an_evolution_the_table_lacks_is_learned_from_the_level_up_card():
    agent, _ = make_agent([], model="none", keep=("Defilio",))
    agent.mem.training = "Defilio"
    card = Screen("level_up", [Line("Newform is now level 10!", 500, 200, 200, 20)], 1356, 848)
    agent.on_level_up(card, None)
    assert agent.state.evolved == {"Defilio": "Newform"} and "Newform" in agent._keep()


def test_train_is_visited_every_few_wins_whatever_the_summary_says():
    agent, _ = make_agent(["battle_wait", win("+38xp", "+38xp")], model="none", battles=99)
    agent.mem.scanned, agent.mem.wins = True, 7
    agent.run()
    assert agent.mem.wins == 8 and agent.mem.train_check


def test_unread_hp_is_looked_at_again_before_the_free_capture_is_spent():
    # gemma-2: "7V/115" used up the one free try on an Opigum at 56%.
    agent, _ = make_agent([], state=State(collection_read="earlier"))
    b = {"enemy": "Mech", "enemy_hp": None, "my_hp": (168, 168), "capture": object(), "capture_chance": 56}
    assert [agent._hp_unread(b) for _ in range(4)] == [True, True, True, False]
    agent.mem.hp_looks = 0
    assert not agent._hp_unread({**b, "capture_chance": 85})  # good enough whatever the HP is
    assert not agent._hp_unread({**b, "enemy_hp": (70, 115)})
    agent.mem.capture_used = True
    assert not agent._hp_unread(b)


def test_a_dialogue_on_the_map_is_left():
    """The Cave Guard's, as read on 2026-12-16: it stops all walking until it's closed."""
    ask, leave = Line("Can I go inside?", 743, 366, 108, 17, 1.0), Line("Leave", 743, 389, 44, 16, 1.0)
    agent, bridge = make_agent([[*load_screen("overworld")[0], ask, leave]], model="none")
    agent.mem.search = (927, 159, 100.0)
    agent.run()
    assert bridge.clicks == [tuple(round(v) for v in leave.center)]
    assert agent.mem.search is None


def test_a_spot_under_the_panel_is_not_a_refusal_once_the_keys_go_through(monkeypatch):
    agent, bridge = make_agent(["overworld"], model="none")
    agent.mem.train_check = False
    monkeypatch.setattr(agent, "_spots", lambda png, player: [(73, 750)])
    monkeypatch.setattr(bridge, "move", lambda x, y: (_ for _ in ()).throw(BridgeError("the topmost app is Python")))
    agent.run()
    assert agent.entry["action"].startswith("explore")
    assert agent.mem.refused == 0
