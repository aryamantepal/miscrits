"""GAME-SPECIFIC: know where the player stands, and walk to the healer and back.

The camera follows the player, so two overworld screens of one place differ by how far the
player walked. Phase correlation measures that shift, and the overlap's correlation confirms
it. An atlas holds frames with known positions per place: a new frame that matches one of
them gets a position, and, as play moves on, new frames join the atlas. The way back to a
place's exit is then a path over positions the player has already stood on.

The healer (the user, 2026-12-15): Miscrian Forest's gate leads to Sunfall Kingdom, whose
Healing chapel holds the Miscrit Healer. He heals the whole team for 10 Virtue, which
refills by itself, and takes nothing when the team is at full health.
"""

import heapq
import json
from dataclasses import dataclass
from functools import cached_property
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

ATLAS = Path(__file__).parent / "atlas"  # the healer's route, as walked on 2026-12-15
FOREST, KINGDOM, TEMPLE = "forest", "kingdom", "temple"

VIEW = (1356, 848)  # every position is in pixels of this view
BOX = (110, 100, 1300, 740)  # the part without the fixed buttons
SIZE = (595, 320)  # BOX at half scale
FEET = (676, 422)  # where the player stands on the screen
SURE = 0.6  # correlation of the overlap for a match
NODE_PX = 130  # a new position joins the atlas this far from every known one
HOP = (470, 250)  # the longest walk one click is asked for, in x and y
ARRIVED = 45
SPOTS = 3  # the atlas node by the first search spots


def gray(png: bytes | Path) -> np.ndarray:
    with Image.open(BytesIO(png) if isinstance(png, bytes) else png) as im:
        im = im.convert("L")
        if im.size != SIZE:
            im = im.resize(VIEW).crop(BOX).resize(SIZE)
        return np.asarray(im, dtype=np.float32)


def _spectrum(view: np.ndarray) -> np.ndarray:
    a = view.copy()
    a[95:180, 250:320] = a.mean()  # the player never moves on the screen
    a -= a.mean()
    return np.fft.rfft2(a * np.outer(np.hanning(SIZE[1]), np.hanning(SIZE[0])))


def _overlap(a: np.ndarray, b: np.ndarray, dx: int, dy: int) -> float:
    """Correlation of the shared part, if b's view is a's moved by (dx, dy) half pixels."""
    h, w = a.shape
    if abs(dx) > 0.75 * w or abs(dy) > 0.75 * h:
        return 0.0
    pa = a[max(dy, 0) : h + min(dy, 0), max(dx, 0) : w + min(dx, 0)]
    pb = b[max(-dy, 0) : h + min(-dy, 0), max(-dx, 0) : w + min(-dx, 0)]
    pa, pb = pa - pa.mean(), pb - pb.mean()
    norm = float(np.sqrt((pa * pa).sum() * (pb * pb).sum()))
    return float((pa * pb).sum()) / norm if norm else 0.0


@dataclass
class Node:
    place: str
    x: int
    y: int
    view: np.ndarray

    @cached_property
    def spectrum(self) -> np.ndarray:
        return _spectrum(self.view)


def shift(a: Node, b: Node) -> tuple[int, int, float]:
    """(dx, dy) the player walked from a to b, in screen pixels, and how sure that is."""
    f = a.spectrum * np.conj(b.spectrum)
    r = np.fft.irfft2(f / (np.abs(f) + 1e-3), s=(SIZE[1], SIZE[0]))
    y, x = np.unravel_index(int(r.argmax()), r.shape)
    best = (0, 0, 0.0)
    for dx in (int(x), int(x) - SIZE[0]):  # the peak wraps around
        for dy in (int(y), int(y) - SIZE[1]):
            sure = _overlap(a.view, b.view, dx, dy)
            if sure > best[2]:
                best = (2 * dx, 2 * dy, sure)
    return best


@dataclass(frozen=True)
class Where:
    place: str
    x: int
    y: int
    node: int  # the nearest known position


@dataclass(frozen=True)
class Door:
    """Something to click in a place, from a position near it."""

    near: tuple[int, int] | None  # stand here first; None: from anywhere in the place
    at: tuple[int, int]  # then click here; both in the place's coordinates


DOORS = {
    (FOREST, "to the kingdom"): Door((90, -44), (-26, 4)),
    (KINGDOM, "to the chapel"): Door((322, 536), (611, 705)),
    (KINGDOM, "to the forest"): Door((18, 8), (132, -114)),
    (TEMPLE, "the healer"): Door(None, (492, -307)),
    (TEMPLE, "to the kingdom"): Door(None, (-63, 31)),
}


