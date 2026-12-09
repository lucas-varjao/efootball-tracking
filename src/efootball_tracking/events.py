"""Possession sequences and ball events, from the per-frame control of the ball.

`phases.possession` gives, per frame, the team in control (`control`, raw) and
the team in possession (`possession`, with hysteresis). The tracks give who is
nearest the ball. From them:

- the ball's owner in a frame is the player of the team in control
  (`states.control`: nobody controls a ball faster than states.FREE_MPS) nearest
  to it; a touch is a run of frames with one owner (frames with no owner in
  between do not break it). The restart taker (nearest player within
  states.TAKER_R) owns the ball in the last dead frame before a restart;
- a sequence is one team keeping the ball in open play (`states.in_play_team`);
  it starts with a recovery, a restart after dead ball (a kick-off too: a
  segment that starts with both teams in their own half), or unknown (segment
  start), and ends with a loss, dead ball or a radar gap (segment end);
- a pass: a touch ends and the next touch of the team in possession is a
  teammate's, the ball having moved at least PASS_MIN_M (`pass`, timed at the
  release, ending where it was received); when the ball is next controlled by
  an opponent after moving that far it is a `pass_lost`, which also ends the
  sequence;
- a loss: the ball goes to an opponent having moved less than PASS_MIN_M since
  the carrier's last touch (tackle, duel). Every `pass_lost`/`loss` of one team
  is followed by a `recovery` of the other where it won the ball. A shot the
  goalkeeper holds (released from x >= SHOT_FROM_X toward the goal mouth and
  received by the opponents' deepest player) is neither a pass nor a loss; the
  goalkeeper's recovery is kept;
- `final_third_entry` / `box_entry`: the ball first enters the opponent's
  final third (x >= 70) / penalty area (x >= 88.5, 13.84 <= y <= 54.16) in a
  sequence, crossing into it from outside.

Contract (used by report/store; do not change the signatures):

- `detect(players, ball, poss, dead, ctx, fps)` -> (events, sequences)
  - `players`, `ball`: `track.Tracks` (radar coordinates); `poss`: output of
    `phases.possession`; `dead`: output of `states.classify`; `ctx`: one row per
    frame of `ball` with `frame`, `half` (1/2, 3 = extra time) and `a_left` (bool: team "a"
    defends the left goal).
  - events columns: frame, t, half, seq (int), team, type, slot (int, the
    player's slot in `players` at that frame; -1 when unknown), to_slot (int,
    receiver of a pass, else -1), x, y, end_x, end_y (float, NaN when not
    applicable). Positions normalized for `team` (attacks toward x = 105).
    Sorted by frame. type is one of TYPES.
  - sequences columns: seq, team, half, frame_start, frame_end, t_start,
    t_end, start_how, end_how, start_x, start_y, end_x, end_y, max_x, passes
    (values as in the `sequences` table of schema.sql).
- `team_values(e, opp, s, rec_t)` -> {name in METRICS: value}: one team's
  metrics from its events `e`, the opponent's `opp`, its sequences `s` and the
  times of all its recoveries `rec_t` (gamestate.py reuses it on subsets).
- `team_metrics(events, sequences, ctx)` -> DataFrame with columns team, half
  (0 = match, 1, 2, 3), phase ("all"), metric, value: one row per team, half and
  name in METRICS (NaN when undefined, e.g. accuracy without passes).
"""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import pandas as pd

from . import phases, states, track
from .radar import PITCH_M, TEAMS

TYPES = ("pass", "pass_lost", "loss", "recovery", "final_third_entry", "box_entry")
COUNTERPRESS_S = 5.0

# name -> meaning (units). Labels for people live in the web app.
METRICS = {
    "passes": "passes attempted (pass + pass_lost)",
    "passes_completed": "completed passes",
    "pass_accuracy": "completed / attempted (0-1)",
    "progressive_passes": "completed passes moving the ball >= 10 m toward goal, ending past x = 52.5",
    "recoveries": "recoveries",
    "recovery_x": "mean x of recoveries (m from own goal line)",
    "losses": "pass_lost + loss",
    "counterpress": "share of losses recovered within COUNTERPRESS_S (0-1)",
    "final_third_entries": "final third entries",
    "box_entries": "box entries",
    "sequences": "possession sequences",
    "seq_passes": "mean completed passes per sequence",
    "seq_s": "mean sequence duration (s)",
    "ppda": "opponent passes in their own 60 % (x < 63 for them) per recovery of ours there",
    "fast_breaks": "sequences started by a recovery whose ball enters the opponent's box within FAST_BREAK_S",
}

