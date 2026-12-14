import pytest

from screenbridge.coords import MAX_EDGE, MAX_PIXELS, Bounds, image_scale, image_size, to_screen
from screenbridge.errors import BridgeError


def test_small_window_is_one_pixel_per_point():
    assert image_scale(1280, 720) == 1.0
    assert image_size(Bounds(0, 0, 1280, 720)) == (1280, 720)


def test_large_window_is_scaled_into_model_limits():
    width, height = image_size(Bounds(0, 0, 1728, 1117))
    assert max(width, height) <= MAX_EDGE
    assert width * height <= MAX_PIXELS * 1.01
    assert width / height == pytest.approx(1728 / 1117, rel=0.01)


def test_to_screen_offsets_by_window_origin():
    bounds = Bounds(100, 50, 1280, 720)
    assert to_screen(0, 0, bounds) == (100, 50)
    assert to_screen(640, 360, bounds) == (740, 410)


def test_to_screen_undoes_image_scaling():
    bounds = Bounds(0, 25, 1728, 1117)
    width, height = image_size(bounds)
    x, y = to_screen(width / 2, height / 2, bounds)
    assert x == pytest.approx(1728 / 2, abs=1)
    assert y == pytest.approx(25 + 1117 / 2, abs=1)


@pytest.mark.parametrize("x,y", [(-1, 10), (10, -1), (1280, 10), (10, 720)])
def test_to_screen_rejects_points_outside_the_image(x, y):
    with pytest.raises(BridgeError, match="outside the screenshot"):
        to_screen(x, y, Bounds(0, 0, 1280, 720))