class Atlas:
    def __init__(self, folder: Path = ATLAS, grown: Path | None = None):
        """folder ships with the code; grown is where positions found in play are kept."""
        self.grown = grown
        self.nodes: list[Node] = []
        self.edges: dict[int, set[int]] = {}
        self.last: Where | None = None
        source = grown if grown and (grown / "index.json").exists() else folder
        index = json.loads((source / "index.json").read_text())
        for n in index["nodes"]:
            self.nodes.append(Node(n["place"], n["x"], n["y"], gray(source / n["file"])))
        for a, b in index["edges"]:
            self._join(a, b)

    def _join(self, a: int, b: int) -> None:
        if a != b:
            self.edges.setdefault(a, set()).add(b)
            self.edges.setdefault(b, set()).add(a)

    def save(self, folder: Path | None = None) -> None:
        folder = folder or self.grown
        if folder is None:
            return
        folder.mkdir(parents=True, exist_ok=True)
        nodes = []
        for i, n in enumerate(self.nodes):
            name = f"{i:04d}.png"
            if not (folder / name).exists():
                Image.fromarray(n.view.astype(np.uint8)).save(folder / name)
            nodes.append({"file": name, "place": n.place, "x": n.x, "y": n.y})
        edges = sorted((a, b) for a, near in self.edges.items() for b in near if a < b)
        tmp = folder / "index.json.tmp"
        tmp.write_text(json.dumps({"nodes": nodes, "edges": edges}) + "\n")
        tmp.replace(folder / "index.json")

    def nearest(self, place: str, x: float, y: float) -> int:
        here = [i for i, n in enumerate(self.nodes) if n.place == place]
        return min(here, key=lambda i: (self.nodes[i].x - x) ** 2 + (self.nodes[i].y - y) ** 2)

    def locate(self, png: bytes) -> Where | None:
        """Where the player stands, or None if no known view overlaps this one enough.
        An outdoor position far from the known ones joins the atlas."""
        view = Node("", 0, 0, gray(png))
        last = self.last

        def far(i: int) -> float:
            n = self.nodes[i]
            if last is None or n.place != last.place:
                return 1e9
            return (n.x - last.x) ** 2 + (n.y - last.y) ** 2

        best, found = SURE, None
        for i in sorted(range(len(self.nodes)), key=far):
            n = self.nodes[i]
            dx, dy, sure = shift(n, view)
            if sure > best:
                best, found = sure, (n.place, n.x + dx, n.y + dy)
                if sure > 0.8:
                    break
        if found is None:
            return None
        place, x, y = found
        i = self.nearest(place, x, y)
        if place not in (KINGDOM, TEMPLE) and (self.nodes[i].x - x) ** 2 + (self.nodes[i].y - y) ** 2 > NODE_PX**2:
            self.nodes.append(Node(place, x, y, view.view))
            came_from = last.node if last and last.place == place else i
            i = len(self.nodes) - 1
            self._join(came_from, i)
            self.save()
        self.last = Where(place, x, y, i)
        return self.last

    def path(self, a: int, b: int) -> list[int]:
        """Node indexes from a to b along walks already made; [] if they aren't joined."""
        queue, done = [(0.0, a, [a])], set()
        while queue:
            cost, i, path = heapq.heappop(queue)
            if i == b:
                return path
            if i in done:
                continue
            done.add(i)
            for j in self.edges.get(i, ()):
                p, q = self.nodes[i], self.nodes[j]
                heapq.heappush(queue, (cost + float(np.hypot(p.x - q.x, p.y - q.y)), j, [*path, j]))
        return []

    def toward(self, here: Where, goal: tuple[int, int]) -> tuple[float, float] | None:
        """The next point to click on the way to goal, in VIEW pixels; None once there."""
        if np.hypot(goal[0] - here.x, goal[1] - here.y) <= ARRIVED:
            return None
        path = self.path(here.node, self.nearest(here.place, *goal))
        for i in path:
            n = self.nodes[i]
            off = np.hypot(n.x - here.x, n.y - here.y)
            if off > ARRIVED and not (i == path[0] and len(path) > 1 and off < NODE_PX):
                return on_screen(here, (n.x, n.y))
        return on_screen(here, goal)


def on_screen(here: Where, at: tuple[int, int], hop: bool = True) -> tuple[float, float]:
    """Where a place's point is on the screen; with hop, no farther than one click walks."""
    dx, dy = at[0] - here.x, at[1] - here.y
    scale = min(1.0, HOP[0] / max(abs(dx), 1), HOP[1] / max(abs(dy), 1)) if hop else 1.0
    return FEET[0] + dx * scale, FEET[1] + dy * scale
