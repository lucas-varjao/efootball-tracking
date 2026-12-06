"""Roles and formations, after Bialkowski et al. (2014), "Large-scale analysis
of soccer matches using spatiotemporal tracking data".

Players swap places all the time, so a formation is a set of roles, not of
players. In every frame each outfield player takes one of 10 roles (minimum
total distance between his position relative to the team's centre and the
role's mean relative position); the role means are then recomputed and the
two steps repeat until they settle. The goalkeeper is a role of his own: the
slot that stays nearest the team's goal in each tracking segment.

Positions here are normalized: the team attacks toward x = 105.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment

OUTFIELD = 10
EM_ITERS = 20
LINE_PENALTY = 25.0     # m^2, cost of one more line when naming a formation
MAX_LINES = 4           # formations are named with at most 4 outfield lines


def goalkeepers(x: np.ndarray, segment: np.ndarray) -> np.ndarray:
    """Goalkeeper slot per frame: lowest mean x in the frame's segment. x is (n, 11)."""
    gk = np.empty(len(x), int)
    for s in np.unique(segment):
        m = segment == s
        gk[m] = int(np.argmin(x[m].mean(axis=0)))
    return gk


def _outfield(xy: np.ndarray, gk: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Outfield positions (n, 10, 2) and their slot numbers (n, 10)."""
    n = len(xy)
    keep = np.ones(xy.shape[:2], bool)
    keep[np.arange(n), gk] = False
    slots = np.broadcast_to(np.arange(xy.shape[1]), keep.shape)[keep].reshape(n, OUTFIELD)
    return xy[keep].reshape(n, OUTFIELD, 2), slots


def assign_roles(xy: np.ndarray, segment: np.ndarray,
                 fit: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Role of every slot in every frame.

    xy: (n, 11, 2) normalized positions, segment: (n,) tracking segment ids,
    fit: (n,) frames the templates are learnt from (default all); dead-ball
    shapes (a corner's crowd) would bend them. Every frame gets roles.
    Returns roles (n, 11) with 0 = goalkeeper and 1-10 = outfield roles, and
    the outfield role templates (10, 2) relative to the outfield centre.
    """
    fit = np.ones(len(xy), bool) if fit is None or not fit.any() else fit
    gk = goalkeepers(xy[:, :, 0], segment)
    out, slots = _outfield(xy, gk)
    rel = out - out.mean(axis=1, keepdims=True)
    longest = max(np.unique(segment[fit]), key=lambda s: (segment[fit] == s).sum())
    templates = rel[fit & (segment == longest)].mean(axis=0)   # slots are stable inside a segment
    assign = np.tile(np.arange(OUTFIELD), (len(xy), 1))
    for _ in range(EM_ITERS):
        new = np.empty_like(assign)
        for i in range(len(rel)):
            cost = ((rel[i, :, None] - templates[None]) ** 2).sum(axis=2)
            r, c = linear_sum_assignment(cost)
            new[i, r] = c
        templates = np.stack([rel[fit][new[fit] == k].mean(axis=0) for k in range(OUTFIELD)])
        done = (new == assign).all()
        assign = new
        if done:
            break
    roles = np.zeros(xy.shape[:2], int)
    np.put_along_axis(roles, slots, assign + 1, axis=1)
    return roles, templates


def lines(x: np.ndarray, penalty: float = LINE_PENALTY) -> list[list[int]]:
    """Group outfield roles into lines from back to front, by their mean x.

    Sorted x values are cut into at most MAX_LINES contiguous groups,
    minimizing the spread inside each group (sum of squared deviations) plus
    `penalty` per group. Tuned on the Avispa x Udinese match against its
    lineup screen (see data/explore/lines.py).
    Returns role indices per line.
    """
    order = np.argsort(x)
    xs = x[order]
    n = len(xs)

    def sse(i: int, j: int) -> float:
        seg = xs[i:j]
        return float(((seg - seg.mean()) ** 2).sum())

    # best[k][j]: cost of the first j players in k lines; cut[k][j]: where the last line starts.
    best = np.full((MAX_LINES + 1, n + 1), np.inf)
    cut = np.zeros((MAX_LINES + 1, n + 1), int)
    best[0, 0] = 0.0
    for k in range(1, MAX_LINES + 1):
        for j in range(1, n + 1):
            for i in range(j):
                c = best[k - 1, i] + sse(i, j) + penalty
                if c < best[k, j]:
                    best[k, j], cut[k, j] = c, i
    k = int(np.argmin(best[:, n]))
    groups, j = [], n
    while k > 0:
        groups.append(order[cut[k, j]:j].tolist())
        j, k = cut[k, j], k - 1
    return groups[::-1]


def label(groups: list[list[int]]) -> str:
    return "-".join(str(len(g)) for g in groups)


def role_order(templates: np.ndarray) -> np.ndarray:
    """Map EM roles (0-9) to display numbers 2-11: by line back to front, then top to bottom."""
    groups = lines(templates[:, 0])
    ordered = [k for g in groups for k in sorted(g, key=lambda k: templates[k, 1])]
    number = np.empty(OUTFIELD, int)
    number[ordered] = np.arange(2, OUTFIELD + 2)
    return number
