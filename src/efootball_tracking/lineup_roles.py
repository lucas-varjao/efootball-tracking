"""Lineup cards placed on the pitch and matched to the report's roles, so the
average-formation pitch can show faces and names."""

import numpy as np

from .lineup import PITCH, Card

LAYOUT_PHASE = {"defence": "out", "attack": "in", "": "all"}


def pitch_xy(c: Card, layout: str | None = None) -> tuple[float, float]:
    """Card centre on the lineup pitch: x 0..1 left to right, y 0 own goal line .. 1 opponent's.
    With `layout`, its place on that layout (Card.at) instead."""
    x, y = c.at[layout] if layout else (c.x, c.y)
    x0, y0, x1, y1 = PITCH
    return (x - x0) / (x1 - x0), (y1 - y) / (y1 - y0)


def match_roles(cards: list[Card], roles: dict[int, tuple[float, float]]) -> dict[int, int]:
    """Card index -> report role (1 = goalkeeper), by shape.

    `roles` are the team's mean role positions (normalized: attacking toward
    x = 105, y = 0 on the team's left). The lineup screen draws the team
    attacking up, so its left touchline is the team's left. Both shapes are
    centred and scaled per axis, then matched by least squares; the "GO" card
    (or the deepest) is the goalkeeper.
    """
    from scipy.optimize import linear_sum_assignment

    if len(cards) < 8 or 1 not in roles:
        return {}
    gk = next((i for i, c in enumerate(cards) if c.position == "GO"),
              min(range(len(cards)), key=lambda i: pitch_xy(cards[i])[1]))
    ci = [i for i in range(len(cards)) if i != gk]
    ri = [r for r in sorted(roles) if r != 1]
    a = np.array([[pitch_xy(cards[i])[1] * 105, pitch_xy(cards[i])[0] * 68] for i in ci])
    b = np.array([roles[r] for r in ri])

    def std(m):
        return (m - m.mean(axis=0)) / np.where(m.std(axis=0) > 0, m.std(axis=0), 1)

    cost = ((std(a)[:, None, :] - std(b)[None, :, :]) ** 2).sum(axis=2)
    rows, cols = linear_sum_assignment(cost)
    return {gk: 1, **{ci[r]: ri[c] for r, c in zip(rows, cols, strict=True)}}
