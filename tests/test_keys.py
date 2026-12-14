import pytest

from screenbridge.errors import BridgeError
from screenbridge.keys import MAX_SEQUENCE, parse_combo, parse_sequence


def test_plain_key():
    combo = parse_combo("space")
    assert (combo.keycode, combo.flags, combo.modifier_keycodes) == (0x31, 0, ())


def test_aliases_and_case():
    assert parse_combo("Esc").keycode == parse_combo("escape").keycode == 0x35
    assert parse_combo("enter").keycode == 0x24


def test_modifiers_combine():
    combo = parse_combo("cmd+shift+a")
    assert combo.keycode == 0x00
    assert combo.flags == 0x100000 | 0x020000
    assert combo.modifier_keycodes == (0x37, 0x38)


def test_repeated_modifier_counts_once():
    assert parse_combo("shift+shift+a").modifier_keycodes == (0x38,)


@pytest.mark.parametrize("bad", ["", "+", "shift+", "hyper+a", "nosuchkey"])
def test_bad_names_are_rejected(bad):
    with pytest.raises(BridgeError):
        parse_combo(bad)


def test_sequence_limits():
    with pytest.raises(BridgeError):
        parse_sequence([])
    with pytest.raises(BridgeError):
        parse_sequence(["a"] * (MAX_SEQUENCE + 1))
    assert [c.keycode for c in parse_sequence(["down", "return"])] == [0x7D, 0x24]

