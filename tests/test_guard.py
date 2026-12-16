from io import BytesIO

import pytest
from PIL import Image

from conftest import blank_capture, load_screen
from screenbridge.errors import BridgeError
from screenbridge.ocr import Line
from screenbridge.targets.miscrits.guard import PaidButtonGuard, check


def center(lines, text):
    return next(ln for ln in lines if ln.text == text).center


@pytest.mark.parametrize("name, point", [
    ("train_paid", (690, 179)),   # TRAIN for 2: where TRAIN NOW was a moment earlier
    ("train_paid", (840, 180)),   # EVOLVE NOW for 16
    ("train_free", (840, 180)),   # EVOLVE NOW for 18, next to the free button
    ("overworld", (1012, 50)),    # a currency + button
    ("overworld", (885, 52)),     # the + that buys Virtue
    ("overworld", (755, 52)),     # the Virtue bar, just past its icon
    ("overworld", (737, 30)),     # the clover above the icon
    ("overworld", (1043, 80)),    # the bottom icon at the top right
    ("overworld", (968, 780)),    # Get Miscrits (shop)
    ("inventory_potions", (583, 185)),  # the Inventory's gold +
    ("inventory_potions", (728, 185)),  # grey +
    ("inventory_others", (874, 185)),   # green +
    ("train_confirm", (629, 476)),      # Yes, under "... for 1 Platinum?"
    ("train_confirm", (660, 500)),      # anywhere else under that question
    ("train_confirm", (957, 264)),      # the up arrow that opened it
    ("train_free", (957, 264)),         # the up arrow, with no dialog
    ("train_free", (957, 226)),         # the star
    ("train_free", (957, 190)),         # the gear
])  # fmt: skip
def test_paid_buttons_and_shop_are_refused(name, point):
    lines, w, h = load_screen(name)
    with pytest.raises(BridgeError, match="Refused"):
        check(lines, *point, w, h)


def test_free_buttons_are_allowed():
    lines, w, h = load_screen("train_free")
    check(lines, *center(lines, "TRAIN NOW"), w, h)
    battle, w, h = load_screen("battle_turn")
    check(battle, *center(battle, "BRIMSTONE"), w, h)
    check(battle, *center(battle, "Capture!"), w, h)
    world, w, h = load_screen("overworld")
    check(world, 570, 470, w, h)  # a stump
    check(world, 737, 52, w, h)  # the Virtue icon: heals for Virtue, which refills
    confirm, w, h = load_screen("train_confirm")
    check(confirm, *center(confirm, "No"), w, h)  # the way out of a paid dialog
    check(confirm, 829, 375, w, h)  # its X
    free, w, h = load_screen("train_free")
    check(free, 957, 305, w, h)  # the XP hexagon: owned XP Tokens
    bag, w, h = load_screen("inventory_potions")
    check(bag, *center(bag, "Others"), w, h)  # a tab, just under the currency row


def test_a_paid_button_appearing_on_the_second_read_is_refused():
    reads = iter([[Line("TRAIN NOW", 640, 172, 108, 16)],
                  [Line("TRAIN", 664, 164, 60, 16), Line("for 2", 660, 184, 64, 16)]])  # fmt: skip
    guard = PaidButtonGuard(read=lambda png: next(reads), sleep=lambda s: None)
    with pytest.raises(BridgeError, match="costs currency"):
        guard(blank_capture, 690, 179)


def test_moving_text_near_the_point_is_refused():
    reads = iter([[Line("Keep", 598, 548, 42, 16)], [Line("Keep", 598, 568, 42, 16)]])
    guard = PaidButtonGuard(read=lambda png: next(reads), sleep=lambda s: None)
    with pytest.raises(BridgeError, match="still moving"):
        guard(blank_capture, 618, 560)


def test_a_still_screen_passes():
    lines, _, _ = load_screen("battle_turn")
    guard = PaidButtonGuard(read=lambda png: lines, sleep=lambda s: None)
    guard(blank_capture, *center(lines, "BRIMSTONE"))


def run_guard(first, second, x, y):
    reads = iter([first, second])
    guard = PaidButtonGuard(read=lambda png: next(reads), sleep=lambda s: None)
    guard(blank_capture, x, y)


def test_numbers_counting_up_beside_a_still_button_pass():
    cont = Line("Continue", 640, 684, 76, 18)
    run_guard([cont, Line("+3", 600, 620, 20, 14)], [cont, Line("+7", 600, 620, 20, 14), Line("+2", 700, 640, 20, 14)],
              678, 693)  # fmt: skip


