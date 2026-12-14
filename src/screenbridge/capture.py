"""Capture one window with the system `screencapture` tool.

The tool ships with macOS and keeps working on macOS 15+, where the SDK marks
CGWindowListCreateImage obsolete.
"""

import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from PIL import Image

from .coords import image_scale, image_size
from .errors import BridgeError
from .window import Window


@dataclass(frozen=True)
class Capture:
    png: bytes
    window: Window
    width: int
    height: int
    image_px_per_point: float
    capture_px_per_point: float
    timestamp: str

    def metadata(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "window": self.window.as_dict(),
            "image": {"width": self.width, "height": self.height},
            "image_px_per_point": round(self.image_px_per_point, 4),
            "capture_px_per_point": round(self.capture_px_per_point, 4),
            "coordinates": (
                "click/move/drag take x,y in this image's pixels, origin at the top left "
                "of the window frame (title bar included)"
            ),
        }


def capture(window: Window) -> Capture:
    timestamp = datetime.now(UTC).isoformat(timespec="milliseconds")
    with tempfile.TemporaryDirectory(prefix="screenbridge-") as tmp:
        raw_path = Path(tmp) / "raw.png"
        # -x: no sound, -o: no window shadow (keeps the image aligned with the bounds)
        cmd = ["/usr/sbin/screencapture", "-x", "-o", "-t", "png", "-l", str(window.window_id)]
        proc = subprocess.run(
            [*cmd, str(raw_path)], capture_output=True, text=True, timeout=15, check=False
        )
        if proc.returncode != 0 or not raw_path.exists():
            detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
            raise BridgeError(f"screencapture failed for window {window.window_id}: {detail}")
        with Image.open(raw_path) as raw:
            raw.load()
            image = raw.convert("RGB")

    capture_scale = image.width / window.bounds.width
    size = image_size(window.bounds)
    if image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    buf = BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return Capture(
        png=buf.getvalue(),
        window=window,
        width=size[0],
        height=size[1],
        image_px_per_point=image_scale(window.bounds.width, window.bounds.height),
        capture_px_per_point=capture_scale,
        timestamp=timestamp,
    )
