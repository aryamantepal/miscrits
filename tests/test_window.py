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


def test_matches_exact_title():
    window = pick_window([info(3, "Godot", title="Miscrits")], "Miscrits")
    assert window is not None and window.window_id == 3


def test_ignores_partial_title_matches_in_other_apps():
    assert pick_window([info(4, "Google Chrome", title="Miscrits wiki")], "Miscrits") is None


def test_ignores_overlays_and_small_windows():
    windows = [info(5, "Miscrits", layer=25), info(6, "Miscrits", w=40, h=20)]
    assert pick_window(windows, "Miscrits") is None


def test_prefers_the_largest_window():
    windows = [info(7, "Miscrits", w=400, h=300), info(8, "Miscrits", w=1280, h=720)]
    window = pick_window(windows, "Miscrits")
    assert window is not None and window.window_id == 8
