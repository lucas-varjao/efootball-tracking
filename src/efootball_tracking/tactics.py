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
  half (0 = match, 1, 2), phase, metric, value: the mean (or share) of every
  metric over the frames of each half and of each phase listed for it in
  METRICS. phase per frame is "in", "out" or "" (unknown); a frame is also
  "trans_in"/"trans_out" when since_change_s < states.TRANSITION_S. Dead-ball
  frames are not passed in.
"""

import numpy as np
import pandas as pd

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


def per_frame(own: np.ndarray, opp: np.ndarray, ball: np.ndarray,
              lines: list[list[int]]) -> dict[str, np.ndarray]:
    raise NotImplementedError


def aggregate(values: dict[str, np.ndarray], half: np.ndarray, phase: np.ndarray,
              since_change_s: np.ndarray) -> pd.DataFrame:
    raise NotImplementedError
