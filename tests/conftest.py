import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from screenbridge.capture import Capture
from screenbridge.coords import Bounds
from screenbridge.ocr import Line
from screenbridge.window import Window

SCREENS = Path(__file__).parent / "fixtures" / "screens"


def load_screen(name: str) -> tuple[list[Line], int, int]:
    """OCR output saved from a real 1354x850 game screenshot (username removed)."""
    data = json.loads((SCREENS / f"{name}.json").read_text())
    lines = [Line(d["text"], *d["box"]) for d in data["lines"]]
    return lines, data["width"], data["height"]


def blank_capture(width: int = 1354, height: int = 850) -> Capture:
    buf = BytesIO()
    Image.new("RGB", (width, height), "darkgreen").save(buf, format="PNG")
    window = Window(1, 1, "Miscrits", "Miscrits", Bounds(0, 33, 1512, 949))
    return Capture(buf.getvalue(), window, width, height, 0.8952, 2.0, "t")


@pytest.fixture
def screens():
    return load_screen
