"""Team shape, pressure and space metrics, per analysed frame and aggregated.

Works on the report's sampled frames (10 Hz, all 22 players), with positions
normalized for the team (it attacks toward x = 105, y = 0 is its left
touchline) and ordered by report role (index 0 = goalkeeper).

Contract (used by report; do not change the signatures):

- `per_frame(own, opp, ball, lines)` -> {name: (n,) array}, one entry per
  name in METRICS (NaN where it does not apply, e.g. ball unknown).
  - own: (n, 11, 2) the team, role order; opp: (n, 11, 2) the opponents in the
    same coordinates (any order); ball: (n, 2), NaN when unknown;
    lines: outfield lines back to front as indices into own[:, 1:] (the output
    of `formation.lines`).
- `aggregate(values, half, phase, since_change_s)` -> DataFrame with columns
  half (0 = match, 1, 2, 3 = extra time), phase, metric, value: the mean (or share) of every
  metric over the frames of each half and of each phase listed for it in
  METRICS. phase per frame is "in", "out" or "" (unknown); a frame is also
  "trans_in"/"trans_out" when since_change_s < states.TRANSITION_S. Dead-ball
  frames are not passed in.
"""

import numpy as np
import pandas as pd

from . import states
from .radar import PITCH_M

LANES = 5               # vertical channels: left, half-left, centre, half-right, right

# name -> (phases it is aggregated in, meaning). Labels for people live in the web app.
METRICS: dict[str, tuple[tuple[str, ...], str]] = {
    "gap_def_mid": (("all", "in", "out", "trans_in", "trans_out"), "back line to next line, mean x gap (m)"),
    "gap_mid_att": (("all", "in", "out", "trans_in", "trans_out"), "second-last line to front line (m)"),
    "press_dist": (("out", "trans_out"), "nearest outfield player to the ball (m)"),
    "press_count": (("out", "trans_out"), "outfield players within 10 m of the ball"),
    "behind_ball": (("in", "out", "trans_in", "trans_out"), "outfield players goal-side of the ball"),
    "block_high": (("out",), "share of time with line_height >= 45 m"),
    "block_mid": (("out",), "share of time with 30 <= line_height < 45 m"),
    "block_low": (("out",), "share of time with line_height < 30 m"),
    "space_share": (("all", "in", "out"), "share of the pitch nearer to this team than to the other"),
    "space_final_third": (("in",), "share of the opponent's final third (x >= 70) nearer to this team"),
    "field_tilt": (("in",), "share of possession time with the ball in the final third"),
    "lane_left": (("in",), "share of possession time with the ball in the left lane"),
    "lane_half_left": (("in",), "... half-left lane"),
    "lane_centre": (("in",), "... centre lane"),
    "lane_half_right": (("in",), "... half-right lane"),
    "lane_right": (("in",), "... right lane"),
}


PRESS_RADIUS_M = 10.0   # "within reach of the ball" for press_count
BLOCK_HIGH_M = 45.0     # back-line height from which the block is high
BLOCK_LOW_M = 30.0      # ... and below which it is low
FINAL_THIRD_X = PITCH_M[0] * 2 / 3
SPACE_CELL_M = 2.5      # grid cell for space control; see _space for the speed/stability trade-off
_CHUNK = 256            # frames per distance block: bounds memory at about chunk * cells * 11 floats

_PHASES = ("all", "in", "out", "trans_in", "trans_out")


