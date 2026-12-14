from screenbridge.window import pick_window


def info(number, owner, title="", w=1280, h=720, layer=0, pid=42):
    return {
        "kCGWindowNumber": number,
        "kCGWindowOwnerPID": pid,
        "kCGWindowOwnerName": owner,
        "kCGWindowName": title,
        "kCGWindowLayer": layer,
        "kCGWindowBounds": {"X": 10, "Y": 30, "Width": w, "Height": h},
    }


def test_matches_owner_name_case_insensitively():
    window = pick_window([info(1, "Finder"), info(2, "Miscrits")], "miscrits")
    assert window is not None and window.window_id == 2
    assert (window.bounds.x, window.bounds.y) == (10, 30)


def test_titles_are_ignored_by_default():
    # A terminal tab named after the project once won over the game.
    windows = [info(3, "cmux", title="miscrits", w=1512, h=949), info(4, "Google Chrome", title="Miscrits")]
    assert pick_window(windows, "Miscrits") is None


def test_matches_exact_title_when_asked():
    windows = [info(5, "python3", title="screenbridge-selftest"), info(6, "Chrome", title="screenbridge-selftest wiki")]
    window = pick_window(windows, "screenbridge-selftest", by="title")
    assert window is not None and window.window_id == 5


def test_ignores_overlays_and_small_windows():
    windows = [info(7, "Miscrits", layer=25), info(8, "Miscrits", w=40, h=20)]
    assert pick_window(windows, "Miscrits") is None


def test_prefers_the_largest_window():
    windows = [info(9, "Miscrits", w=400, h=300), info(10, "Miscrits", w=1280, h=720)]
    window = pick_window(windows, "Miscrits")
    assert window is not None and window.window_id == 10
