"""Finds the page in a photo, lays it flat and evens the light."""

from __future__ import annotations

from itertools import product

import numpy as np
from PIL import Image, ImageFilter

Point = tuple[float, float]
Side = tuple[float, float]  # slope and start: position = slope * index + start

# --- finding the page ---------------------------------------------------------

SEARCH_SIZE = 400      # the page is looked for in a small copy with this long side
STEP = 5               # an edge is a change in brightness over this many pixels
SLOPES = np.linspace(-0.6, 0.6, 61)
FAINT, CLEAR = 0.035, 0.04  # change in brightness, as a logarithm: white paper on a light table gives about 0.1
SHORTEST = 0.12 * SEARCH_SIZE


def find_page(photo: Image.Image) -> list[Point] | None:
    """The four corners of a page lying on something darker: top left, top right, bottom right, bottom left.

    Works with ratios of brightness, so shadows do not matter, and in each colour, because
    white paper on a light wooden table differs mainly in blue. Returns None unless
    all four sides are clearly there.
    """
    small = photo.convert("RGB")
    scale = SEARCH_SIZE / max(small.size)
    small = small.resize((round(small.width * scale), round(small.height * scale)), Image.Resampling.BOX)
    small = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1))  # drops print
    light = np.log(np.asarray(small, float) + 12)
    height, width = light.shape[:2]
    if min(height, width) <= 4 * STEP:
        return None

    across, down = np.zeros((height, width)), np.zeros((height, width))
    across[:, STEP // 2:STEP // 2 + width - STEP] = _strongest(light[:, STEP:] - light[:, :-STEP])
    down[STEP // 2:STEP // 2 + height - STEP] = _strongest(light[STEP:] - light[:-STEP])
    # Paper is brighter than what surrounds it, so each side has its own direction of change.
    edges = [np.maximum(across, 0), np.maximum(-across, 0), np.maximum(down, 0), np.maximum(-down, 0)]
    sides = [_straight_lines(e) for e in edges[:2]] + [_straight_lines(e.T) for e in edges[2:]]
    clear = [_widened(e) > CLEAR for e in edges]

    best, best_score = None, 0.0
    for left, right, top, bottom in product(*sides):
        corners = np.array([_crossing(left, top), _crossing(right, top), _crossing(right, bottom), _crossing(left, bottom)])
        if not _plausible(corners, width, height):
            continue
        a, b, c, d = corners
        support = [_share_on(m, *ends) for m, ends in zip(clear, ((a, d), (b, c), (a, b), (d, c)), strict=True)]
        score = (min(support) + sum(support) / 4) * _area(corners) ** 0.05  # of two equal candidates, the larger
        if min(support) > 0.6 and score > best_score:
            best, best_score = corners / scale, score
    return None if best is None else [(float(x), float(y)) for x, y in best]


def _strongest(change: np.ndarray) -> np.ndarray:
    """Of the three colours, the one that changes most."""
    colour = np.abs(change).argmax(axis=2)
    return np.take_along_axis(change, colour[..., None], axis=2)[..., 0]


def _straight_lines(edge: np.ndarray, count: int = 7) -> list[Side]:
    """The strongest roughly vertical lines (Hough transform): x = slope * y + start."""
    height, width = edge.shape
    y, x = np.nonzero(edge > FAINT)
    if not len(x):
        return []
    weight, pad = np.minimum(edge[y, x], 0.15), int(SLOPES[-1] * height) + 2
    size = width + 2 * pad
    votes = np.stack([np.bincount(np.round(x - s * y).astype(int) + pad, weight, size)[:size] for s in SLOPES])
    votes += 0.6 * (np.roll(votes, 1, axis=1) + np.roll(votes, -1, axis=1))
    middle = SLOPES[:, None] * height / 2 + np.arange(size)[None] - pad
    found = []
    for _ in range(count):
        s, b = np.unravel_index(votes.argmax(), votes.shape)
        if votes[s, b] < SHORTEST / SEARCH_SIZE * height * FAINT:
            break
        found.append((float(SLOPES[s]), float(b - pad)))
        votes[(np.abs(middle - middle[s, b]) < 8) & (np.abs(SLOPES - SLOPES[s]) < 0.25)[:, None]] = 0
    return found


def _widened(edge: np.ndarray) -> np.ndarray:
    picture = Image.fromarray(np.minimum(edge * 600, 255).astype("uint8")).filter(ImageFilter.MaxFilter(3))
    return np.asarray(picture, float) / 600


def _crossing(upright: Side, level: Side) -> Point:
    """Where x = a*y + b meets y = c*x + d."""
    (a, b), (c, d) = upright, level
    x = (a * d + b) / (1 - a * c)
    return x, c * x + d


def _plausible(corners: np.ndarray, width: int, height: int) -> bool:
    slack = 0.03 * SEARCH_SIZE
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = corners
    inside = (corners > -slack).all() and (corners[:, 0] < width + slack).all() and (corners[:, 1] < height + slack).all()
    return bool(inside and min(bx - ax, cx - dx, dy - ay, cy - by) > SHORTEST)


def _area(corners: np.ndarray) -> float:
    x, y = corners[:, 0], corners[:, 1]
    return float(abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2)


def _share_on(clear: np.ndarray, start: np.ndarray, end: np.ndarray) -> float:
    """How much of this side runs along a visible edge."""
    points = start + (end - start) * np.linspace(0.03, 0.97, 40)[:, None]
    x = np.clip(points[:, 0].round().astype(int), 0, clear.shape[1] - 1)
    y = np.clip(points[:, 1].round().astype(int), 0, clear.shape[0] - 1)
    return float(clear[y, x].mean())


def share_inside(corners: list[Point], points: list[Point]) -> float:
    """How many of these points lie within the four corners. 0 if there are no points."""
    def inside(x: float, y: float) -> bool:
        sides = zip(corners, corners[1:] + corners[:1], strict=True)
        return all((bx - ax) * (y - ay) >= (by - ay) * (x - ax) for (ax, ay), (bx, by) in sides)
    return sum(inside(*p) for p in points) / len(points) if points else 0.0


def lay_flat(photo: Image.Image, corners: list[Point]) -> Image.Image:
    """Undo the perspective and cut away everything around the page."""
    a, b, c, d = (np.array(p) for p in corners)
    width = round(max(np.linalg.norm(b - a), np.linalg.norm(c - d)))
    height = round(max(np.linalg.norm(d - a), np.linalg.norm(c - b)))
    target = [(0, 0), (width, 0), (width, height), (0, height)]
    # Pillow wants the way back, from the flat page to the photo: eight unknowns, two equations for each corner.
    equations = [row for (u, v), (x, y) in zip(target, corners, strict=True)
                 for row in ((u, v, 1, 0, 0, 0, -x * u, -x * v), (0, 0, 0, u, v, 1, -y * u, -y * v))]
    way_back = np.linalg.solve(np.array(equations, float), np.array(corners, float).ravel()).tolist()
    flat, rim = photo.transform((width, height), Image.Transform.PERSPECTIVE, way_back, Image.Resampling.BICUBIC), max(width, height) // 200
    return flat.crop((rim, rim, width - rim, height - rim))  # without the dark line at the edge


# --- light --------------------------------------------------------------------

def even_light(page: Image.Image) -> Image.Image:
    """Remove shadows: divide by the brightness of the paper around each point. Evenly lit scans stay untouched."""
    paper = page.resize((max(1, page.width // 16), max(1, page.height // 16)), Image.Resampling.BOX)
    paper = paper.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    if np.ptp(np.percentile(np.asarray(paper), (5, 95))) < 35:
        return page
    ground = np.maximum(np.asarray(paper.resize(page.size, Image.Resampling.BILINEAR), "uint16"), 40)
    return Image.fromarray(np.minimum(np.asarray(page, "uint16") * 240 // ground, 255).astype("uint8"))
