"""GAME-SPECIFIC: move to new ground on Mount Gemma, instead of circling one clearing.

Searching alone never got anywhere: in 500 battles the player stayed in the clearing by the
entrance, as the random walks ran into its walls (2026-12-16). This keeps a travel.Atlas of
the mountain, which grows as the player walks, and reads floor from cliff in its views: the
floor is paler. Paths run over that floor to ground far from every patch already played.
Positions are in pixels, from the first view of the overnight-3 run.
"""

import heapq
from collections import Counter
from pathlib import Path

import numpy as np

from .travel import BOX, FEET, HOP, Atlas, Node, Where, gray

MOUNTAIN = "gemma"
FOLDER = Path(__file__).parent / "atlas_gemma"
HOME = (0, 0)  # the clearing by the entrance, where the enemies are known to be easy
CLEARING = (HOME, (-500, -220), (420, -200))  # and its two ends
# Between the two torches: the way out, to the village and its Battle Arena.
ENTRANCE, ENTRANCE_PX = (402, 124), 230
FAR_PX = 600  # a new patch is this far from every patch played before
WORTH_PX = 270  # with nothing new this far away, go back to a known patch instead
MOVED_PX = 40  # a walk shorter than this ran into something
BAD_PX = 70  # and then this much around its target is left alone
NEAR_PX = 60  # this near to a goal is there
MAX_HOPS = 25
CELL = 24  # floor is read in squares of this many screen pixels
FLOOR, ROUGH = 96, 20  # a floor square's least mean and largest spread; cliffs are about 85
Cell = tuple[int, int]


def cell(x: float, y: float) -> Cell:
    return round(x / CELL), round(y / CELL)


