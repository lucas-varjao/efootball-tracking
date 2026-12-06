"""Tracking: 11 slots per team in every radar frame, gaps filled.

The radar shows each player as a dot, but a dot under a teammate or the ball
disappears for a while and the detector sometimes adds a dot that is not a
player. The tracker keeps 11 slots per team and follows them frame to frame:

- Each frame, the team's dots are matched to the slots by minimum total
  distance (Hungarian). A slot only takes a dot within its gate, which grows
  with the time since the slot was last seen (a hidden player keeps moving).
- A dot that matches no slot becomes a candidate. It turns into a player once
  it was seen in CONFIRM_HITS frames, taking a free slot or one lost for at
  least TAKEOVER_FRAMES (the hidden player came back somewhere else). Short
  lived extra dots (false positives) never get a slot.
- Afterwards, the frames in which a slot was not seen are filled by linear
  interpolation between the observations around them (held at the ends).

Slot numbers mean nothing outside their segment (a run of radar frames with no
gap longer than SEGMENT_GAP_S): tracking restarts after replays and cut-scenes,
when the players are somewhere else. Roles across the match come from
formation.py.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from .radar import TEAMS

PLAYERS = 11
SEGMENT_GAP_S = 0.5      # radar off for longer than this starts a new segment
GATE_BASE = 1.5          # m, a dot this close to a slot seen in the last frame is it
GATE_SPEED = 12.0        # m/s, how far a hidden player may have moved
GATE_MAX = 15.0          # m
CONFIRM_HITS = 5         # frames a new dot must be seen before it becomes a player
CANDIDATE_GATE = 1.5     # m, same as GATE_BASE but for candidates
CANDIDATE_TTL_S = 0.2    # a candidate not seen for this long is dropped
TAKEOVER_S = 0.5         # a slot lost this long may be taken by a new dot
BALL_MAX_GAP_S = 1.0     # ball gaps up to this are interpolated
BIG = 1e6


@dataclass
class _Candidate:
    x: float
    y: float
    last: int                       # frame index (in the segment) last seen
    hist: list[tuple[int, float, float]] = field(default_factory=list)


def _gate(dt: np.ndarray) -> np.ndarray:
    return np.minimum(GATE_BASE + GATE_SPEED * dt, GATE_MAX)


def track_team(t: np.ndarray, dets: list[np.ndarray]) -> tuple[np.ndarray, int]:
    """Track one team through one segment.

    t: time of each frame (s). dets: per frame, an (n, 2) array of positions (m).
    Returns positions (frames, 11, 2) with NaN where a slot was not seen,
    and how many times a lost slot was taken over by a new dot.
    """
    n = len(t)
    out = np.full((n, PLAYERS, 2), np.nan)
    pos = np.full((PLAYERS, 2), np.nan)
    seen = np.full(PLAYERS, -1)               # frame index last seen, -1 = free
    cands: list[_Candidate] = []
    takeovers = 0
    for i in range(n):
        p = dets[i]
        rest = np.arange(len(p))
        active = np.flatnonzero(seen >= 0)
        if len(active) and len(p):
            d = np.hypot(pos[active, None, 0] - p[None, :, 0], pos[active, None, 1] - p[None, :, 1])
            gate = _gate(t[i] - t[seen[active]])[:, None]
            cost = np.where(d <= gate, d, BIG)
            r, c = linear_sum_assignment(cost)
            ok = cost[r, c] < BIG
            slots, cols = active[r[ok]], c[ok]
            pos[slots] = p[cols]
            seen[slots] = i
            out[i, slots] = p[cols]
            rest = np.setdiff1d(rest, cols)
        cands = _update_candidates(cands, p[rest], t, i)
        for cand in sorted(cands, key=lambda c: -len(c.hist)):
            if len(cand.hist) < CONFIRM_HITS:
                break
            slot = _slot_for(cand, pos, seen, t, i)
            if slot is None:
                continue
            takeovers += int(seen[slot] >= 0)
            for j, x, y in cand.hist:
                if j > seen[slot]:          # keep what the slot saw before it was lost
                    out[j, slot] = (x, y)
            pos[slot] = (cand.x, cand.y)
            seen[slot] = i
            cands.remove(cand)
    return out, takeovers


def _update_candidates(cands: list[_Candidate], p: np.ndarray, t: np.ndarray,
                       i: int) -> list[_Candidate]:
    cands = [c for c in cands if t[i] - t[c.last] <= CANDIDATE_TTL_S]
    rest = list(range(len(p)))
    if cands and len(p):
        cp = np.array([(c.x, c.y) for c in cands])
        d = np.hypot(cp[:, None, 0] - p[None, :, 0], cp[:, None, 1] - p[None, :, 1])
        dt = np.array([t[i] - t[c.last] for c in cands])[:, None]
        gate = CANDIDATE_GATE + GATE_SPEED * dt
        cost = np.where(d <= gate, d, BIG)
        r, c = linear_sum_assignment(cost)
        for ci, pi in zip(r, c, strict=True):
            if cost[ci, pi] < BIG:
                cand = cands[ci]
                cand.x, cand.y, cand.last = float(p[pi, 0]), float(p[pi, 1]), i
                cand.hist.append((i, cand.x, cand.y))
                rest.remove(pi)
    for pi in rest:
        x, y = float(p[pi, 0]), float(p[pi, 1])
        cands.append(_Candidate(x, y, i, [(i, x, y)]))
    return cands


def _slot_for(cand: _Candidate, pos: np.ndarray, seen: np.ndarray, t: np.ndarray,
              i: int) -> int | None:
    free = np.flatnonzero(seen < 0)
    if len(free):
        return int(free[0])
    lost = np.flatnonzero(t[i] - t[seen] >= TAKEOVER_S)
    if not len(lost):
        return None
    d = np.hypot(pos[lost, 0] - cand.x, pos[lost, 1] - cand.y)
    return int(lost[np.argmin(d)])


def fill(t: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """Linear interpolation over NaN rows of an (n, 2) track; ends are held."""
    ok = ~np.isnan(xy[:, 0])
    if not ok.any():
        return xy
    return np.stack([np.interp(t, t[ok], xy[ok, k]) for k in range(2)], axis=1)


def segments(frames: np.ndarray, fps: float) -> list[np.ndarray]:
    """Split sorted radar frame numbers into runs without long gaps."""
    cut = np.flatnonzero(np.diff(frames) > SEGMENT_GAP_S * fps) + 1
    return np.split(frames, cut)


@dataclass
class Tracks:
    players: pd.DataFrame   # frame, t, segment, team, slot, x, y, observed
    ball: pd.DataFrame      # frame, t, segment, x, y, observed (NaN when unknown)
    quality: dict[str, float]
    ring: pd.DataFrame | None = None   # frame, x, y of the selection ring (team "a")


def _per_frame(df: pd.DataFrame, frames: np.ndarray) -> list[np.ndarray]:
    idx = np.searchsorted(frames, df["frame"].to_numpy())
    xy = df[["x_m", "y_m"]].to_numpy()
    order = np.argsort(idx, kind="stable")
    bounds = np.searchsorted(idx[order], np.arange(len(frames) + 1))
    return [xy[order[bounds[k]:bounds[k + 1]]] for k in range(len(frames))]


def _ball(df: pd.DataFrame, frames: np.ndarray, t: np.ndarray) -> np.ndarray:
    """One ball position per frame (the highest score), short gaps filled."""
    b = df[df["kind"] == "ball"].sort_values("score").drop_duplicates("frame", keep="last")
    xy = np.full((len(frames), 2), np.nan)
    idx = np.searchsorted(frames, b["frame"].to_numpy())
    xy[idx] = b[["x_m", "y_m"]].to_numpy()
    ok = ~np.isnan(xy[:, 0])
    if ok.sum() < 2:
        return xy
    filled = fill(t, xy)
    known_t = t[ok]
    k = np.clip(np.searchsorted(known_t, t), 1, len(known_t) - 1)
    gap = known_t[k] - known_t[k - 1]
    inside = (t >= known_t[0]) & (t <= known_t[-1])
    filled[~ok & (~inside | (gap > BALL_MAX_GAP_S))] = np.nan
    return filled


def track(positions: pd.DataFrame, fps: float) -> Tracks:
    """Track both teams and the ball over a whole recording (output of efb-radar extract)."""
    all_frames = np.unique(positions["frame"].to_numpy())
    players, balls = [], []
    stats = {"takeovers": 0, "observed": 0, "slots_filled": 0, "full_frames": 0}
    for seg_id, frames in enumerate(segments(all_frames, fps)):
        t = frames / fps
        seg = positions[positions["frame"].between(frames[0], frames[-1])]
        n = len(frames)
        full = np.ones(n, bool)
        for team in TEAMS:
            raw, takeovers = track_team(t, _per_frame(seg[seg["kind"] == team], frames))
            stats["takeovers"] += takeovers
            observed = ~np.isnan(raw[:, :, 0])
            for s in range(PLAYERS):
                raw[:, s] = fill(t, raw[:, s])
            have = ~np.isnan(raw[:, :, 0])
            full &= have.all(axis=1)
            stats["observed"] += int(observed.sum())
            stats["slots_filled"] += int(have.sum())
            players.append(pd.DataFrame({
                "frame": np.repeat(frames, PLAYERS), "t": np.repeat(t, PLAYERS),
                "segment": seg_id, "team": team, "slot": np.tile(np.arange(PLAYERS), n),
                "x": raw[:, :, 0].ravel(), "y": raw[:, :, 1].ravel(),
                "observed": observed.ravel()}))
        stats["full_frames"] += int(full.sum())
        b = _ball(seg, frames, t)
        balls.append(pd.DataFrame({"frame": frames, "t": t, "segment": seg_id, "x": b[:, 0],
                                   "y": b[:, 1], "observed": np.isin(frames, seg.loc[seg["kind"] == "ball", "frame"])}))
    pl = pd.concat(players, ignore_index=True).dropna(subset=["x"])
    ball = pd.concat(balls, ignore_index=True)
    slots_total = len(all_frames) * PLAYERS * len(TEAMS)
    quality = {
        "radar_frames": float(len(all_frames)),
        "segments": float(len(np.unique(pl["segment"]))),
        "full_frames_share": stats["full_frames"] / max(len(all_frames), 1),
        "slots_filled_share": stats["slots_filled"] / max(slots_total, 1),
        "observed_share": stats["observed"] / max(stats["slots_filled"], 1),
        "takeovers": float(stats["takeovers"]),
        "ball_share": float(ball["x"].notna().mean()) if len(ball) else 0.0,
    }
    ring = (positions[positions["kind"] == "selected"].drop_duplicates("frame")
            [["frame", "x_m", "y_m"]].rename(columns={"x_m": "x", "y_m": "y"}))
    return Tracks(pl, ball, quality, ring.reset_index(drop=True))
