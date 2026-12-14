from screenbridge.targets.miscrits.state import DAMAGE_KEEP, State


def test_state_round_trips_through_its_file(tmp_path):
    path = tmp_path / "sub" / "state.json"
    state = State.load(path)
    state.saw("Afterburn", level=31, team=True)
    state.add_capture("Nessy", "B")
    state.hit("Nessy", "MIGHTY BASH", 66)
    state.quest_done("Capture 3 Miscrits from the Wild")
    state.count("battles", 2)
    state.save()
    again = State.load(path)
    assert again == state
    assert again.owned["Afterburn"]["level"] == 31 and again.owns("Nessy")
    assert not (tmp_path / "sub" / "state.tmp").exists()


def test_owned_names_match_close_ocr_spellings_only():
    state = State()
    state.saw("Dark Subterhuge")
    state.saw("Dandylion")
    assert state.owns("Dark Subterhud") and state.owns("dandylion")
    assert not state.owns("Blighted Dandylion") and not state.owns("Dark Squibee") and not state.owns(None)


def test_damage_keeps_the_latest_hits_and_averages_them():
    state = State()
    for d in range(DAMAGE_KEEP + 5):
        state.hit("Mech", "BRIMSTONE", d)
    state.hit("Rexie", "BRIMSTONE", 100)
    assert len(state.damage["Mech"]["BRIMSTONE"]) == DAMAGE_KEEP
    assert state.average("BRIMSTONE", "Mech") == sum(range(5, 15)) / 10
    assert state.average("BRIMSTONE") == round((sum(range(5, 15)) + 100) / 11, 1)
    assert state.average("FLY") is None


def test_unknown_keys_in_an_old_file_are_ignored(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"owned": {"Mech": {}}, "something_old": 1}')
    assert State.load(path).owns("Mech")


def test_a_damaged_file_is_moved_aside_and_play_starts_fresh(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"owned": {"Mech"')  # cut off mid-write by hand
    state = State.load(path)
    assert state.owned == {} and not path.exists()
    assert (tmp_path / "state.json.bad").read_text() == '{"owned": {"Mech"'
    state.save()
    assert State.load(path) == state
