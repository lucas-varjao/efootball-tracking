"""Dead ball and transitions, per frame, from the tracks.

Dead ball is the time from a stoppage (ball out, foul, offside, goal) until
the restart is taken: kick-offs, throw-ins, corners, free kicks and goal kicks
while they are being set up. Once the restart is played the frame is open play
again. Dead-ball frames are left out of every aggregate of the report.

What the radar shows of it: the game cuts to a replay or cut-scene (radar off)
for most stoppages, so the ball going out over the goal line, fouls and goals
end the segment within a frame or two. The set-up of the restart is often on
the radar, at the start of the next segment or within one: the ball held still
(corner, goal kick, free kick, throw-in) or outside the pitch (a throw-in being
fetched and taken). Kick-offs are taken before the radar comes back. So a frame
is dead when:

- the ball is outside the pitch by more than OUT_M;
- the ball stays slower than STILL_MPS for at least STILL_S (until it moves:
  the restart is the first frame faster than that);
- it lies in a gap of up to BRIDGE_S between dead frames (the ball fetched for
  a throw-in, a corner placed);
- it starts a segment whose first dead frame comes within LEAD_S (the set-up
  seen from the radar's return).

On the two full matches recorded so far dead ball is 8-9 % of the radar time,
and every span checked on the video was a corner, goal kick, free kick or
throw-in being set up.

A transition is the first TRANSITION_S seconds after possession changes hands
in open play: for the team that won the ball ("trans_in") and the team that
lost it ("trans_out").

Contract (used by report/events/tactics; do not change the signature):

- `classify(players, ball, poss, fps)` -> DataFrame with one row per frame of
  `ball` (same order):
  - `frame`
  - `dead` (bool)
  - `since_change_s` (float): seconds since the last possession change in open
    play within the same segment; NaN before the first one, in dead ball and
    after it until the next change (a transition does not survive a stoppage).
    A restart after dead ball is not a change.

Inputs are `track.Tracks.players` / `.ball` (radar coordinates, metres) and
the output of `phases.possession` (frame, possession, control).

`in_play_team` is the team in possession per frame in open play, shared with
events.py so that sequences and transitions agree.
"""

from itertools import pairwise

import numpy as np
import pandas as pd

from . import phases
from .radar import PITCH_M, TEAMS

TRANSITION_S = 6.0

# The radar moves the ball marker in steps (~0.3-0.5 m jumps on a ball at rest),
# so its speed is measured over half a second.
SPEED_WINDOW_S = 0.5    # ball speed is measured over this centred window
STILL_MPS = 1.5         # m/s, slower than this the ball is still
STILL_S = 1.0           # s, a ball still this long is a restart being set up
OUT_M = 0.5             # m, ball this far past a line is out of play
BRIDGE_S = 1.5          # s, gaps this short between dead frames are dead too
LEAD_S = 3.0            # s, dead ball this close to a segment start covers the start
TAKER_R = 3.0           # m, the restart taker is the nearest player within this
CHANGE_HOLD_S = phases.HOLD_S   # s the other team must control the ball to win it
# No player runs with the ball this fast: such a ball is a pass or a lofted ball
# going past (the radar has no height), whoever it passes near.
FREE_MPS = 15.0         # m/s
FREE_WINDOW_S = 0.2


def runs(mask: np.ndarray) -> np.ndarray:
    """(k, 2) start/end (exclusive) indices of the True runs of a bool array."""
    return np.flatnonzero(np.diff(np.r_[0, mask.astype(np.int8), 0])).reshape(-1, 2)


def segment_bounds(seg: np.ndarray) -> np.ndarray:
    """(k, 2) start/end (exclusive) indices of each segment run."""
    cut = np.flatnonzero(np.diff(seg)) + 1
    return np.stack([np.r_[0, cut], np.r_[cut, len(seg)]], axis=1)


def ball_speed(ball: pd.DataFrame, fps: float, window_s: float = SPEED_WINDOW_S) -> np.ndarray:
    """m/s per frame over a centred window, NaN across segment edges or ball gaps."""
    x, y, seg = ball["x"].to_numpy(), ball["y"].to_numpy(), ball["segment"].to_numpy()
    h = max(1, round(window_s * fps / 2))
    v = np.full(len(x), np.nan)
    if len(x) > 2 * h:
        a, b = slice(None, -2 * h), slice(2 * h, None)
        same = seg[a] == seg[b]
        v[h:-h] = np.where(same, np.hypot(x[b] - x[a], y[b] - y[a]) * fps / (2 * h), np.nan)
    return v


