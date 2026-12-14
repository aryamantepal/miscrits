import json

import pytest
from PIL import Image

from conftest import blank_capture, load_screen
from screenbridge.errors import BridgeError
from screenbridge.ocr import Line
from screenbridge.ollama import OllamaError
from screenbridge.targets.miscrits import screen as S
from screenbridge.targets.miscrits.agent import Agent, Config, RunLog


class FakeBridge:
    def __init__(self, refuse: bool = False):
        self.clicks: list[tuple[float, float]] = []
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


def make_agent(screen_names, ask=None, refuse=False, **config):
    queue = [load_screen(n)[0] for n in screen_names]
    bridge = FakeBridge(refuse)
    agent = Agent(
        bridge,
        Config(max_steps=len(queue), **config),
        read=lambda png: queue.pop(0),
        ask=ask or (lambda *a, **k: pytest.fail("the model should not be asked")),
        sleep=lambda s: None,
        clock=lambda: 100.0,
        say=lambda s: None,
    )
    return agent, bridge


def center(name, text):
    return tuple(round(v) for v in next(ln for ln in load_screen(name)[0] if ln.text == text).center)


def test_battle_move_comes_from_the_model_menu():
    asked = {}

    def ask(model, system, user, schema, images=None):
        asked.update(user=json.loads(user), schema=schema)
        return {"action": "capture", "reason": "new species"}

    agent, bridge = make_agent(["battle_turn"], ask=ask)
    agent.run()
    assert bridge.clicks == [center("battle_turn", "Capture!")]
    assert agent.mem.capture_used
    assert "capture" in asked["schema"]["properties"]["action"]["enum"]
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
    agent, bridge = make_agent(["quest"] * 8, model="none")
    result = agent.run()
    assert result["stopped"].startswith("no progress") and len(bridge.clicks) == 6


def test_a_win_counts_and_leads_to_the_train_panel():
    agent, bridge = make_agent(["battle_wait", "win", "overworld"], model="none", battles=5)
    agent.run()
    assert agent.mem.battles == 1 and agent.mem.wins == 1
    assert bridge.clicks[-1] == center("overworld", "Train")


def test_the_agent_stops_after_its_battles():
    agent, bridge = make_agent(["overworld"], model="none", battles=0)
    result = agent.run()
    assert result["stopped"] == "done: 0 battles" and bridge.clicks == []


def test_a_refused_click_is_logged_and_play_goes_on(tmp_path):
    agent, bridge = make_agent(["quest", "battle_wait"], model="none", refuse=True, run_dir=tmp_path)
    result = agent.run()
    steps = [json.loads(line) for line in (tmp_path / "steps.jsonl").read_text().splitlines()]
    assert steps[0]["refused"] == "Refused: test"
    assert result["stopped"] == "reached --max-steps 2"


def test_dry_run_sends_no_input():
    agent, bridge = make_agent(["battle_turn", "quest"], model="none", dry_run=True)
    agent.run()
    assert bridge.clicks == []


def test_damage_is_recorded_from_the_next_turn():
    agent, _ = make_agent([], model="none")
    agent.mem.last_move = {"enemy": "Mech", "ability": "MIGHTY BASH", "hp_before": (92, 92)}
    agent._record_damage({"enemy": "Mech", "enemy_hp": (29, 92)})
    assert agent.mem.damage == [{"enemy": "Mech", "ability": "MIGHTY BASH", "damage": 63}]


def test_ocr_spellings_of_one_ability_share_a_name():
    agent, _ = make_agent([], model="none")
    assert agent._ability("MIGHTY BASH") == agent._ability("MGHTY BASH") == "MIGHTY BASH"


def test_run_log_hides_the_player_name(tmp_path):
    lines = [Line("You Win!", 398, 194, 86, 18), Line("Summary:", 630, 230, 94, 18),
             Line("someplayer", 480, 272, 60, 16), Line("Continue", 646, 638, 64, 16)]  # fmt: skip
    shot = blank_capture()
    RunLog(tmp_path).write(1, shot, S.classify(lines, 1354, 850), {"action": "click Continue"})
    record = json.loads((tmp_path / "steps.jsonl").read_text())
    assert "someplayer" not in json.dumps(record)
    with Image.open(tmp_path / "0001.jpg") as im:
        assert max(im.getpixel((255, 140))) < 30  # the name's box, at half size, is black


def test_species_seen_in_the_train_panel_are_not_captured_again():
    agent, bridge = make_agent(["train_select", "battle_turn"], model="none")
    agent.mem.owned.add("Mech")
    agent.run()
    assert {"Afterburn", "Stalkra", "Aebex", "Terrapig"} <= agent.mem.owned
    assert bridge.clicks[-1] == center("battle_turn", "MGHTY BASH")  # attack, not capture


def test_waiting_through_a_long_turn_is_not_a_stuck_loop():
    agent, bridge = make_agent(["battle_wait"] * 10, model="none")
    result = agent.run()
    assert result["stopped"] == "reached --max-steps 10"
