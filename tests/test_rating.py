import pytest

from screenbridge.targets.miscrits.state import State, rating_from_chance


@pytest.mark.parametrize("chance, lowest, rating", [
    (27, 27, "S+"), (28, 27, "S"), (30, 27, "A+"), (31, 27, "A"), (33, 27, None), (42, 27, None),  # a common
    (17, 17, "S+"), (18, 17, "S"), (20, 17, "A+"), (21, 17, "A"), (24, 17, None),  # a rare
    (27, 17, None), (28, 17, None),  # a poor rare, though a common's S+ or S chance
    (7, 7, "S+"), (8, 7, "S"), (10, 7, "A+"),  # an epic
    (17, 7, None),  # a poor epic
    (1, 1, None),  # an exotic: the chance says nothing
])  # fmt: skip
def test_rating_from_chance(chance, lowest, rating):
    assert rating_from_chance(chance, lowest) == rating


def test_an_upgrade_beats_every_rating_we_know():
    state = State()
    assert state.upgrade("Charix", "S+") and state.upgrade("Charix", "S")
    assert not state.upgrade("Charix", None)
    assert not state.upgrade("Charix", "A")  # ours may be better
    state.add_capture("Charix", "B")
    assert state.upgrade("Charix", "S") and state.upgrade("Charix", "A")
    state.add_capture("Charix", "S")
    assert not state.upgrade("Charix", "S") and state.upgrade("Charix", "S+")


def test_the_lowest_chance_survives_a_restart(tmp_path):
    state = State(path=tmp_path / "s.json")
    state.wild_rating("Charix", 17)
    state.save()
    assert State.load(tmp_path / "s.json").wild_rating("Charix", 27) is None


def test_ratings_read_in_my_miscrits_count_across_the_whole_line():
    state = State()
    state.rated("Dark Subterhu...", "S+")  # as the panel cuts it
    state.rated("Dark Subterhu...", None)
    assert not state.upgrade("Dark Quirk", "S") and not state.upgrade("Dark Quirk", "S+")
    state.rated("Charix", "A")
    state.rated("Charix", "B")  # a second copy doesn't hide the better one
    assert state.owned["Charix"]["rating"] == "A" and state.upgrade("Charix", "S")
