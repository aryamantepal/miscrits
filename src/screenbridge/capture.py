"""Capture one window: from the window server, or with the system `screencapture` tool.

The tool ships with macOS and keeps working on macOS 15+, where the SDK marks
CGWindowListCreateImage obsolete.
"""

import subprocess
import tempfile
import time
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


# Right after a switch to a fullscreen Space the window is already listed as on screen,
# but screencapture cannot read it until the switch finishes. That failure is retried
# for this long; any other failure is reported at once.
NOT_READY_RETRY_S = 2.0
NOT_READY_INTERVAL_S = 0.25
_NOT_READY = "could not create image from window"


def _screencapture(window_id: int, out: Path) -> None:
    # -x: no sound, -o: no window shadow (keeps the image aligned with the bounds)
    cmd = ["/usr/sbin/screencapture", "-x", "-o", "-t", "png", "-l", str(window_id), str(out)]
    deadline = time.monotonic() + NOT_READY_RETRY_S
    while True:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        except subprocess.TimeoutExpired as e:
            raise BridgeError(
                f"screencapture did not finish within {e.timeout:g}s for window {window_id}."
            ) from e
        if proc.returncode == 0 and out.exists():
            return
        detail = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        if _NOT_READY not in detail:
            raise BridgeError(f"screencapture failed for window {window_id}: {detail}")
        if time.monotonic() >= deadline:
            raise BridgeError(
                f"screencapture failed for window {window_id}: {detail} (retried for "
                f"{NOT_READY_RETRY_S:g}s). The window is probably in a Space that is not "
                "showing; bring the game to the front and try again."
            )
        time.sleep(NOT_READY_INTERVAL_S)


def _quartz(window_id: int) -> Image.Image | None:
    """The window's picture straight from the window server: about 0.1 s, where screencapture
    takes 0.7 s. None if this macOS won't give it, and then screencapture is used."""
    import Quartz

    shoot = getattr(Quartz, "CGWindowListCreateImage", None)
    if shoot is None:
        return None
    image = shoot(
        Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow, window_id,
        Quartz.kCGWindowImageBoundsIgnoreFraming,
    )  # fmt: skip
    if image is None:
        return None
    size = (Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image))
    if min(size) < 2 or Quartz.CGImageGetBitsPerPixel(image) != 32:
        return None
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
    return Image.frombuffer("RGB", size, bytes(data), "raw", "BGRX", Quartz.CGImageGetBytesPerRow(image), 1)


def _with_tool(window_id: int) -> Image.Image:
    with tempfile.TemporaryDirectory(prefix="screenbridge-") as tmp:
        raw_path = Path(tmp) / "raw.png"
        _screencapture(window_id, raw_path)
        with Image.open(raw_path) as raw:
            raw.load()
            return raw.convert("RGB")


def capture(window: Window) -> Capture:
    timestamp = datetime.now(UTC).isoformat(timespec="milliseconds")
    image = _quartz(window.window_id) or _with_tool(window.window_id)
    capture_scale = image.width / window.bounds.width
    size = image_size(window.bounds)
    if image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    buf = BytesIO()
    image.save(buf, format="PNG", compress_level=1)
    return Capture(
        png=buf.getvalue(),
        window=window,
        width=size[0],
        height=size[1],
        image_px_per_point=image_scale(window.bounds.width, window.bounds.height),
        capture_px_per_point=capture_scale,
        timestamp=timestamp,
    )
