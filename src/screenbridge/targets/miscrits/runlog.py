"""GAME-SPECIFIC: the step log that the agent and recorded hand play both write.

runs/<folder>/steps.jsonl gets one JSON record per step, next to a half-size JPEG of the
screen the step acted on. These records are the data for teaching or testing a local
model later (docs/dataset.md):

    step, time, actor          who acted: agent, claude-mcp or cli
    frame, frame_scale, screen the JPEG, its scale (0.5) against screen [w, h], the pixel
                               grid that every point and box in the record uses
    state, text                the screen's name and its OCR lines with boxes
    action, point, to, why ... what was done, and the decision behind it if any
    refused                    when the paid-button guard or the window said no
    next_state                 the next record's state: what the action led to

Privacy: the player's name on a win summary is blacked out in the JPEG and left out of
the text. So is every line matching the SCREENBRIDGE_REDACT regex, set on the player's
own machine, so their name never has to be written into this repo.
"""

import json
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from ...capture import Capture
from ...errors import BridgeError
from ...ocr import Line, recognize
from . import screen as S

FRAME_SCALE = 0.5
AFTER_S = 1.0  # how long a recorded hand action waits before reading the screen it led to


def _hidden(screen: S.Screen) -> list[Line]:
    hidden = S.summary_name_lines(screen) if screen.state == "win" else []
    pattern = os.environ.get("SCREENBRIDGE_REDACT")
    if pattern:
        hidden += [ln for ln in screen.lines if re.search(pattern, ln.text, re.IGNORECASE) and ln not in hidden]
    return hidden


class RunLog:
    """Writes each record once the next step is known, so it can say what came of it."""

    def __init__(self, root: Path | None):
        self.root = root
        self.pending: dict | None = None
        if root:
            root.mkdir(parents=True, exist_ok=True)

    def write(self, step: int, shot: Capture, screen: S.Screen, entry: dict) -> None:
        if not self.root:
            return
        record = self.record(step, shot, screen, entry)
        self._flush(next_state=screen.state)
        self.pending = record

    def record(self, step: int, shot: Capture, screen: S.Screen, entry: dict) -> dict:
        """Saves the frame and returns the step's record, not yet written."""
        hidden = _hidden(screen)
        frame = f"{step:04d}.jpg"
        with Image.open(BytesIO(shot.png)) as im:
            im = im.convert("RGB")
            draw = ImageDraw.Draw(im)
            for ln in hidden:
                draw.rectangle([ln.x - 4, ln.y - 4, ln.x + ln.w + 4, ln.y + ln.h + 4], fill="black")
            im.thumbnail((round(im.width * FRAME_SCALE), round(im.height * FRAME_SCALE)))
            im.save(self.root / frame, quality=60)
        record = {
            "step": step,
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "frame": frame,
            "frame_scale": FRAME_SCALE,
            "screen": [shot.width, shot.height],
            "state": screen.state,
            "text": [ln.as_dict() for ln in screen.lines if ln not in hidden],
            **entry,
        }
        return record

    def append(self, record: dict) -> None:
        with (self.root / "steps.jsonl").open("a") as f:
            f.write(json.dumps(record) + "\n")

    def next_step(self) -> int:
        path = self.root / "steps.jsonl"
        return 1 + (sum(1 for _ in path.open()) if path.exists() else 0)

    def close(self) -> None:
        self._flush(next_state=None)

    def _flush(self, next_state: str | None) -> None:
        if self.pending is None or not self.root:
            return
        self.pending["next_state"] = next_state
        self.append(self.pending)
        self.pending = None


def recorded(bridge, root: Path, entry: dict, act: Callable[[], dict]) -> dict:
    """Does one hand action (the CLI's click, drag, key...) and logs it like an agent step:
    the screen before it, what was done, and the state of the screen a second after it."""
    log = RunLog(root)

    def read() -> tuple[Capture, S.Screen]:
        shot = bridge.screenshot()
        return shot, S.classify(recognize(shot.png), shot.width, shot.height)

    shot, screen = read()
    record = log.record(log.next_step(), shot, screen, {"actor": "cli", **entry})
    try:
        result = act()
    except BridgeError as exc:  # the guard refused, or another app is on top
        record.update(refused=str(exc), next_state=screen.state)
        log.append(record)
        raise
    time.sleep(AFTER_S)
    record["next_state"] = read()[1].state
    log.append(record)
    return {**result, "recorded": record["frame"], "state": screen.state, "next_state": record["next_state"]}
