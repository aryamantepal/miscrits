from screenbridge.ocr import Line, blocks, normalize


def test_cyrillic_lookalikes_become_latin():
    assert normalize("Кeер") == "Keep"
    assert normalize("XР") == "XP"


def test_stacked_button_lines_join_into_one_block():
    train = Line("TRAIN", 664, 164, 60, 16)
    price = Line("for 2 C", 660, 184, 64, 16)
    other = Line("EVOLVENOW", 778, 162, 124, 18)
    joined = blocks([train, price, other])
    assert sorted(b.text for b in joined) == ["EVOLVENOW", "TRAIN for 2 C"]
    assert next(b for b in joined if b.text.startswith("TRAIN")).contains(690, 179)


def test_far_apart_lines_stay_separate():
    assert len(blocks([Line("Afterburn", 400, 196, 64, 13), Line("Ancestrike", 406, 242, 68, 12)])) == 2
