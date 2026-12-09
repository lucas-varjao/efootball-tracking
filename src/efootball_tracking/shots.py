"""Shots: the ball released toward the goal mouth from events.SHOT_FROM_X or
closer, with where it ended (goal, saved, off, blocked) and a simple xG.

- A kick is a run of ball speed above KICK_MPS (nobody controls such a ball),
  runs closer than MERGE_S merged. Its kicker is the ball's last owner within
  OWNER_S before the run (released at that owner's last frame), else the
  player nearest the ball as it starts (within states.TAKER_R). Kicks rather
  than events' touches: the carrier before a shot is often not read (dark
  kits, a first-time finish), and the ball reaching the goalkeeper without his
  control (a parry) ends no touch.
- A kick is a shot when the ball reaches SHOT_MPS, it is released from
  x >= events.SHOT_FROM_X, within SHOT_MAX_M of the goal centre and with the
  goal mouth subtending at least SHOT_MIN_ANGLE (from the byline it is a
  cross), and the ball's line (release to the end of the run) crosses the goal
  line within SHOT_MOUTH_M of the centre. A kick the next owner of the
  kicker's team receives is a pass, unless the goalkeeper parried it first.
- The flight ends at the next owner, the next kick, dead ball or the radar
  gap. The goalkeeper is the opponent nearest its own goal line on average in
  the segment. Outcome: `saved` when the goalkeeper owns the ball next, when
  the ball turns by TURN_DEG within KEEPER_R of him before crossing the goal
  line (a parry), or when an outfield opponent gets the ball beyond BLOCK_M
  from the release on a line within POST_M of the centre (the game counts
  those as on target); `blocked` when an outfield opponent gets it within
  BLOCK_M of the release; `off` otherwise (out, over the bar, or a stray
  line). Most shots that go out or are parried out end in a radar gap: the
  game shows a replay.
- Goals come from the HUD (`goals`, at the moment the ball crossed the line):
  the scorer's last shot within GOAL_LOOKBACK_S in the segment becomes `goal`;
  when the scorer owned the ball after it (a rebound) or there is none, a shot
  is added from the scorer's last owned frame there (else from the ball at
  the goal, slot -1), so goals are never missing.
- xG: `xg`, a logistic on distance and angle (constants there).
- On 11 matches (full-time screens, per team) the detected shots are off the
  game's "Chutes" by 1.45 on average (0.55 too few) and "Chutes a gol" by
  1.1 (0.8 too few): finishes the radar shows as a slow ball, or with the
  carrier unread, are missed, and some cut-backs the goalkeeper takes count.

Contract (report.py and match_cli.py call these; do not change the signatures):

- `detect(players, ball, poss, dead, ctx, fps, events, sequences, goals)` ->
  DataFrame with columns SHOT_COLS: frame, t, half, seq (int), team, slot (int,
  the shooter's slot in `players` at that frame; -1 when unknown), x, y,
  end_x, end_y (positions normalized for `team`, attacks toward x = 105; end
  NaN when unknown), outcome (one of OUTCOMES), xg (0-1). Sorted by frame.
  Inputs as events.detect's, plus its output (`events` with frame/slot
  columns, `sequences`) and `goals`: (recording time, radar team) of the HUD's
  goals.
- `check(rec, rep, screens)` -> dict of quality values comparing the detected
  shots with the game's stats screens (empty without them).
"""

from collections.abc import Sequence

import numpy as np
import pandas as pd

from . import events as _ev
from . import gamestats, states
from .radar import PITCH_M, TEAMS

OUTCOMES = ("goal", "saved", "off", "blocked")
SHOT_COLS = ["frame", "t", "half", "seq", "team", "slot", "x", "y", "end_x", "end_y", "outcome", "xg"]

KICK_MPS = states.FREE_MPS  # m/s, a ball this fast is free: nobody controls it
SPEED_WINDOW_S = states.FREE_WINDOW_S
MERGE_S = 0.15          # s, fast runs this close are one kick
OWNER_S = 0.5           # s before a kick in which its last owner is the kicker
# Tuned on 11 matches against the stats screens' "Chutes" / "Chutes a gol"
# (a grid over these; the error barely moves around the chosen values).
SHOT_MPS = 16.0         # m/s, a shot's top speed
SHOT_MOUTH_M = 15.0     # m from the goal centre at which the shot's line crosses the goal line
SHOT_MAX_M = 30.0       # m from the release to the goal centre
SHOT_MIN_ANGLE = 0.2    # rad the goal mouth subtends from the release: tighter is a cross
BLOCK_M = 5.0           # m from the release within which an outfield opponent blocks it
POST_M = 9.0            # m from the goal centre: a line this close was on target
KEEPER_R = 1.5          # m, the ball passing this close to the goalkeeper was his to save
TURN_DEG = 45.0         # degrees the ball turns there for a parry
TURN_S = 0.2            # s before and after that frame over which the turn is measured
TURN_MIN_M = 0.5        # m the ball must move on each side for a turn to count
GOAL_LOOKBACK_S = 15.0  # s, a goal's shot is the scorer's last kick or touch this long before it
GOAL_W = 7.32