def floor_cells(node: Node) -> dict[Cell, bool]:
    """Every square of the node's view: is it floor? The player's own figure is left out."""
    found = {}
    for y in range(10, node.view.shape[0] - 10, CELL // 2):
        for x in range(10, node.view.shape[1] - 10, CELL // 2):
            sx, sy = BOX[0] + 2 * x - FEET[0], BOX[1] + 2 * y - FEET[1]
            if abs(sx) < 45 and -130 < sy < 25:
                continue
            part = node.view[y - 8 : y + 8, x - 8 : x + 8]
            found[cell(node.x + sx, node.y + sy)] = bool(part.mean() > FLOOR and part.std() < ROUGH)
    return found


class Roam:
    def __init__(self, atlas: Atlas, look=floor_cells):
        self.atlas, self.look = atlas, look
        self.votes: Counter[Cell] = Counter()
        self.looked = 0
        self.patches: list[tuple[int, int]] = [*CLEARING]  # played, the longest ago first
        self.again: tuple[int, int] | None = None  # the known patch it's going back to
        self.target: Cell | None = None  # the new ground it's walking to
        self.bad: list[tuple[float, float]] = []  # targets that a walk didn't get nearer to
        self.hop: tuple[Where, tuple[float, float]] | None = None  # the last walk: from, to
        self.here: Where | None = None

    def locate(self, png: bytes) -> Where | None:
        self.here = self.atlas.locate(png)
        if self.here:
            self._read(Node(self.here.place, self.here.x, self.here.y, gray(png)))
        return self.here

    def _read(self, view: Node) -> None:
        for node in [*self.atlas.nodes[self.looked :], view]:
            for at, floor in self.look(node).items():
                self.votes[at] = max(-6, min(6, self.votes[at] + (1 if floor else -1)))
        self.looked = len(self.atlas.nodes)

    def arrived(self, here: Where) -> None:
        """The player stands still again: did the last walk get anywhere?"""
        if self.hop:
            start, to = self.hop
            left = np.hypot(to[0] - here.x, to[1] - here.y)
            if apart(start, here) < MOVED_PX or left > 0.7 * np.hypot(to[0] - start.x, to[1] - start.y):
                self.bad.append(to)
            self.hop = None

    def is_new(self, here: Where) -> bool:
        return all(np.hypot(here.x - x, here.y - y) >= FAR_PX for x, y in self.patches)

    def settle(self, here: Where) -> None:
        """Play here from now on."""
        self.again = self.target = None
        self.patches = [p for p in self.patches if np.hypot(here.x - p[0], here.y - p[1]) >= FAR_PX / 2]
        self.patches.append((here.x, here.y))

    def _floor(self, at: Cell, feet: Cell) -> bool:
        if max(abs(at[0] - feet[0]), abs(at[1] - feet[1])) <= 2:
            return True  # the player stands there
        x, y = at[0] * CELL, at[1] * CELL
        if self.votes[at] <= 0 or np.hypot(x - ENTRANCE[0], y - ENTRANCE[1]) < ENTRANCE_PX:
            return False
        return not any(np.hypot(x - bx, y - by) < BAD_PX for bx, by in self.bad)

    def reach(self, here: Where) -> dict[Cell, tuple[float, Cell]]:
        """Every floor square the player can walk to: how far, and the square before it. The
        edge of the floor costs more, so paths keep off it."""
        feet = cell(here.x, here.y)
        floor: dict[Cell, bool] = {}

        def ok(at: Cell) -> bool:
            if at not in floor:
                floor[at] = self._floor(at, feet)
            return floor[at]

        around = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
        done: dict[Cell, tuple[float, Cell]] = {}
        queue = [(0.0, feet, feet)]
        while queue:
            cost, at, before = heapq.heappop(queue)
            if at in done:
                continue
            done[at] = (cost, before)
            for i, j in around:
                to = (at[0] + i, at[1] + j)
                if to not in done and ok(to):
                    edge = sum(not ok((to[0] + a, to[1] + b)) for a, b in around)
                    heapq.heappush(queue, (cost + CELL * float(np.hypot(i, j)) * (1 + edge / 4), to, at))
        return done

    def _step(self, here: Where, goal: Cell, done: dict) -> tuple[float, float] | None:
        """The point to click next: the farthest one on the path with nothing but floor between."""
        path = [goal]
        while done[path[-1]][1] != path[-1]:
            path.append(done[path[-1]][1])
        path.reverse()
        best = path[min(2, len(path) - 1)]
        for at in path[1:]:
            dx, dy = at[0] * CELL - here.x, at[1] * CELL - here.y
            if abs(dx) > HOP[0] or abs(dy) > HOP[1]:
                break
            n = max(2, int(np.hypot(dx, dy) // 12))
            if all(cell(here.x + dx * k / n, here.y + dy * k / n) in done for k in range(n + 1)):
                best = at
        to = best[0] * CELL, best[1] * CELL
        if np.hypot(to[0] - here.x, to[1] - here.y) < CELL:
            return None
        self.hop = (here, to)
        return FEET[0] + to[0] - here.x, FEET[1] + to[1] - here.y

    def outward(self, here: Where) -> tuple[float, float] | None:
        """The next point to click on the way to a new patch: the nearest floor far enough from
        every patch played, or as far as can be. With none, the patch played longest ago.
        None once there."""
        done = self.reach(here)

        def newness(at: Cell) -> float:
            return min(np.hypot(at[0] * CELL - x, at[1] * CELL - y) for x, y in self.patches)

        feet = cell(here.x, here.y)
        near = self.target and np.hypot(self.target[0] - feet[0], self.target[1] - feet[1]) * CELL <= NEAR_PX
        if self.target not in done or near:
            goal = max(done, key=lambda at: (min(newness(at), FAR_PX + 2 * CELL), -done[at][0]))
            if near and newness(goal) < newness(feet) + 3 * CELL:
                return None  # as new as it gets
            self.target = goal
        goal = self.target
        if self.again is None and newness(goal) < WORTH_PX:
            self.again = next((p for p in self.patches if np.hypot(here.x - p[0], here.y - p[1]) >= FAR_PX / 2), None)
        if self.again:  # stick to it: choosing anew at every step went back and forth
            return self._back(here, done, self.again)
        return self._step(here, goal, done)

    def homeward(self, here: Where) -> tuple[float, float] | None:
        return self._back(here, self.reach(here), HOME)

    def _back(self, here: Where, done: dict, to: tuple[int, int]) -> tuple[float, float] | None:
        if np.hypot(to[0] - here.x, to[1] - here.y) <= NEAR_PX:
            return None
        goal = min(done, key=lambda at: np.hypot(at[0] * CELL - to[0], at[1] * CELL - to[1]))
        return self._step(here, goal, done)


def apart(a: Where, b: Where) -> float:
    return float(np.hypot(a.x - b.x, a.y - b.y))
