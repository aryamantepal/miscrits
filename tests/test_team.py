from pathlib import Path

import pytest
from PIL import Image

from conftest import load_screen
from screenbridge.ocr import Line
from screenbridge.targets.miscrits import team as T
from screenbridge.targets.miscrits.team import Card, cards, last_page, level_from_xp, plan_swap, settled


def make(*levels, y=300):
    return [Card(f"m{y}-{i}", lv, 100 * i, y) for i, lv in enumerate(levels)]


def test_the_lowest_bench_miscrit_replaces_the_highest_of_slots_2_to_4():
    team = make(32, 6, 7, 2)
    bench = make(5, 1, 3, y=500)
    low, slot = plan_swap(team, bench)
    assert (low.level, slot) == (1, 2)


def test_slot_1_never_changes_and_small_gaps_wait():
    assert plan_swap(make(32, 3, 3, 3), make(2, 2, y=500)) is None  # only 1 level lower
    assert plan_swap(make(2, 40, 40, 40), make(1, y=500))[1] != 0


def test_unknown_levels_are_left_out():
    assert plan_swap(make(32, None, None, None), make(1, y=500)) is None
    assert plan_swap(make(32, 9, 9, 9), [Card("x", None, 0, 0)]) is None


@pytest.mark.parametrize("xp, level", [(10, 1), (14, 2), (57, 6), (157, 12), (382, 20), (878, 32), (979, 34),
                                       (None, None), (0, None)])  # fmt: skip
def test_level_from_the_xp_needed(xp, level):
    assert level_from_xp(xp) == level


def test_page_one_of_the_team_panel():
    lines, w, h = load_screen("team_p1")
    assert settled(lines, w) and not last_page(lines)
    team, bench = cards(lines, w, h)
    assert [c.name for c in team] == ["Afterburn", "Prawnja", "Stalkra", "Narlope"]
    assert [c.level for c in team] == [32, 6, None, 2]  # Stalkra's XP read "S4y64"
    # Blighted Dandylion's small font isn't read on this page; XP "9791" and "2311" are 979 and 231.
    assert [(c.name, c.level) for c in bench] == [
        ("Dark Subterhu...", 34), ("Terrapig", 29), ("Queenie", 25), ("Wriggledon", 20), ("Ancestrike", 15),
        ("Dandylion", 15), ("Dark Flamar...", 12), ("Flintback", 11), ("Huffenpuff", 10), ("Hydroseal", 8),
        ("Aebex", 7),
    ]  # fmt: skip


def test_the_last_page_and_its_lowest_card():
    lines, w, h = load_screen("team_last")
    assert settled(lines, w) and last_page(lines)
    team, bench = cards(lines, w, h)
    assert [c.name for c in bench] == ["Snatcher", "Quirk", "Aebex", "Mech", "Aebex", "Mech", "Lumera",
                                       "Flameling", "Stalkra"]  # fmt: skip
    assert {c.level for c in bench} == {1}  # "0/101" is 0/10 with a stray mark
    assert (round(bench[-1].x), round(bench[-1].y)) == (428, 623)
    # Prawnja's and Stalkra's XP are unreadable on this frame, and Narlope 2 vs 1 is too close.
    assert plan_swap(team, bench) is None
    readable_team, _ = cards(*load_screen("team_p1"))
    assert plan_swap(readable_team, bench) == (bench[-1], 1)  # the Lv1 replaces Prawnja 6


def test_not_settled_while_sliding_in_or_right_after_a_drop():
    for name in ("team_sliding", "team_drop"):
        lines, w, _ = load_screen(name)
        assert not settled(lines, w)


def test_team_levels_agree_across_reads():
    assert T.level_options(201) == {14, 3} and T.level_options(20) == {3}
    assert T.agree([T.level_options(201), T.level_options(20)]) == 3  # "70/201" was a stray digit
    assert T.agree([T.level_options(14), T.level_options(141)]) == 2
    assert T.agree([T.level_options(878)] * 2) == 32  # read the same every time: as read
    assert T.agree([T.level_options(20), T.level_options(57)]) is None


def test_names_cut_short_by_the_panel_still_match():
    assert T.named("Dark Subterhu...", ("dark subterhuge",)) and T.named("Kingly", ("Kingly",))
    assert not T.named("Quirk", ("Dark Quirk",)) and not T.named("Dark...", ("Dark Quirk",))


def test_a_kept_miscrit_goes_back_into_the_first_free_slot():
    team = [Card(n, 5, 100 * i, 300) for i, n in enumerate(["Afterburn", "Kingly", "Flue", "Aebex"])]
    bench = [Card("Dark Subterhu...", 34, 0, 500), Card("Pawthorne", 20, 100, 500)]
    assert T.plan_keep(team, bench, ("Kingly", "Dark Subterhuge", "Pawthorne")) == (bench[0], 2)
    assert T.plan_keep(team[:3], bench, ("Dark Subterhuge",)) is None  # a name not read shifts the slots
    assert T.plan_keep(team, bench, ("Kingly", "Flue", "Aebex", "Pawthorne")) is None  # no free slot
    assert T.plan_keep(team, [Card("Kingly", 1, 0, 500)], ("Kingly",)) is None  # a spare copy of a kept one