# Tuned on the two full matches against the game's stats screens: with 4 m,
# short passes between players ~6 m apart were lost (the control radius eats
# 2 m at each end); below 2 m, two slots trading the hidden carrier read as
# passes.
PASS_MIN_M = 2.0        # m the ball must travel between two touches to be a pass
FINAL_THIRD_X = 70.0
BOX = (88.5, 13.84, 54.16)
KICKOFF_SLACK_M = 2.0   # m a player may stand past the halfway line at a kick-off
SHOT_FROM_X = 70.0      # m, a shot is released from here or closer to goal
SHOT_MOUTH_M = 7.0      # m from the goal centre at which a shot's line crosses the goal line
PROGRESSIVE_M = 10.0
OWN_60_X = 63.0
FAST_BREAK_S = 15.0     # s from a recovery to the ball entering the opponent's box

EVENT_COLS = ["frame", "t", "half", "seq", "team", "type", "slot", "to_slot",
              "x", "y", "end_x", "end_y"]
SEQ_COLS = ["seq", "team", "half", "frame_start", "frame_end", "t_start", "t_end", "start_how",
            "end_how", "start_x", "start_y", "end_x", "end_y", "max_x", "passes"]


@dataclass
class Match:
    """Per-frame arrays (index = row of `ball`) shared by the detectors."""
    fps: float
    fr: np.ndarray
    seg: np.ndarray
    half: np.ndarray
    a_left: np.ndarray
    bx: np.ndarray          # ball, gaps filled within the segment
    by: np.ndarray
    gx: np.ndarray          # players (n, 22), states.player_grid
    gy: np.ndarray
    owner: np.ndarray       # column of the ball's owner, -1 for none
    tc: np.ndarray          # touches: column, first and last frame index
    tf: np.ndarray
    tl: np.ndarray

    def norm(self, team: str, i, x=None, y=None):
        right = self.a_left[i] if team == TEAMS[0] else ~self.a_left[i]
        return phases.normalize(self.bx[i] if x is None else x, self.by[i] if y is None else y, right)

    def event(self, i: int, seq: int, team: str, kind: str, slot: int = -1, to_slot: int = -1,
              end: int | None = None) -> tuple:
        x, y = self.norm(team, i)
        ex, ey = self.norm(team, end) if end is not None else (np.nan, np.nan)
        return (int(self.fr[i]), self.fr[i] / self.fps, int(self.half[i]), seq, team, kind,
                slot, to_slot, float(x), float(y), float(ex), float(ey))


def _filled(v: np.ndarray, seg: np.ndarray) -> np.ndarray:
    """Ball coordinate with gaps filled from the nearest known frame of the segment."""
    return pd.Series(v).groupby(seg).transform(lambda g: g.ffill().bfill()).to_numpy()


def _owners(gx: np.ndarray, gy: np.ndarray, ball: pd.DataFrame, poss: pd.DataFrame,
            dead: np.ndarray, fps: float) -> np.ndarray:
    bx, by = ball["x"].to_numpy(), ball["y"].to_numpy()
    d = np.hypot(gx - bx[:, None], gy - by[:, None])
    owner = np.full(len(d), -1)
    ctrl = states.control(ball, poss, fps)
    for k, team in enumerate(TEAMS):
        dk = d[:, 11 * k:11 * k + 11]
        m = (ctrl == team) & ~np.isnan(dk).all(axis=1)
        owner[m] = 11 * k + np.nanargmin(dk[m], axis=1)
    owner[dead] = -1
    col, dist = states.nearest(gx, gy, bx, by)
    taker = dead & ~np.r_[dead[1:], False] & (dist <= states.TAKER_R)
    owner[taker] = col[taker]
    return owner


