"""Made-up version 8 data for devdb: shots and team metrics by score state.

Both come from the story devdb_tactics already told: every goal event has its
shot (the sequence that scores), a few more shots end real sequences of the
shooting team, and the state metrics bend each team's whole-match metrics for
the score states that actually occurred (from the goal events), with the
open-play seconds of each state adding up to the match's open-play time.
"""

import math
import random
import sqlite3
from collections.abc import Sequence
from itertools import pairwise

import numpy as np

from . import gamestate
from .shots import OUTCOMES

OPEN_PLAY_SHARE = 0.92          # of the radar time (dead ball is 8-9 % of it)
EXTRA_SHOTS = (2, 6)            # shots per team besides the goals
NO_SEQ_SHARE = 0.1              # shots not tied to a sequence
OUTCOME_WEIGHTS = {"saved": 0.4, "off": 0.4, "blocked": 0.2}   # of the shots that are not goals
COUNTS = {"passes", "passes_completed", "progressive_passes", "recoveries", "losses", "final_third_entries",
          "box_entries", "sequences", "fast_breaks"}              # scale with the time spent in the state
RATIOS = {"pass_accuracy", "counterpress"}                        # stay within 0-1
CAPS = {"behind_ball": 10.0, "space_share": 1.0, "space_final_third": 1.0, "field_tilt": 1.0}
# How a team that is ahead plays, relative to level; behind is the inverse.
AHEAD = {"behind_ball": 1.12, "press_dist": 1.15, "press_count": 0.85, "space_share": 0.93,
         "field_tilt": 0.85, "gap_def_mid": 0.95, "line_height": 0.92, "centroid_x": 0.94, "length": 0.95,
         "area": 0.93}
BLOCK_WEIGHT = {"block_high": 0.6, "block_mid": 1.0, "block_low": 1.6}   # ahead; behind uses the inverse
SHARE_GROUPS = (("block_high", "block_mid", "block_low"),
                ("lane_left", "lane_half_left", "lane_centre", "lane_half_right", "lane_right"))
PHASE_SHIFT = {"all": 0.0, "in": 8.0, "out": -8.0}


def _xg(rnd: random.Random, x: float, y: float) -> float:
    dist = math.hypot(105 - x, y - 34)
    return round(min(0.6, max(0.02, 0.9 * math.exp(-dist / 9) * rnd.uniform(0.7, 1.3))), 3)


def _end(rnd: random.Random, outcome: str, x: float, y: float) -> tuple[float, float]:
    if outcome == "goal":
        return 105.0, round(34 + rnd.uniform(-3.5, 3.5), 1)
    if outcome == "saved":
        return round(rnd.uniform(103, 105), 1), round(34 + rnd.uniform(-3.5, 3.5), 1)
    if outcome == "off":
        return 105.0, round(34 + rnd.choice([-1, 1]) * rnd.uniform(4.5, 9), 1)
    return round(min(104.0, x + rnd.uniform(1, 4)), 1), round(min(66.0, max(2.0, y + rnd.gauss(0, 2))), 1)


def _shots(rnd: random.Random, mid: str, half2: float, duration: float, seqs: Sequence,
           events: Sequence) -> list[tuple]:
    """Shot rows without idx. Every goal event is a shot; extra shots end real sequences of the team."""
    shots, used = [], set()
    for e in events:
        if e.type == "goal":
            used.add(e.seq)
            shots.append((max(seqs[e.seq].t_start, e.t - rnd.uniform(0.3, 0.8)), e.half, e.seq, e.team, "goal"))
    for team in "ab":
        cand = [i for i, s in enumerate(seqs) if s.team == team and s.max_x >= 75 and i not in used]
        for i in rnd.sample(cand, min(len(cand), rnd.randint(*EXTRA_SHOTS))):
            s = seqs[i]
            outcome = rnd.choices(list(OUTCOME_WEIGHTS), list(OUTCOME_WEIGHTS.values()))[0]
            shots.append((max(s.t_start, s.t_end - rnd.uniform(0.2, 1.0)), s.half, i, team, outcome))
        if rnd.random() < 0.5:           # one the sequences do not explain (a rebound, say)
            t = round(rnd.uniform(5, duration - 5), 1)
            shots.append((t, 1 if t < half2 else 2, None, team, rnd.choice(OUTCOMES[1:])))
    rows = []
    for t, half, seq, team, outcome in sorted(shots, key=lambda s: s[0]):
        x, y = round(rnd.uniform(78, 100), 1), round(rnd.uniform(16, 52), 1)
        if outcome == "goal":
            x = round(rnd.uniform(88, 100), 1)
        if seq is not None and rnd.random() < NO_SEQ_SHARE and outcome != "goal":
            seq = None
        rows.append((mid, round(t, 2), half, seq, team, rnd.randint(2, 11), x, y, *_end(rnd, outcome, x, y),
                     outcome, _xg(rnd, x, y)))
    return rows