def _line_gaps(outfield: np.ndarray, lines: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """Mean-x gaps (back line -> next, second-last -> front line); NaN with a single line."""
    n = len(outfield)
    if len(lines) < 2:
        return np.full(n, np.nan), np.full(n, np.nan)
    mean_x = [outfield[:, g, 0].mean(axis=1) for g in lines]
    return mean_x[1] - mean_x[0], mean_x[-1] - mean_x[-2]


def _space(own: np.ndarray, opp: np.ndarray, cell: float = SPACE_CELL_M) -> tuple[np.ndarray, np.ndarray]:
    """Voronoi control on a grid: shares of the whole pitch and of the final third nearer to `own`.

    Grid-cell centres are assigned to the nearest of the 22 players (goalkeepers
    included); a cell equidistant from both teams counts half. The squared
    distance splits into an x part and a y part, so each chunk builds
    (frames, rows, cols, 11) without a per-player loop.

    Cell size, measured on a real match (6.8k frames, against 0.5 m cells):
    5 m 0.3 s, error up to 0.035; 2.5 m 1.2 s, up to 0.015 (mean 0.002);
    1 m 13 s, up to 0.005. 2.5 m keeps 10k frames under 2 s and the error is
    far below what the per-half means can show.
    """
    nx, ny = round(PITCH_M[0] / cell), round(PITCH_M[1] / cell)
    gx = (np.arange(nx) + 0.5) * (PITCH_M[0] / nx)
    gy = (np.arange(ny) + 0.5) * (PITCH_M[1] / ny)
    third = gx >= FINAL_THIRD_X
    n = len(own)
    whole, final = np.full(n, np.nan), np.full(n, np.nan)

    def nearest(p: np.ndarray) -> np.ndarray:
        dx2 = (gx[None, :, None] - p[:, None, :, 0]) ** 2          # (c, nx, 11)
        dy2 = (gy[None, :, None] - p[:, None, :, 1]) ** 2          # (c, ny, 11)
        return (dy2[:, :, None, :] + dx2[:, None, :, :]).min(axis=3)   # (c, ny, nx)

    for i in range(0, n, _CHUNK):
        o, p = own[i:i + _CHUNK], opp[i:i + _CHUNK]
        d_own, d_opp = nearest(o), nearest(p)
        mine = (d_own < d_opp) + 0.5 * (d_own == d_opp)
        whole[i:i + _CHUNK] = mine.mean(axis=(1, 2))
        final[i:i + _CHUNK] = mine[:, :, third].mean(axis=(1, 2))
        bad = ~(np.isfinite(o).all(axis=(1, 2)) & np.isfinite(p).all(axis=(1, 2)))
        whole[i:i + _CHUNK][bad] = np.nan
        final[i:i + _CHUNK][bad] = np.nan
    return whole, final


def per_frame(own: np.ndarray, opp: np.ndarray, ball: np.ndarray,
              lines: list[list[int]]) -> dict[str, np.ndarray]:
    out = own[:, 1:]
    gap_def_mid, gap_mid_att = _line_gaps(out, lines)

    known = np.isfinite(ball).all(axis=1)
    dist = np.linalg.norm(out - ball[:, None, :], axis=2)            # NaN where the ball is unknown

    def where_known(v: np.ndarray) -> np.ndarray:
        return np.where(known, v, np.nan)

    # Same line_height as metrics.block, without its per-frame convex hull.
    height = np.sort(out[:, :, 0], axis=1)[:, :len(lines[0])].mean(axis=1)
    height_ok = np.isfinite(height)

    def share(mask: np.ndarray) -> np.ndarray:
        return np.where(height_ok, mask.astype(float), np.nan)

    space, space_final = _space(own, opp)

    lane = np.clip(np.floor(ball[:, 1] / PITCH_M[1] * LANES), 0, LANES - 1)   # NaN stays NaN (float)
    res = {
        "gap_def_mid": gap_def_mid,
        "gap_mid_att": gap_mid_att,
        "press_dist": dist.min(axis=1),
        "press_count": where_known((dist <= PRESS_RADIUS_M).sum(axis=1).astype(float)),
        "behind_ball": where_known((out[:, :, 0] < ball[:, None, 0]).sum(axis=1).astype(float)),
        "block_high": share(height >= BLOCK_HIGH_M),
        "block_mid": share((height >= BLOCK_LOW_M) & (height < BLOCK_HIGH_M)),
        "block_low": share(height < BLOCK_LOW_M),
        "space_share": space,
        "space_final_third": space_final,
        "field_tilt": where_known((ball[:, 0] >= FINAL_THIRD_X).astype(float)),
    }
    for k, name in enumerate(("lane_left", "lane_half_left", "lane_centre", "lane_half_right", "lane_right")):
        res[name] = where_known((lane == k).astype(float))
    return res


def aggregate(values: dict[str, np.ndarray], half: np.ndarray, phase: np.ndarray,
              since_change_s: np.ndarray) -> pd.DataFrame:
    recent = since_change_s < states.TRANSITION_S      # NaN (no change yet) compares False
    masks = {"all": np.ones(len(phase), bool), "in": phase == "in", "out": phase == "out",
             "trans_in": (phase == "in") & recent, "trans_out": (phase == "out") & recent}
    rows = []
    for h in (0, 1, 2, 3):
        in_half = half == h if h else np.ones(len(half), bool)
        for ph in _PHASES:
            m = in_half & masks[ph]
            if not m.any():
                continue
            for name, (phases_of, _) in METRICS.items():
                if ph not in phases_of:
                    continue
                v = values[name][m]
                v = v[np.isfinite(v)]
                if len(v):
                    rows.append({"half": h, "phase": ph, "metric": name, "value": float(v.mean())})
    return pd.DataFrame(rows, columns=["half", "phase", "metric", "value"])
