"""End-to-end check of the coordinate contract, without the game.

Opens a window with a red square, screenshots it through the bridge, finds the square in
the image, clicks its center and presses space, then asks the window what it received.
This catches Retina, title bar and resize mistakes that unit tests cannot. It takes focus
and moves the real cursor for about two seconds.

    uv run python scripts/selftest.py
"""

import json
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path

from PIL import Image

from screenbridge.bridge import Bridge
from screenbridge.errors import BridgeError
from screenbridge.window import activate_app

TITLE = "screenbridge-selftest"
SPACE_KEYCODE = 0x31


def red_center(png: bytes) -> tuple[float, float]:
    image = Image.open(BytesIO(png)).convert("RGB")
    xs, ys = [], []
    for y in range(image.height):
        for x in range(image.width):
            r, g, b = image.getpixel((x, y))
            if r > 200 and g < 90 and b < 90:
                xs.append(x)
                ys.append(y)
    if not xs:
        raise SystemExit("FAIL: red square not found in the screenshot")
    return sum(xs) / len(xs), sum(ys) / len(ys)


def wait_for_window(bridge: Bridge, pid: int, timeout_s: float = 20) -> None:
    """Wait for the test window, activating its process: launched from a terminal while a
    fullscreen app is in front, it opens in another Space and stays there."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            bridge.window()
            time.sleep(0.5)  # let it draw
            return
        except BridgeError:
            if time.monotonic() > deadline:
                raise
            activate_app(pid)
            time.sleep(0.5)


def main() -> int:
    window_script = Path(__file__).with_name("selftest_window.py")
    with tempfile.TemporaryDirectory() as tmp:
        log_path = Path(tmp) / "events.json"
        proc = subprocess.Popen([sys.executable, str(window_script), str(log_path)])
        try:
            bridge = Bridge(TITLE, by="title")
            wait_for_window(bridge, proc.pid)
            shot = bridge.screenshot()
            x, y = red_center(shot.png)
            print(f"screenshot {shot.width}x{shot.height}, {shot.capture_px_per_point:g} capture px/pt;"
                  f" red square center at image ({x:.1f}, {y:.1f})")  # fmt: skip
            bridge.click(x, y)
            bridge.key(["space"])
            time.sleep(0.5)
            events = json.loads(log_path.read_text())
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    print(f"window received: {events}")
    hits = [e for e in events["mouse_down"] if e["in_target"]]
    # Only check for our own key: real typing during the test also reaches the window.
    ok = len(events["mouse_down"]) == 1 and hits and SPACE_KEYCODE in events["keys"]
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