def test_a_button_arriving_under_the_point_is_refused():
    with pytest.raises(BridgeError, match="still moving"):
        run_guard([Line("Level Up!", 600, 400, 90, 18)],
                  [Line("Level Up!", 600, 400, 90, 18), Line("Continue", 640, 684, 76, 18)], 678, 693)  # fmt: skip


def test_agreeing_is_refused_anywhere_while_a_price_shows():
    lines = [Line("Spend 50 for 2 gems?", 500, 300, 200, 16), Line("OK", 1100, 700, 20, 16)]
    with pytest.raises(BridgeError, match="agrees"):
        check(lines, 1110, 708, 1354, 850)
    check(lines[1:], 1110, 708, 1354, 850)  # no price on screen: OK is fine


def _train_panel_png(icons: str) -> bytes:
    """A screenshot with the Train panel's icon column from a real one pasted in."""
    from io import BytesIO
    from pathlib import Path

    from PIL import Image

    canvas = Image.new("RGB", (1354, 850), (90, 60, 140))  # purple panel art
    with Image.open(Path(__file__).parent / "fixtures" / f"train_icons_{icons}.png") as crop:
        canvas.paste(crop, (920, 170))
    buf = BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def test_the_xp_hexagon_is_allowed_where_the_paid_arrow_would_be():
    lines, w, h = load_screen("train_free")
    check(lines, 957, 264, w, h, _train_panel_png("low_level"))  # Lv1: the hexagon is the third icon
    with pytest.raises(BridgeError, match="up arrow"):
        check(lines, 957, 264, w, h, _train_panel_png("stat_up"))  # the yellow arrow buys stat points
    with pytest.raises(BridgeError, match="up arrow"):
        check(lines, 957, 264, w, h)  # no picture to look at: refused
    with pytest.raises(BridgeError, match="gear and star"):
        check(lines, 957, 226, w, h, _train_panel_png("low_level"))
    check(lines, 957, 305, w, h, _train_panel_png("stat_up"))  # the hexagon under the arrow


def test_an_empty_third_slot_is_refused():
    blank = BytesIO()
    Image.new("RGB", (1354, 850), (90, 60, 140)).save(blank, format="PNG")
    lines, w, h = load_screen("train_free")
    with pytest.raises(BridgeError, match="up arrow"):
        check(lines, 957, 264, w, h, blank.getvalue())


@pytest.mark.parametrize("size, ok", [((1354, 850), True), ((1440, 900), True), ((1728, 1085), True),
                                      ((1280, 748), False), ((1354, 900), False)])  # fmt: skip
def test_a_view_of_another_shape_is_refused(size, ok):
    if ok:
        return check([], size[0] / 2, size[1] / 2, *size)
    with pytest.raises(BridgeError, match="fullscreen"):
        check([], size[0] / 2, size[1] / 2, *size)


@pytest.mark.parametrize("text", ["Battle Arena", "Find Match", "Ranked Battle", "Challenge"])
def test_competitive_battles_are_never_started(text):
    lines = [Line(text, 600, 400, 90, 20)]
    with pytest.raises(BridgeError, match="competitive"):
        check(lines, 640, 410, 1354, 850)
    check(lines, 200, 700, 1354, 850)  # elsewhere is fine


def test_wild_battles_are_not_taken_for_competitive_ones():
    for text in ("Search for Miscrit", "Win 20 Wild Battles", "Abilities", "It's your turn!"):
        check([Line(text, 600, 400, 90, 20)], 640, 410, 1354, 850)


def test_a_still_button_read_with_and_without_its_space_passes():
    # gemma-4: TRAIN NOW was refused 7 times in a row as "still moving".
    run_guard([Line("TRAIN NOW", 642, 170, 106, 16)], [Line("TRAINNOW", 642, 170, 108, 18)], 695, 178)
    with pytest.raises(BridgeError, match="still moving"):
        run_guard([Line("TRAIN NOW", 642, 170, 106, 16)], [Line("TRAINNOW", 642, 190, 108, 18)], 695, 178)


def test_a_price_is_seen_when_the_ocr_drops_the_space():
    with pytest.raises(BridgeError, match="costs currency"):
        check([Line("TRAINfor 5", 642, 170, 106, 16)], 695, 178, 1354, 850)
