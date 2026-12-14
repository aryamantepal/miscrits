"""On-device text recognition (Apple Vision) for screenshots.

Boxes are in the screenshot's pixels, origin top left, the same space click() takes.
"""

from dataclasses import dataclass
from io import BytesIO

from PIL import Image

from .errors import BridgeError


# Vision sometimes returns Cyrillic look-alikes for Latin letters in game fonts ("Кeер").
_CONFUSABLES = str.maketrans("АВЕКМНОРСТХаеорсхуіКЅ", "ABEKMHOPCTXaeopcxyiKS")


def normalize(text: str) -> str:
    return text.translate(_CONFUSABLES)


@dataclass(frozen=True)
class Line:
    text: str
    x: float
    y: float
    w: float
    h: float
    confidence: float = 1.0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def contains(self, px: float, py: float, mx: float = 0, my: float = 0) -> bool:
        return self.x - mx <= px <= self.x + self.w + mx and self.y - my <= py <= self.y + self.h + my

    def as_dict(self) -> dict:
        return {"text": self.text, "box": [round(self.x), round(self.y), round(self.w), round(self.h)]}


def recognize(png: bytes) -> list[Line]:
    import Vision
    from Foundation import NSData

    with Image.open(BytesIO(png)) as im:
        width, height = im.size
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
        NSData.dataWithBytes_length_(png, len(png)), None
    )
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(False)
    request.setRecognitionLanguages_(["en-US"])
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise BridgeError(f"text recognition failed: {error}")
    lines = []
    for obs in request.results() or []:
        candidate = obs.topCandidates_(1)[0]
        box = obs.boundingBox()  # normalized, origin bottom left
        lines.append(
            Line(
                text=normalize(str(candidate.string())),
                x=box.origin.x * width,
                y=(1 - box.origin.y - box.size.height) * height,
                w=box.size.width * width,
                h=box.size.height * height,
                confidence=float(candidate.confidence()),
            )
        )
    return lines


def blocks(lines: list[Line], max_gap: float = 12) -> list[Line]:
    """Join lines stacked in one button ("TRAIN" over "for 2") into single blocks.

    Two lines join when their x ranges overlap and the vertical gap is under max_gap.
    """
    merged: list[Line] = []
    for line in sorted(lines, key=lambda ln: (ln.y, ln.x)):
        for i, block in enumerate(merged):
            overlap = min(block.x + block.w, line.x + line.w) - max(block.x, line.x)
            gap = line.y - (block.y + block.h)
            if overlap > 0 and -line.h < gap < max_gap:
                x0, y0 = min(block.x, line.x), min(block.y, line.y)
                x1 = max(block.x + block.w, line.x + line.w)
                y1 = max(block.y + block.h, line.y + line.h)
                merged[i] = Line(f"{block.text} {line.text}", x0, y0, x1 - x0, y1 - y0)
                break
        else:
            merged.append(line)
    return merged