def _state_seconds(duration: float, gaps: Sequence[tuple[float, float]], goals: list[tuple[float, str]],
                   team: str) -> dict[str, float]:
    """Open-play seconds of each score state of the team that occurs."""
    edges = [0.0, *sorted(min(duration, t) for t, _ in goals), duration]
    secs: dict[str, float] = {}
    for lo, hi in pairwise(edges):
        length = hi - lo - sum(max(0.0, min(hi, b) - max(lo, a)) for a, b in gaps)
        if length > 0:
            state = gamestate.state_of((lo + hi) / 2, goals, team)
            secs[state] = secs.get(state, 0.0) + length * OPEN_PLAY_SHARE
    return secs


def _block_base(spots: np.ndarray, phase: str, back_line: int = 4) -> dict[str, float]:
    xs, ys = np.sort(spots[1:, 0]) + PHASE_SHIFT[phase], spots[1:, 1]
    length, width = float(xs[-1] - xs[0]), float(ys.max() - ys.min())
    return {"line_height": float(xs[:back_line].mean()), "length": length, "width": width,
            "area": length * width * 0.7, "centroid_x": float(xs.mean())}


def _bend(rnd: random.Random, name: str, state: str, v: float) -> float:
    if state != "level" and name in AHEAD:
        v *= AHEAD[name] if state == "ahead" else 1 / AHEAD[name]
    v *= rnd.gauss(1, 0.03)
    return min(v, CAPS.get(name, 1e9))


def _team_rows(rnd: random.Random, mid: str, team: str, spots: np.ndarray, secs: dict[str, float],
               base: dict[tuple[str, str], float]) -> list[tuple]:
    """Rows of one team: `base` is its whole-match (phase, metric) -> value from team_metrics."""
    total = sum(secs.values())
    rows = []
    for state, s in secs.items():
        values: dict[tuple[str, str], float] = {}
        for (phase, name), v in base.items():
            if name in COUNTS:
                v *= s / total
            elif name in RATIOS:
                v = min(1.0, _bend(rnd, name, state, v))
            else:
                v = _bend(rnd, name, state, v)
            values[phase, name] = v
        for phase in PHASE_SHIFT:
            for name, v in _block_base(spots, phase).items():
                values[phase, name] = _bend(rnd, name, state, v)
        for group in SHARE_GROUPS:        # shares of the same pie keep adding up to 1
            for phase in {p for (p, n) in values if n in group}:
                w = {n: values[phase, n] * (BLOCK_WEIGHT.get(n, 1.0) if state == "ahead" else
                                            1 / BLOCK_WEIGHT.get(n, 1.0) if state == "behind" else 1.0)
                     for n in group}
                for n in group:
                    values[phase, n] = w[n] / sum(w.values())
        values["all", gamestate.OPEN_PLAY_S] = s
        rows += [(mid, team, state, phase, name, round(v, 3)) for (phase, name), v in values.items()]
    return rows


def fill(con: sqlite3.Connection, mid: str, duration: float, half2: float, roles: dict[str, np.ndarray],
         seqs: Sequence, events: Sequence, gaps: Sequence[tuple[float, float]], metrics: Sequence[tuple]) -> None:
    """Writes the shots and state_metrics rows of one match. seqs / events: devdb_tactics' Seq and Ev
    lists; metrics: its team_metrics rows (match_id, team, half, phase, metric, value)."""
    rnd = random.Random(f"{mid}-v8")      # its own draws: the rest of the data stays as before
    con.executemany("INSERT INTO shots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [(m, i, *rest) for i, (m, *rest) in enumerate(_shots(rnd, mid, half2, duration, seqs, events))])
    goals = [(e.t, e.team) for e in events if e.type == "goal"]
    for team in "ab":
        base = {(p, n): v for _, t, h, p, n, v in metrics if t == team and h == 0}
        con.executemany("INSERT INTO state_metrics VALUES (?, ?, ?, ?, ?, ?)",
                        _team_rows(rnd, mid, team, roles[team], _state_seconds(duration, gaps, goals, team), base))