def _touches(owner: np.ndarray, seg: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Runs of one owner per segment: column, first and last frame index."""
    i = np.flatnonzero(owner >= 0)
    if not len(i):
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0, int)
    c, s = owner[i], seg[i]
    new = np.r_[True, (c[1:] != c[:-1]) | (s[1:] != s[:-1])]
    last = i[np.r_[new[1:], True]]
    return c[new], i[new], last


def _kickoffs(players: pd.DataFrame, fr: np.ndarray, starts: np.ndarray, a_left: np.ndarray) -> set[int]:
    """Segment start indices at which both teams stand in their own half."""
    out = set()
    first = players.groupby("segment")["frame"].min()
    by_frame = players[players["frame"].isin(first.to_numpy())].groupby("frame")
    for s in starts:
        f = fr[s]
        if f not in by_frame.groups:
            continue
        p = by_frame.get_group(f)
        if len(p) < len(TEAMS) * track.PLAYERS:
            continue
        left = np.where(p["team"] == TEAMS[0], a_left[s], not a_left[s])
        mid, x = PITCH_M[0] / 2, p["x"].to_numpy()
        if np.all(np.where(left, x <= mid + KICKOFF_SLACK_M, x >= mid - KICKOFF_SLACK_M)):
            out.add(int(s))
    return out


def _is_shot(m: Match, team: str, r: int, b: int) -> bool:
    """The ball released at r and won by the other team at b was a shot the goalkeeper held."""
    rx, ry = m.norm(team, r)
    ex, ey = m.norm(team, b)
    if rx < SHOT_FROM_X or ex <= rx + 1:
        return False
    at_line = ry + (ey - ry) * (PITCH_M[0] - rx) / (ex - rx)
    if abs(at_line - PITCH_M[1] / 2) > SHOT_MOUTH_M:
        return False
    k = 1 - TEAMS.index(team)
    xs, _ = m.norm(team, b, m.gx[b, 11 * k:11 * k + 11], m.gy[b, 11 * k:11 * k + 11])
    if not np.isfinite(xs).any():
        return False
    return m.owner[b] == 11 * k + int(np.nanargmax(xs))


def _passes(m: Match, seq: int, team: str, lo: int, b: int) -> tuple[list, np.ndarray]:
    """Completed passes of `team` among its touches in frames [lo, b), and those touches."""
    ti = TEAMS.index(team)
    own = np.flatnonzero((m.tf < b) & (m.tl >= lo) & (m.tc // 11 == ti))
    out = []
    for p, q in pairwise(own):
        r, s = m.tl[p], max(m.tf[q], lo)
        if m.tc[p] != m.tc[q] and np.hypot(m.bx[s] - m.bx[r], m.by[s] - m.by[r]) >= PASS_MIN_M:
            out.append(m.event(r, seq, team, "pass", int(m.tc[p] % 11), int(m.tc[q] % 11), end=s))
    return out, own


def _lost(m: Match, seq: int, team: str, own: np.ndarray, b: int) -> list:
    """How `team` lost the ball to the other team at b: pass_lost, loss, or nothing for a held shot."""
    if not len(own):
        return [m.event(b, seq, team, "loss")]
    r, slot = m.tl[own[-1]], int(m.tc[own[-1]] % 11)
    if np.hypot(m.bx[b] - m.bx[r], m.by[b] - m.by[r]) < PASS_MIN_M:
        return [m.event(b, seq, team, "loss", slot)]
    if _is_shot(m, team, r, b):
        return []
    return [m.event(r, seq, team, "pass_lost", slot, end=b)]


def _entries(m: Match, seq: int, team: str, a: int, b: int, own: np.ndarray) -> tuple[list, np.ndarray]:
    xs, ys = m.norm(team, np.arange(a, b))
    out = []
    for kind, inside in (("final_third_entry", xs >= FINAL_THIRD_X),
                         ("box_entry", (xs >= BOX[0]) & (ys >= BOX[1]) & (ys <= BOX[2]))):
        enter = np.flatnonzero(inside[1:] & ~inside[:-1])
        if len(enter):
            i = a + enter[0] + 1
            prior = own[m.tf[own] <= i]
            out.append(m.event(i, seq, team, kind, int(m.tc[prior[-1]] % 11) if len(prior) else -1))
    return out, xs


def match(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, dead: pd.DataFrame,
          ctx: pd.DataFrame, fps: float) -> Match:
    """Per-frame ball, players, owners and touches (detect's inputs; shots.py reuses it)."""
    fr = ball["frame"].to_numpy()
    seg = ball["segment"].to_numpy()
    dd = dead["dead"].to_numpy().astype(bool)
    gx, gy = states.player_grid(players, fr)
    owner = _owners(gx, gy, ball, poss, dd, fps)
    return Match(fps, fr, seg, ctx["half"].to_numpy().astype(int), ctx["a_left"].to_numpy().astype(bool),
                 _filled(ball["x"].to_numpy(), seg), _filled(ball["y"].to_numpy(), seg),
                 gx, gy, owner, *_touches(owner, seg))


def detect(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, dead: pd.DataFrame,
           ctx: pd.DataFrame, fps: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    m = match(players, ball, poss, dead, ctx, fps)
    fr, seg, owner = m.fr, m.seg, m.owner
    dd = dead["dead"].to_numpy().astype(bool)
    team = states.in_play_team(players, ball, poss, dd, fps)
    n = len(fr)
    idx = np.arange(n)
    seg_start = np.r_[True, seg[1:] != seg[:-1]]
    first_of_seg = np.maximum.accumulate(np.where(seg_start, idx, 0))
    stretch = np.maximum.accumulate(np.where(seg_start | (np.r_[False, dd[:-1]] & ~dd), idx, 0))
    kickoffs = _kickoffs(players, fr, idx[seg_start], m.a_left)

    change = np.r_[True, (team[1:] != team[:-1]) | ~(seg[1:] == seg[:-1])]
    starts = idx[change & (team != "")]
    ends = np.r_[idx[change][1:], n]
    ends = ends[np.searchsorted(idx[change], starts)]
    events, seqs = [], []
    for k, (a, b) in enumerate(zip(starts, ends, strict=True)):
        t = team[a]
        same_before, same_after = a > 0 and seg[a - 1] == seg[a], b < n and seg[b] == seg[a]
        if same_before and team[a - 1] not in ("", t):
            start_how = "recovery"
        elif stretch[a] > first_of_seg[a] or stretch[a] in kickoffs:
            start_how = "restart"
        else:
            start_how = "unknown"
        end_how = ("loss" if same_after and team[b] not in ("", t)
                   else "dead_ball" if same_after and dd[b] else "radar_gap")
        if start_how == "recovery":
            u = owner[a]
            events.append(m.event(a, k, t, "recovery", int(u % 11) if u // 11 == TEAMS.index(t) else -1))
        lo = a - 1 if a > 0 and dd[a - 1] and same_before else a
        passes, own = _passes(m, k, t, lo, b)
        events += passes
        if end_how == "loss":
            events += _lost(m, k, t, own, b)
        entries, xs = _entries(m, k, t, a, b, own)
        events += entries
        sx, sy = m.norm(t, a)
        ex, ey = m.norm(t, b - 1)
        seqs.append((k, t, int(m.half[a]), int(fr[a]), int(fr[b - 1]), fr[a] / fps, fr[b - 1] / fps,
                     start_how, end_how, float(sx), float(sy), float(ex), float(ey),
                     float(np.max(xs)), len(passes)))
    ev = pd.DataFrame(events, columns=EVENT_COLS)
    rank = ev["type"].map({"recovery": 1}).fillna(0)
    ev = ev.assign(_r=rank).sort_values(["frame", "_r"], kind="stable").drop(columns="_r")
    return ev.reset_index(drop=True), pd.DataFrame(seqs, columns=SEQ_COLS)


def team_values(e: pd.DataFrame, opp: pd.DataFrame, s: pd.DataFrame, rec_t: np.ndarray) -> dict:
    kind = e["type"]
    passes = int(kind.isin(["pass", "pass_lost"]).sum())
    done = e[kind == "pass"]
    rec = e[kind == "recovery"]
    lost = e[kind.isin(["pass_lost", "loss"])]
    won_back = [bool(((rec_t > t) & (rec_t <= t + COUNTERPRESS_S)).any()) for t in lost["t"]]
    opp_build = int((opp["type"].isin(["pass", "pass_lost"]) & (opp["x"] < OWN_60_X)).sum())
    high_rec = int((rec["x"] >= PITCH_M[0] - OWN_60_X).sum())
    entered = e[kind == "box_entry"].groupby("seq")["t"].min()
    after_rec = s[s["start_how"] == "recovery"].set_index("seq")["t_start"]
    fast = int(((entered.reindex(after_rec.index) - after_rec) <= FAST_BREAK_S).sum())

    def mean(v) -> float:
        return float(np.mean(v)) if len(v) else np.nan

    return {
        "passes": passes,
        "passes_completed": len(done),
        "pass_accuracy": len(done) / passes if passes else np.nan,
        "progressive_passes": int(((done["end_x"] - done["x"] >= PROGRESSIVE_M)
                                   & (done["end_x"] > PITCH_M[0] / 2)).sum()),
        "recoveries": len(rec),
        "recovery_x": mean(rec["x"]),
        "losses": len(lost),
        "counterpress": mean(won_back),
        "final_third_entries": int((kind == "final_third_entry").sum()),
        "box_entries": int((kind == "box_entry").sum()),
        "sequences": len(s),
        "seq_passes": mean(s["passes"]),
        "seq_s": mean(s["t_end"] - s["t_start"]),
        "ppda": opp_build / high_rec if high_rec else np.nan,
        "fast_breaks": fast,
    }


def team_metrics(events: pd.DataFrame, sequences: pd.DataFrame, ctx: pd.DataFrame) -> pd.DataFrame:
    halves = [0, *sorted(int(h) for h in pd.unique(ctx["half"]))]
    rows = []
    for team in TEAMS:
        rec_t = events.loc[(events["team"] == team) & (events["type"] == "recovery"), "t"].to_numpy()
        for h in halves:
            e = events[events["half"] == h] if h else events
            s = sequences[sequences["half"] == h] if h else sequences
            vals = team_values(e[e["team"] == team], e[e["team"] != team], s[s["team"] == team], rec_t)
            rows += [{"team": team, "half": h, "phase": "all", "metric": k, "value": float(v)}
                     for k, v in vals.items()]
    return pd.DataFrame(rows, columns=["team", "half", "phase", "metric", "value"])
