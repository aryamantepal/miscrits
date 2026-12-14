"""The coordinate contract between screenshots and input.

Window bounds come from Quartz in points (global display space, origin at the top
left of the main display). On Retina displays the raw capture has 2 pixels per point.
The screenshot we return is resampled to `image_scale(...)` pixels per point, and
click/move/drag take x,y in that image's pixels. Both sides compute the scale from the
window's current size, so neither needs state from the other.

The size limits match what vision models accept without resizing (Claude resizes
images with a long edge over 1568 px or more than ~1.15 megapixels). If the model
received a silently resized image, its coordinates would no longer match.
"""

import math
from dataclasses import asdict, dataclass

from .errors import BridgeError

MAX_EDGE = 1568
MAX_PIXELS = 1_150_000


@dataclass(frozen=True)
class Bounds:
    """A window frame in global display points, title bar included."""

    x: float
    y: float
    width: float
    height: float

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def image_scale(
    width_pt: float,
    height_pt: float,
    max_edge: int = MAX_EDGE,
    max_pixels: int = MAX_PIXELS,
) -> float:
    """Image pixels per window point: 1.0 unless the window is too big for the limits."""
    if width_pt <= 0 or height_pt <= 0:
        raise BridgeError(f"window has no area ({width_pt}x{height_pt} points)")
    return min(
        1.0,
        max_edge / max(width_pt, height_pt),
        math.sqrt(max_pixels / (width_pt * height_pt)),
    )


def image_size(bounds: Bounds) -> tuple[int, int]:
    scale = image_scale(bounds.width, bounds.height)
    return max(1, round(bounds.width * scale)), max(1, round(bounds.height * scale))


def to_screen(x: float, y: float, bounds: Bounds) -> tuple[float, float]:
    """Map screenshot pixel (x, y) to a global display point for CGEvent."""
    width, height = image_size(bounds)
    if not (0 <= x < width and 0 <= y < height):
        raise BridgeError(
            f"({x}, {y}) is outside the screenshot, which is {width}x{height} pixels. "
            "Take a new screenshot if the window changed size."
        )
    scale = image_scale(bounds.width, bounds.height)
    return bounds.x + x / scale, bounds.y + y / scale
