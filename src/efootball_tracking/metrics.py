"""Team block metrics and heatmaps, from normalized positions (attack toward x = 105).

All metrics use the 10 outfield players (the goalkeeper would stretch length
and area for nothing):

- line_height: mean x of the back line (its size from the team's formation),
  in metres from the team's own goal line.
- length: from the deepest outfield player to the most advanced one.
- width: from the player nearest one touchline to the one nearest the other.
- area: area of the convex hull of the outfield players (compactness: smaller
  is more compact).
- centroid_x: mean x of the outfield players.
"""

import numpy as np

from .radar import PITCH_M

METRICS = ("line_height", "length", "width", "area", "centroid_x")
HEAT_CELL = 5.0
HEAT_SHAPE = (int(np.ceil(PITCH_M[1] / HEAT_CELL)), int(np.ceil(PITCH_M[0] / HEAT_CELL)))  # rows (y), cols (x)


def _hull_area(pts: np.ndarray) -> float:
    """Convex hull area of (k, 2) points (monotone chain + shoelace)."""
    p = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def turn(o, a, b) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def half(seq):
        h: list[np.ndarray] = []
        for q in seq:
            while len(h) >= 2 and turn(h[-2], h[-1], q) <= 0:
                h.pop()
            h.append(q)
        return h

    hull = np.array(half(p)[:-1] + half(p[::-1])[:-1])
    if len(hull) < 3:
        return 0.0
    x, y = hull[:, 0], hull[:, 1]
    return float(0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))))


def block(out: np.ndarray, back_line: int) -> dict[str, np.ndarray]:
    """Block metrics per frame for outfield positions (n, 10, 2)."""
    x, y = out[:, :, 0], out[:, :, 1]
    xs = np.sort(x, axis=1)
    return {
        "line_height": xs[:, :back_line].mean(axis=1),
        "length": xs[:, -1] - xs[:, 0],
        "width": y.max(axis=1) - y.min(axis=1),
        "area": np.array([_hull_area(f) for f in out]),
        "centroid_x": x.mean(axis=1),
    }


def heatmap(x: np.ndarray, y: np.ndarray, weight: float = 1.0) -> np.ndarray:
    """Counts per HEAT_CELL square, rows from y = 0, columns from x = 0."""
    h = np.zeros(HEAT_SHAPE)
    r = np.clip((y // HEAT_CELL).astype(int), 0, HEAT_SHAPE[0] - 1)
    c = np.clip((x // HEAT_CELL).astype(int), 0, HEAT_SHAPE[1] - 1)
    np.add.at(h, (r, c), weight)
    return h
