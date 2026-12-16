import pytest

from conftest import load_screen
from screenbridge.ocr import Line
from screenbridge.targets.miscrits import screen as S


@pytest.mark.parametrize("name, state", [
    ("overworld", "overworld"), ("battle_turn", "battle_turn"), ("battle_wait", "battle"),
    ("captured", "captured"), ("win", "win"), ("quest", "quest"), ("train_paid", "train_panel"),
    ("train_free", "train_panel"), ("level_up", "level_up"), ("loading", "loading"),
    ("new_ability", "new_ability"), ("team_p1", "team_panel"), ("team_last", "team_panel"),
    ("team_sliding", "team_panel"), ("team_drop", "team_panel"), ("questboard_claim", "questboard"),
    ("questboard_open", "questboard"), ("quest_story", "quest"), ("spawn_list", "spawn_list"),
])  # fmt: skip
def test_real_screens_are_named(name, state):
    assert S.classify(*load_screen(name)).state == state


def test_battle_facts():
    b = S.battle(S.classify(*load_screen("battle_turn")))
    assert (b["enemy"], b["enemy_hp"], b["mine"], b["my_hp"]) == ("Mech", (29, 92), "Afterburn", (166, 168))
    assert b["capture_chance"] == 99
    assert len(b["abilities"]) == 4 and b["abilities"][2].text == "BRIMSTONE"


def test_train_panel_rows_and_captured_name():
    assert [ln.text for ln in S.ready_rows(S.classify(*load_screen("train_select")))] == ["Aebex"]
    assert S.ready_rows(S.classify(*load_screen("train_paid"))) == []
    assert S.captured_name(S.classify(*load_screen("captured"))) == "Mech"


def test_summary_name_line_is_found_for_redaction():
    lines = [Line("You Win!", 398, 194, 86, 18), Line("Summary:", 630, 230, 94, 18),
             Line("someplayer", 480, 272, 60, 16), Line("+18xp", 442, 314, 56, 18)]  # fmt: skip
    screen = S.classify(lines, 1354, 850)
    assert [ln.text for ln in S.summary_name_lines(screen)] == ["someplayer"]


def test_collection_rows_on_the_first_page():
    rows = S.collection_rows(S.classify(*load_screen("train_select")))
    names = [r.name for r in rows]
    assert names[:5] == ["Afterburn", "Ancestrike", "Stalkra", "Aebex", "Dark Subterhuge"]
    assert "Blighted Dandylion" in names and "Filters" not in names
    assert [r.team for r in rows[:5]] == [True, True, True, True, False]
    assert rows[0].level == 31


def test_level_up_quest_and_rating(screens):
    assert S.level_up(S.classify(*load_screen("level_up"))) == ("Stalkra", "2")
    assert S.quest_text(S.classify(*load_screen("quest"))) == "Capture 3 Miscrits from the Wild"
    assert S.captured_rating(S.classify(*load_screen("captured"))) == "A"


def test_the_list_ends_at_its_filler_rows():
    rows = S.collection_rows(S.classify(*load_screen("train_select")))
    assert not S.list_ended(rows) and S.bench_page(rows)[0] == ("Dark Subterhuge", None)


@pytest.mark.parametrize("raw, before, level", [
    ("5!", None, 5), ("S!", 4, 5), ("3!", 6, 3),        # sure, even against another Stalkra's level
    ("7.", 6, 7), ("2", 1, 2), ("2", None, 2),         # "!" as "." or dropped: old + 1, or a new one
    ("21", 6, 2), ("49", None, 4), ("41", None, 4),    # "!" read as "1" or "9"
    ("321", 31, 32), ("321", None, 32), ("21", 20, 21),
    ("2.", 7, None), ("2", 6, None), ("7.", None, None), ("?!", 3, None),
])  # fmt: skip
def test_level_readings(raw, before, level):
    assert S.read_level(raw, before) == level


@pytest.mark.parametrize("text", ["READY TO TRAIN", "READY TOTRAIN", "READY TO TR"])
def test_ready_rows_survive_ocr_spacing(text):
    lines = [Line("Choose a Miscrit to Train", 344, 168, 170, 18), Line("Stalkra", 404, 290, 48, 10),
             Line(text, 428, 310, 96, 16)]  # fmt: skip
    assert [ln.text for ln in S.ready_rows(S.classify(lines, 1354, 850))] == ["Stalkra"]


def test_questboard_chapters():
    done, open_ = S.classify(*load_screen("questboard_claim")), S.classify(*load_screen("questboard_open"))
    assert S.chapter_claimable(done) and not S.chapter_claimable(open_)
    assert S.chapter_title(done) == "A New Beginning" and S.chapter_title(open_) == "The Road to Mount Gemma"
    assert S.quest_text(S.classify(*load_screen("quest_story"))) == "Power Up! Equip a Relic on a Miscrit"


def test_a_ready_row_is_named_from_the_list_not_the_left_menu():
    from screenbridge.ocr import Line

    lines = [Line("Choose a Miscrit to Train", 344, 170, 160, 16), Line("Daily Quests", 22, 340, 58, 10),
             Line("3/6 Tasks Left", 16, 350, 70, 10), Line("Sparkspeck", 404, 336, 78, 14),
             Line("READY TOTRAIN", 434, 358, 90, 14)]  # fmt: skip
    assert [ln.text for ln in S.ready_rows(S.classify(lines, 1354, 850))] == ["Sparkspeck"]


def test_a_dropped_space_does_not_hide_the_players_turn():
    # As read on 2026-12-15, when the agent waited on its own turn until it was stopped.
    lines = [Line(t, 0, 0, 10, 10) for t in ("Abilities", "Items", "It's yourturn!")]
    assert S.classify(lines, 1356, 848).state == "battle_turn"
