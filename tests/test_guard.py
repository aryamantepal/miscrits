import pytest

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
    ("overworld", (968, 780)),    # Get Miscrits (shop)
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