def test_rotation_leaves_out_spare_copies_skip_names_and_kept_miscrits():
    team = [Card("Afterburn", 35, 0, 300), Card("Kingly", 20, 100, 300), Card("Rexie", 6, 200, 300),
            Card("Dark Quirk", 4, 300, 300)]  # fmt: skip
    bench = [Card("Rexie", 1, 0, 500), Card("Dark Quirk", 1, 100, 500), Card("Nessy", 2, 200, 500),
             Card("Aebex", 1, 300, 500)]  # fmt: skip
    # Rexie 1 and Aebex 1 are spares (an Aebex 7 was on an earlier page); Kingly stays
    low, slot = plan_swap(team, bench, keep=("Kingly",), skip=("Dark Quirk",), best={"aebex": 7})
    assert (low.name, slot) == ("Nessy", 3)  # the skipped Dark Quirk goes out first, margin or not
    low, slot = plan_swap(team, bench, keep=("Kingly",), best={"aebex": 7})
    assert (low.name, slot) == ("Nessy", 2)  # Dark Quirk 1 is a spare too; Rexie 6 goes out
    assert plan_swap(team, bench, keep=("Kingly", "Rexie", "Dark Quirk")) is None


def test_lower_forms_of_an_owned_miscrit_are_left_out():
    team = [Card(n, lv, 100 * i, 300) for i, (n, lv) in enumerate([("Afterburn", 35), ("Nessy", 9), ("Rexie", 8), ("Mech", 8)])]
    bench = [Card("Dark Quirk", 1, 0, 500), Card("Flue", 1, 100, 500), Card("Quirk", 3, 200, 500)]
    low, slot = plan_swap(team, bench, owned=["Dark Subterhuge"])
    assert (low.name, slot) == ("Quirk", 1)  # a plain Quirk is another line than the Dark one
    assert plan_swap(team, bench[:2], owned=["Dark Subterhuge"]) is None  # Flue became Afterburn, on the team
    assert plan_swap(team, bench[:1], owned=["Subterhuge"])[0].name == "Dark Quirk"
    team[3] = Card("Dark Quirk", 4, 300, 300)
    assert plan_swap(team, [Card("Aebex", 4, 0, 500)], owned=["Dark Subterhuge"])[1] == 3  # goes out, margin or not


def test_later_forms_read_cut_names_and_leave_unknown_ones_alone():
    assert T.later_forms("Dark Quirk")[-1] == "Dark Subterhuge"
    assert T.later_forms("Dark Centaurp...") == ("Dark Subterhuge",)
    assert T.later_forms("Ancestrike") == ("Kingly",) and "Pawthorne" in T.later_forms("Dandylion")
    assert T.later_forms("Afterburn") == T.later_forms("Aebex") == T.later_forms("Electro...") == ()


def test_a_kept_miscrit_at_the_level_cap_hands_its_slot_to_the_next_name():
    team = [Card(n, 20, 100 * i, 300) for i, n in enumerate(["Afterburn", "Dark Subterhu...", "Kingly", "Pawthorne"])]
    bench = [Card("Queenie", 25, 0, 500), Card("Wriggledon", 20, 100, 500)]
    names = ("Dark Subterhuge", "Kingly", "Pawthorne", "Wriggledon", "Queenie")
    assert T.waiting(team, names) == [] and T.plan_keep(team, bench, names) is None  # slots 2-4 are full
    assert T.waiting(team[:3], names) == ["Pawthorne", "Wriggledon", "Queenie"]  # one name not read: not full
    assert T.waiting([], names) == list(names)
    assert T.plan_keep(team, bench, names[1:]) == (bench[1], 1)  # Dark Subterhuge maxed: keep order, not level


@pytest.mark.parametrize("text, y", [("MAXLEVEL", 378), ("MAX LEVEL", 386), ("MAXILEVEL", 386), ("-MAX LEVELT", 386)])
def test_max_level_is_the_cap_not_a_name(text, y):
    # boxes from runs/2026-12-14T2258Z-agent, steps 5 and 9
    lines = [Line("Afterburn", 398, 342, 60, 12), Line(text, 386, y, 110, 14),
             Line("Dark Subterhu...", 408, 444, 78, 10), Line(text, 412, y + 102, 84, 14)]  # fmt: skip
    team, bench = cards(lines, 1354, 850)
    assert [(c.name, c.level, c.maxed) for c in team] == [("Afterburn", 35, True)]
    assert [(c.name, c.level, c.maxed) for c in bench] == [("Dark Subterhu...", 35, True)]


def test_a_long_name_with_one_misread_letter_still_matches():
    assert T.named("Bllghted Dandylion", ("Blighted Dandylion",))
    assert not T.named("Dark Squibee", ("Dark Sparkupine", "Squibee", "Dark Quirk"))
    assert not T.named("Blighted Flue", ("Blighted Flowerpiller", "Blighted Dandylion"))


def test_ratings_are_read_from_the_letter_on_the_portrait():
    # The 16 corners of a real My Miscrits screen (2026-12-15), as the user reads them.
    strip = Image.open(Path(__file__).parent / "fixtures" / "ratings.png").convert("RGB")
    expected = "B+ S A+ A+ S+ S A+ A B S A S C S+ S S".split()
    for i, rating in enumerate(expected):
        im = Image.new("RGB", (1356, 848), (220, 230, 240))
        im.paste(strip.crop((i * 25, 0, i * 25 + 25, 22)), (347, 357))
        for off in (-4, 0, 4):  # the OCR's name box wanders
            assert T.read_rating(im, Line("Name", 400 + off, 340, 60, 12)) == rating, i
    assert T.read_rating(Image.new("RGB", (1356, 848)), Line("Name", 400, 340, 60, 12)) is None


def test_the_best_rated_copy_goes_on_the_team():
    team = [T.Card(n, 30, 0, 0) for n in ("Afterburn", "Coraswine", "Dark Kang", "Weylani")]
    bench = [T.Card("Charix", 12, 1, 1, rating="B"), T.Card("Charix", 1, 2, 2, rating="S+")]
    card, slot = T.plan_keep(team, bench, ("Charix",))
    assert card.rating == "S+" and slot == 1
