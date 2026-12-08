"""Match phases from the tracks: which goal each team defends, halves, possession.

Coordinates in the tracks are as the radar shows them: x 0-105 left to right,
y 0-68 top to bottom. Teams switch sides at half-time, so the analysis works
in normalized coordinates where the team always attacks toward x = 105
(the radar rotated by 180 degrees when it attacks to the left).
"""

import numpy as np
import pandas as pd

from .radar import PITCH_M, TEAMS

CONTROL_R = 2.0     # m, a player this close to the ball may have it
RING_CONTROL_R = 1.5  # m, the ball this close to the selection ring belongs to team "a"
HOLD_S = 0.25       # s, possession changes after the other team controlled it this long


def normalize(x: np.ndarray, y: np.ndarray, attacks_right: np.ndarray | bool):
    """Coordinates for a team that attacks toward x = 105."""
    ar = np.asarray(attacks_right)
    return np.where(ar, x, PITCH_M[0] - x), np.where(ar, y, PITCH_M[1] - y)


def side_scores(players: pd.DataFrame) -> pd.DataFrame:
    """Per segment: how strongly team "a" looks to defend the left goal.

    Each team's player nearest each goal line is measured in every frame; the
    goalkeeper keeps one of them small all the time, while attackers only
    reach the other goal line now and then. Positive score: "a" defends left.
    """
    g = players.groupby(["segment", "frame", "team"])["x"].agg(["min", "max"]).reset_index()
    g["left"], g["right"] = g["min"], PITCH_M[0] - g["max"]
    med = g.groupby(["segment", "team"])[["left", "right"]].median().unstack("team")
    a, b = TEAMS
    score = (med[("right", a)] - med[("left", a)]) - (med[("right", b)] - med[("left", b)])
    size = players.groupby("segment")["frame"].agg(["nunique", "min", "max"])
    return pd.DataFrame({"score": score, "frames": size["nunique"],
                         "first": size["min"], "last": size["max"]}).sort_index()


def _switch(scores: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(after the side switch, team "a" defends left) per segment. The split is
    the point that best agrees with the per-segment side scores, weighted by
    segment length; with no switch, nothing is after it."""
    s = np.sign(scores["score"].to_numpy()) * scores["frames"].to_numpy()
    total = s.sum()
    before = np.concatenate([[0.0], np.cumsum(s)])       # sum of s before each split
    agree = np.abs(before - (total - before))             # first part one side, rest the other
    k = int(np.argmax(agree))
    if agree[k] <= abs(total):
        k = len(s)
    first_left = before[k] >= 0
    after = np.arange(len(s)) >= k
    return after, np.where(after, not first_left, first_left)


def halves(scores: pd.DataFrame, extra_from: float | None = None) -> pd.DataFrame:
    """Split the segments into halves at the side switch.

    Adds `half` (1, 2, or 3 for extra time) and `a_left` (team "a" defends the
    left goal). Teams switch sides at half-time and again at each of extra
    time's halves, so segments starting at frame `extra_from` or later (extra
    time) are split on their own: one more switch, at extra time's interval.
    """
    out = scores.copy()
    extra = (out["first"] >= extra_from).to_numpy() if extra_from is not None else np.zeros(len(out), bool)
    half = np.full(len(out), 3)
    a_left = np.zeros(len(out), bool)
    if (~extra).any():
        after, a_left[~extra] = _switch(out[~extra])
        half[~extra] = np.where(after, 2, 1)
    if extra.any():
        a_left[extra] = _switch(out[extra])[1]
    out["half"], out["a_left"] = half, a_left
    return out


def possession(players: pd.DataFrame, ball: pd.DataFrame, fps: float,
               ring: pd.DataFrame | None = None) -> pd.DataFrame:
    """Team in possession per frame ("a", "b" or "" when unknown).

    Raw control: team "a" when the ball is within RING_CONTROL_R of the
    selection ring (the game moves the ring to whoever carries the ball for
    the ring's team); otherwise the team of the player nearest the ball, if
    within CONTROL_R. Possession keeps the last team in control and only
    changes when the other team controlled the ball for HOLD_S; it restarts
    unknown at each segment.

    Checked against the game's own stats screens (see data/explore/possvariants.py):
    within ~5 points on the two full matches recorded so far.
    """
    p = players.merge(ball[["frame", "x", "y"]].rename(columns={"x": "bx", "y": "by"}), on="frame")
    p["d"] = np.hypot(p["x"] - p["bx"], p["y"] - p["by"])
    near = p.groupby(["frame", "team"])["d"].min().unstack("team").reindex(columns=list(TEAMS))
    near = near.reindex(ball["frame"].to_numpy())
    da, db = (near[t].to_numpy() for t in TEAMS)
    raw = np.where((da <= CONTROL_R) & ~(db < da), 0, np.where(db <= CONTROL_R, 1, -1))
    raw[np.isnan(da) & np.isnan(db)] = -1
    if ring is not None and len(ring):
        r = ring.set_index("frame")[["x", "y"]].reindex(ball["frame"].to_numpy())
        on_ring = np.hypot(ball["x"].to_numpy() - r["x"].to_numpy(),
                           ball["y"].to_numpy() - r["y"].to_numpy()) < RING_CONTROL_R
        raw[on_ring] = 0
    hold = max(1, round(HOLD_S * fps))
    seg = ball["segment"].to_numpy()
    state = np.full(len(raw), -1)
    cur, run_team, run = -1, -1, 0
    for i in range(len(raw)):
        if i and seg[i] != seg[i - 1]:
            cur, run_team, run = -1, -1, 0
        r = raw[i]
        if r >= 0 and r != cur:
            run = run + 1 if r == run_team else 1
            run_team = r
            if run >= hold:
                cur = r
        elif r == cur:
            run_team, run = -1, 0
        state[i] = cur
    team = np.array(["", *TEAMS])[state + 1]
    return pd.DataFrame({"frame": ball["frame"].to_numpy(), "possession": team,
                         "control": np.array(["", *TEAMS])[raw + 1]})
