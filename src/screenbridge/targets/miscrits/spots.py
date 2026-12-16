"""GAME-SPECIFIC: find likely search spots (tree stumps) in an overworld screenshot.

Stumps are clusters of red-brown bark, some with a tan cut top. Colour finds candidates;
the agent confirms each by hovering it and reading the "Search for Miscrit" tooltip, so
false candidates (logs, tree trunks, the path) only cost a hover.
"""

from io import BytesIO

import numpy as np
from PIL import Image

CELL = 6  # px per grid cell when grouping coloured pixels
MIN_FILL = 0.35  # share of a cell's pixels that must be stump-coloured
# Screen areas covered by the game's UI (fractions): top bar, left menu, friends bar.
UI = [(0.0, 0.0, 1.0, 0.12), (0.0, 0.0, 0.08, 0.75), (0.2, 0.88, 0.8, 1.0), (0.96, 0.3, 1.0, 0.38)]


def _mask(rgb: np.ndarray) -> np.ndarray:
    r, g, b = (rgb[..., i].astype(np.int16) for i in range(3))
    bark = (r > 100) & (r < 180) & (g > 50) & (g < 105) & (b > 30) & (b < 75) & (r - g > 40)
    top = (r > 185) & (r < 240) & (g > 140) & (g < 195) & (b > 75) & (b < 125) & (r - b > 90)
    return bark | top


def _components(grid: np.ndarray) -> list[list[tuple[int, int]]]:
    seen = np.zeros_like(grid, dtype=bool)
    comps = []
    rows, cols = grid.shape
    for r0, c0 in zip(*np.nonzero(grid)):
        if seen[r0, c0]:
            continue
        stack, comp = [(r0, c0)], []
        seen[r0, c0] = True
        while stack:
            r, c = stack.pop()
            comp.append((r, c))
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols and grid[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    stack.append((nr, nc))
        comps.append(comp)
    return comps


def candidates(png: bytes, player: tuple[float, float]) -> list[tuple[float, float]]:
    """Stump-shaped colour blobs, nearest the player first, as screenshot pixels."""
    with Image.open(BytesIO(png)) as im:
        rgb = np.asarray(im.convert("RGB"))
    height, width = rgb.shape[:2]
    mask = _mask(rgb)
    rows, cols = height // CELL, width // CELL
    grid = mask[: rows * CELL, : cols * CELL].reshape(rows, CELL, cols, CELL).mean(axis=(1, 3)) >= MIN_FILL
    found = []
    for comp in _components(grid):
        rs = [r for r, _ in comp]
        cs = [c for _, c in comp]
        w = (max(cs) - min(cs) + 1) * CELL
        h = (max(rs) - min(rs) + 1) * CELL
        if len(comp) < 5 or not (24 <= w <= 140 and 12 <= h <= 72 and 0.9 <= w / h <= 3.6):
            continue
        x = (min(cs) + max(cs) + 1) / 2 * CELL
        y = (min(rs) + max(rs) + 1) / 2 * CELL
        if any(x0 * width <= x <= x1 * width and y0 * height <= y <= y1 * height for x0, y0, x1, y1 in UI):
            continue
        if all((x - fx) ** 2 + (y - fy) ** 2 > 40**2 for fx, fy in found):
            found.append((x, y))
    px, py = player
    return sorted(found, key=lambda p: (p[0] - px) ** 2 + (p[1] - py) ** 2)


def _brown_ground(rgb: np.ndarray) -> bool:
    """Is the area brown earth rather than grass? By the median pixel of the middle."""
    h, w = rgb.shape[:2]
    r, g, b = np.median(rgb[h // 8 : h * 7 // 8 : 4, w // 10 : w * 9 // 10 : 4].reshape(-1, 3), axis=0)
    return r > g + 20 and g > b


def objects(png: bytes, player: tuple[float, float]) -> list[tuple[float, float]]:
    """Anything small that isn't green, nearest the player first: stumps, and also rocks, logs,
    chopped wood, flowers and glowing spots, which can be searched too (Hidden Forest,
    2026-12-15). Paths and fences are too large. The tooltip decides, as for stumps."""
    with Image.open(BytesIO(png)) as im:
        rgb = np.asarray(im.convert("RGB")).astype(np.int16)
    height, width = rgb.shape[:2]
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    glow = (g > 205) & (b > 150) & (g - r > 25)
    if _brown_ground(rgb):
        # Mount Gemma: everything is brown earth and rock, so plants are what stands out, and
        # the pale tops of mushrooms and stones.
        mask = (g - r > 4) | ((r > 180) & (g > 125) & (r - g < 70)) | ((np.abs(r - b) < 22) & (r > 95)) | glow
    else:
        mask = ((g - np.maximum(r, b) < 8) & (rgb.max(axis=2) > 95)) | glow
    rows, cols = height // CELL, width // CELL
    grid = mask[: rows * CELL, : cols * CELL].reshape(rows, CELL, cols, CELL).mean(axis=(1, 3)) >= MIN_FILL
    px, py = player
    found = []
    for comp in _components(grid):
        rs, cs = [r for r, _ in comp], [c for _, c in comp]
        w, h = (max(cs) - min(cs) + 1) * CELL, (max(rs) - min(rs) + 1) * CELL
        if len(comp) < 4 or w > 230 or h > 160:
            continue
        # the cell nearest the middle: an L-shaped object's middle may be grass
        mr, mc = sum(rs) / len(rs), sum(cs) / len(cs)
        row, col = min(comp, key=lambda p: (p[0] - mr) ** 2 + (p[1] - mc) ** 2)
        x, y = (col + 0.5) * CELL, (row + 0.5) * CELL
        if any(x0 * width <= x <= x1 * width and y0 * height <= y <= y1 * height for x0, y0, x1, y1 in UI):
            continue
        if abs(x - px) < 45 and abs(y - py) < 90:  # the player
            continue
        if all((x - fx) ** 2 + (y - fy) ** 2 > 25**2 for fx, fy in found):
            found.append((x, y))
    return sorted(found, key=lambda p: (p[0] - px) ** 2 + (p[1] - py) ** 2)