def dead_ball(ball: pd.DataFrame, fps: float) -> np.ndarray:
    x, y = ball["x"].to_numpy(), ball["y"].to_numpy()
    out = (x < -OUT_M) | (x > PITCH_M[0] + OUT_M) | (y < -OUT_M) | (y > PITCH_M[1] + OUT_M)
    dead = out.copy()
    for a, b in runs(ball_speed(ball, fps) < STILL_MPS):
        if b - a >= STILL_S * fps:
            dead[a:b] = True
    bridge, lead = round(BRIDGE_S * fps), round(LEAD_S * fps)
    for s, e in segment_bounds(ball["segment"].to_numpy()):
        r = runs(dead[s:e]) + s
        for (_, b), (a, _) in pairwise(r):
            if a - b <= bridge:
                dead[b:a] = True
        if len(r) and r[0, 0] - s <= lead:
            dead[s:r[0, 0]] = True
    return dead


def player_grid(players: pd.DataFrame, frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """x, y as (len(frames), 22) arrays: column team_index * 11 + slot, NaN when missing."""
    n = len(frames)
    gx, gy = np.full((n, 22), np.nan), np.full((n, 22), np.nan)
    i = np.searchsorted(frames, players["frame"].to_numpy())
    ok = (i < n) & (frames[np.minimum(i, n - 1)] == players["frame"].to_numpy())
    col = (players["team"].to_numpy() == TEAMS[1]) * 11 + players["slot"].to_numpy()
    gx[i[ok], col[ok]] = players["x"].to_numpy()[ok]
    gy[i[ok], col[ok]] = players["y"].to_numpy()[ok]
    return gx, gy


def nearest(gx: np.ndarray, gy: np.ndarray, bx: np.ndarray, by: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Column of the player nearest the ball per frame (-1 if none) and its distance."""
    d = np.hypot(gx - bx[:, None], gy - by[:, None])
    known = ~np.isnan(d).all(axis=1)
    col = np.full(len(d), -1)
    col[known] = np.nanargmin(d[known], axis=1)
    return col, np.where(known, d[np.arange(len(d)), np.maximum(col, 0)], np.nan)


def control(ball: pd.DataFrame, poss: pd.DataFrame, fps: float) -> np.ndarray:
    """`phases.possession`'s raw control, without frames where the ball is faster than FREE_MPS."""
    ctrl = poss["control"].to_numpy().copy()
    ctrl[ball_speed(ball, fps, FREE_WINDOW_S) > FREE_MPS] = ""
    return ctrl


def in_play_team(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame,
                 dead: np.ndarray, fps: float) -> np.ndarray:
    """Team in possession per frame in open play ("" in dead ball or unknown).

    The hysteresis of `phases.possession` (the other team must control the
    ball for CHANGE_HOLD_S) on `control` (no one controls a ball faster than
    FREE_MPS), with two more differences: a change of hands is dated from when
    the new team started controlling the ball, and every open-play stretch
    after dead ball starts with the restart taker's team (nearest player within
    TAKER_R in the last dead frame), so the team that put the ball out does not
    keep it until the taker's team held it.
    """
    code = {t: k for k, t in enumerate(TEAMS)}
    ctrl = np.array([code.get(c, -1) for c in control(ball, poss, fps)])
    hold = max(1, round(CHANGE_HOLD_S * fps))
    gx, gy = player_grid(players, ball["frame"].to_numpy())
    col, dist = nearest(gx, gy, ball["x"].to_numpy(), ball["y"].to_numpy())
    taker = np.where((col >= 0) & (dist <= TAKER_R), col // 11, -1)
    state = np.full(len(ctrl), -1)
    for s, e in segment_bounds(ball["segment"].to_numpy()):
        for a, b in runs(~dead[s:e]) + s:
            cur = taker[a - 1] if a > s else -1
            run_team, run, run_start = -1, 0, a
            for i in range(a, b):
                r = ctrl[i]
                if r >= 0 and r != cur:
                    if r != run_team:
                        run_team, run, run_start = r, 0, i
                    run += 1
                    if run >= hold:
                        state[run_start:i] = cur = r
                        run_team, run = -1, 0
                elif r == cur:
                    run_team, run = -1, 0
                state[i] = cur
    return np.array(["", *TEAMS], dtype=object)[state + 1]


def classify(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, fps: float) -> pd.DataFrame:
    dead = dead_ball(ball, fps)
    team = in_play_team(players, ball, poss, dead, fps)
    seg = ball["segment"].to_numpy()
    idx = np.arange(len(team))
    prev = np.r_[[""], team[:-1]]
    same_seg = np.r_[False, seg[1:] == seg[:-1]]
    change = same_seg & (team != "") & (prev != "") & (team != prev)
    reset = dead | ~same_seg
    last_change = np.maximum.accumulate(np.where(change, idx, -1))
    last_reset = np.maximum.accumulate(np.where(reset, idx, -1))
    t = ball["frame"].to_numpy() / fps
    since = np.where((last_change >= 0) & (last_change > last_reset) & ~dead,
                     t - t[np.maximum(last_change, 0)], np.nan)
    return pd.DataFrame({"frame": ball["frame"].to_numpy(), "dead": dead, "since_change_s": since})