CAND_COLS = ["team", "shooter", "r", "a", "b", "e", "how", "to", "rx", "ry", "kx", "ky", "ex", "ey",
             "mouth_y", "speed", "keeper_d", "to_keeper", "cross_y", "turn"]


def _kicks(speed: np.ndarray, seg: np.ndarray, fps: float) -> np.ndarray:
    """(k, 2) start/end (exclusive) rows of the runs faster than KICK_MPS, close ones merged."""
    runs = states.runs(np.nan_to_num(speed) > KICK_MPS)
    if not len(runs):
        return runs
    keep = [list(runs[0])]
    for a, b in runs[1:]:
        if a - keep[-1][1] <= MERGE_S * fps and seg[a] == seg[keep[-1][1] - 1]:
            keep[-1][1] = b
        else:
            keep.append([a, b])
    return np.array(keep)


def _candidates(m: _ev.Match, dd: np.ndarray, speed: np.ndarray) -> pd.DataFrame:
    """Every kick from x >= events.SHOT_FROM_X (for the kicker's team), with
    the features the shot rules look at.

    A kick is a run of ball speed above KICK_MPS. Its kicker is the ball's last
    owner within OWNER_S before it (released at the owner's last frame), else
    the nearest player within states.TAKER_R as it starts. Its flight ends at
    the next owner, the next kick, dead ball or the segment's end ("touch",
    "kick", "dead", "gap"); `kx, ky` is the ball where the run ends (its
    direction), `ex, ey` where the flight ends."""
    bounds = states.segment_bounds(m.seg)
    first = np.repeat(bounds[:, 0], bounds[:, 1] - bounds[:, 0])
    last = np.repeat(bounds[:, 1] - 1, bounds[:, 1] - bounds[:, 0])
    kicks = _kicks(speed, m.seg, m.fps)
    owned, dead_at = np.flatnonzero(m.owner >= 0), np.flatnonzero(dd)
    look, h = round(OWNER_S * m.fps), max(1, round(TURN_S * m.fps))
    keepers: dict[tuple[int, int], int] = {}
    rows = []
    for j, (a, b) in enumerate(kicks):
        if np.nanmax(speed[a:b]) < SHOT_MPS:
            continue
        lo = max(a - look, first[a])
        k = np.searchsorted(owned, a, side="right") - 1
        if k >= 0 and owned[k] >= lo:
            r = int(owned[k])
            shooter = int(m.owner[r])
        else:
            r = max(a - 1, int(first[a]))
            col, dist = states.nearest(m.gx[r:r + 1], m.gy[r:r + 1], m.bx[r:r + 1], m.by[r:r + 1])
            if col[0] < 0 or dist[0] > states.TAKER_R:
                continue
            shooter = int(col[0])
        team = TEAMS[shooter // 11]
        rx, ry = map(float, m.norm(team, r))
        if rx < _ev.SHOT_FROM_X:
            continue
        ends = {"gap": int(last[a])}
        if (k := np.searchsorted(owned, b)) < len(owned):
            ends["touch"] = int(owned[k])
        if (k := np.searchsorted(dead_at, a)) < len(dead_at):
            ends["dead"] = int(dead_at[k])
        if j + 1 < len(kicks):
            ends["kick"] = int(kicks[j + 1][0])
        how, e = min(((name, i) for name, i in ends.items() if i <= last[a]), key=lambda x: x[1])
        to = int(m.owner[e]) if how == "touch" else -1
        kx, ky = map(float, m.norm(team, b - 1))
        ex, ey = map(float, m.norm(team, e))
        mouth = ry + (ky - ry) * (PITCH_M[0] - rx) / (kx - rx) if kx > rx else np.nan
        key = (int(first[a]), 1 - shooter // 11)
        if key not in keepers:
            keepers[key] = _keeper(m, key[0], int(last[a]) + 1, key[1])
        keeper = keepers[key]
        xs, ys = m.norm(team, np.arange(r, e + 1))
        over = np.flatnonzero(xs >= PITCH_M[0])
        cross = float(ys[over[0]]) if len(over) else np.nan
        kd = turn = np.nan
        if keeper >= 0:
            d = np.hypot(m.bx[a:e + 1] - m.gx[a:e + 1, keeper], m.by[a:e + 1] - m.gy[a:e + 1, keeper])
            if np.isfinite(d).any():
                i = a + int(np.nanargmin(d))
                kd, turn = float(d[i - a]), _turn(m, max(i - h, r), i, min(i + h, e))
        rows.append((team, shooter, r, int(a), int(b), e, how, to, rx, ry, kx, ky, ex, ey, float(mouth),
                     float(np.nanmax(speed[a:b])), kd, to >= 0 and to == keeper, cross, turn))
    return pd.DataFrame(rows, columns=CAND_COLS)


def _keeper(m: _ev.Match, s: int, e: int, k: int) -> int:
    """Column of team k's goalkeeper in rows [s, e) (one segment): its player
    nearest its own goal line on average."""
    x = m.gx[s:e, 11 * k:11 * k + 11]
    left = m.a_left[s:e, None] if k == 0 else ~m.a_left[s:e, None]
    depth = np.where(left, x, PITCH_M[0] - x)
    seen = np.isfinite(depth).sum(axis=0)
    if not seen.any():
        return -1
    mean = np.where(seen > 0, np.nansum(depth, axis=0) / np.maximum(seen, 1), np.inf)
    return 11 * k + int(np.argmin(mean))


def _turn(m: _ev.Match, i0: int, i: int, i1: int) -> float:
    """Degrees the ball's direction changes at row i (from i0 -> i to i -> i1); NaN if it barely moves."""
    v1 = np.array([m.bx[i] - m.bx[i0], m.by[i] - m.by[i0]])
    v2 = np.array([m.bx[i1] - m.bx[i], m.by[i1] - m.by[i]])
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    return float(np.degrees(np.arccos(np.clip(v1 @ v2 / n, -1, 1)))) if n > TURN_MIN_M ** 2 else np.nan


def xg(x, y):
    """Chance of a goal from the release point (normalized), a logistic on the
    distance to the goal centre and the angle the goal mouth subtends.

    A rough prior, not fitted on our data: the constants put an open-play shot
    from the centre at ~0.40 from 6 m, ~0.20 from 11 m, ~0.07 from 20 m and
    ~0.02 from 30 m, values in the range public xG models give."""
    dist = np.hypot(PITCH_M[0] - np.asarray(x, float), np.asarray(y, float) - PITCH_M[1] / 2)
    return 1 / (1 + np.exp(-(XG_B[0] + XG_B[1] * _angle(x, y) + XG_B[2] * dist)))


def _angle(x, y):
    """Radians the goal mouth subtends from (x, y), normalized."""
    dx = np.maximum(PITCH_M[0] - np.asarray(x, float), 0)
    dy = np.abs(np.asarray(y, float) - PITCH_M[1] / 2)
    return np.arctan2(GOAL_W * dx, dx ** 2 + dy ** 2 - (GOAL_W / 2) ** 2)


XG_B = (-0.95, 1.05, -0.10)     # intercept, per radian of angle, per metre


def _shots(c: pd.DataFrame) -> pd.DataFrame:
    """The candidates that are shots, with their outcome before the HUD goals."""
    off_centre = (c["mouth_y"] - PITCH_M[1] / 2).abs()
    parry = c["cross_y"].isna() & (c["turn"] >= TURN_DEG) & (c["keeper_d"] <= KEEPER_R)
    mate = (c["how"] == "touch") & (c["to"] // 11 == c["shooter"] // 11)
    ok = ((c["kx"] > c["rx"]) & (off_centre <= SHOT_MOUTH_M)
          & (np.hypot(PITCH_M[0] - c["rx"], c["ry"] - PITCH_M[1] / 2) <= SHOT_MAX_M)
          & (_angle(c["rx"], c["ry"]) >= SHOT_MIN_ANGLE) & (~mate | parry))
    c, parry, off_centre = c[ok], parry[ok], off_centre[ok]
    opp = (c["how"] == "touch") & (c["to"] // 11 != c["shooter"] // 11) & ~c["to_keeper"]
    near = np.hypot(c["ex"] - c["rx"], c["ey"] - c["ry"]) <= BLOCK_M
    saved = c["to_keeper"] | parry | (opp & ~near & (off_centre <= POST_M))
    return c.assign(outcome=np.where(saved, "saved", np.where(opp & near, "blocked", "off")))


def _seq_of(sequences: pd.DataFrame, team: str, frame: int) -> int:
    """The team's sequence at that frame, or the one it starts right after (a set piece's taker)."""
    s = sequences[(sequences["team"] == team) & (sequences["frame_end"] >= frame)]
    s = s[s["frame_start"] <= frame + 1] if len(s) else s
    return int(s["seq"].iloc[0]) if len(s) else -1


def _goal(m: _ev.Match, out: pd.DataFrame, g: int, team: str) -> pd.DataFrame:
    """Marks the shot of a HUD goal at row g: the scorer's last shot within
    GOAL_LOOKBACK_S in the segment, else a new one from its last owner there,
    else from the ball at g."""
    ti = TEAMS.index(team)
    since = m.fr[g] - GOAL_LOOKBACK_S * m.fps
    ex, ey = map(float, m.norm(team, g))
    mine = out[(out["team"] == team) & (out["r"] <= g) & (m.seg[out["r"].to_numpy(int)] == m.seg[g])
               & (m.fr[out["r"].to_numpy(int)] >= since)]
    owned = np.flatnonzero((m.owner[:g + 1] // 11 == ti) & (m.owner[:g + 1] >= 0)
                           & (m.seg[:g + 1] == m.seg[g]) & (m.fr[:g + 1] >= since))
    # Owners flicker inside the kick's run (merged runs dip below KICK_MPS): only a touch after it is a rebound.
    if len(mine) and (not len(owned) or owned[-1] < mine["b"].fillna(mine["r"]).iloc[-1]):
        out.loc[mine.index[-1], ["outcome", "ex", "ey"]] = ["goal", ex, ey]
        return out
    r = int(owned[-1]) if len(owned) else g
    rx, ry = map(float, m.norm(team, r))
    row = {"team": team, "shooter": int(m.owner[r]) if len(owned) else -1, "r": r,
           "rx": rx, "ry": ry, "ex": ex, "ey": ey, "outcome": "goal"}
    return pd.concat([out, pd.DataFrame([row])], ignore_index=True)


def detect(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, dead: pd.DataFrame,
           ctx: pd.DataFrame, fps: float, events: pd.DataFrame, sequences: pd.DataFrame,
           goals: Sequence[tuple[float, str]] = ()) -> pd.DataFrame:
    m = _ev.match(players, ball, poss, dead, ctx, fps)
    dd = dead["dead"].to_numpy().astype(bool)
    out = _shots(_candidates(m, dd, states.ball_speed(ball, fps, SPEED_WINDOW_S)))
    t = ball["t"].to_numpy()
    for gt, team in goals:
        g = int(np.searchsorted(t, gt, side="right")) - 1
        if g >= 0:
            out = _goal(m, out.sort_values("r", kind="stable"), g, team)
    if not len(out):
        return pd.DataFrame(columns=SHOT_COLS)
    r = out["r"].to_numpy(int)
    shooter = out["shooter"].to_numpy(int)
    return pd.DataFrame({
        "frame": m.fr[r].astype(int), "t": m.fr[r] / fps, "half": m.half[r].astype(int),
        "seq": [_seq_of(sequences, tm, int(m.fr[i])) for tm, i in zip(out["team"], r, strict=True)],
        "team": out["team"].to_numpy(),
        "slot": np.where(shooter >= 0, shooter % 11, -1).astype(int),
        "x": out["rx"].to_numpy(float), "y": out["ry"].to_numpy(float),
        "end_x": out["ex"].to_numpy(float), "end_y": out["ey"].to_numpy(float),
        "outcome": out["outcome"].to_numpy(), "xg": xg(out["rx"], out["ry"]),
    }).sort_values("frame", kind="stable").reset_index(drop=True)


SHOTS = ("chutes", "shots")
ON_TARGET = ("chutes a gol", "shots on target")


def check(rec, rep, screens: list[gamestats.Screen]) -> dict[str, float]:
    """Detected minus game shots and shots on target (saved + goal) per radar
    team, in shots: half-time screen vs half 1, full-time vs the match."""
    out = {}
    sh = rep.shots
    for s in screens:
        half = sh["half"] == 1 if s.moment == "half" else np.ones(len(sh), bool)
        for names, outcomes, key in ((SHOTS, OUTCOMES, "shots"), (ON_TARGET, ("saved", "goal"), "shots_on_target")):
            game = s.value(names)
            if game is None:
                continue
            for k, tm in rec.teams.items():
                g = game[0] if tm.side == "home" else game[1]
                n = int((half & (sh["team"] == k) & sh["outcome"].isin(outcomes)).sum())
                out[f"{key}_error_{s.moment}_{k}"] = float(n - g)
    return out
