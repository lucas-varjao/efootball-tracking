"""Made-up version 4 data for devdb: clock, sequences, events, team metrics and 10 Hz tracks.

One story per match drives every table, so they agree with each other: possession
sequences are built pass by pass (positions normalized for the team in possession,
roles from its formation), the events are those passes, the event metrics are
counted from them, the clock steps up at the goals, and the tracks follow the
ball along the same passes.
"""

import bisect
import math
import random
import sqlite3
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np

from . import devdb_screens, devdb_v8
from .events import COUNTERPRESS_S, FAST_BREAK_S
from .events import METRICS as EVENT_METRICS
from .tactics import METRICS as TACTIC_METRICS

PITCH = np.array([105.0, 68.0])
CENTRE = (52.5, 34.0)
HZ = 10
SHIFT_X, SHIFT_Y = 0.45, 0.25   # how far a formation spot follows the ball
MAX_STEP_M = 0.85               # per frame: 8.5 m/s
IN_POSSESSION_X = 5.0          # and how much higher the block sits with the ball
REPLAY_S = (20.0, 35.0)         # radar and HUD off after a goal (some past clock.ts's 30 s)
STOPPAGE_S = (60.0, 300.0)      # game seconds the clock runs past 45:00 / 90:00


class Ev(NamedTuple):
    """An events row without the match id."""
    idx: int
    t: float
    half: int
    seq: int
    team: str
    type: str
    role: int | None
    to_role: int | None
    x: float | None
    y: float | None
    end_x: float | None
    end_y: float | None


@dataclass
class Seq:
    team: str
    half: int
    t_start: float
    how: str
    start: tuple[float, float]
    t_end: float = 0.0
    end_how: str = ""
    end: tuple[float, float] = (0.0, 0.0)
    passes: int = 0
    events: list = field(default_factory=list)   # (t, type, role, to_role, x, y, end_x, end_y)
    path: list = field(default_factory=list)     # ball (t, x, y), normalized for team
    holds: list = field(default_factory=list)    # (t0, t1, role) with the ball

    @property
    def max_x(self) -> float:
        return max(p[1] for p in self.path)


def _other(team: str) -> str:
    return "b" if team == "a" else "a"


def _in_box(x: float, y: float) -> bool:
    return x >= 88.5 and 13.84 <= y <= 54.16


def _near(rnd: random.Random, roles: list, x: float, y: float, skip: int = 0) -> int:
    """The role whose spot is nearest (x, y), with some luck. Spots are the formation's,
    shifted with the ball and the team having it as _frames does."""
    dx, dy = SHIFT_X * (x - 52.5) + IN_POSSESSION_X, SHIFT_Y * (y - 34)
    return min((r for r in range(1, 12) if r != skip),
               key=lambda r: math.hypot(roles[r - 1][0] + dx - x, roles[r - 1][1] + dy - y) + rnd.uniform(0, 4))


def _receiver(rnd: random.Random, roles: list, x: float, y: float, skip: int) -> tuple[int, float, float]:
    """Who the ball goes to from (x, y) and where he stands: teammates near and ahead are likelier."""
    dx, dy = SHIFT_X * (x - 52.5) + IN_POSSESSION_X, SHIFT_Y * (y - 34)
    spots = [(r, roles[r - 1][0] + dx, roles[r - 1][1] + dy) for r in range(1, 12) if r != skip]
    weights = [math.exp(-math.hypot(sx - x, sy - y) / 14) * (1.4 if sx > x else 1.0)
               * (0.1 if math.hypot(sx - x, sy - y) < 4 else 1.0) for _, sx, sy in spots]
    return rnd.choices(spots, weights)[0]


def _close(seq: Seq, t_end: float, how: str) -> Seq:
    seq.t_end, seq.end_how, seq.end = t_end, how, seq.path[-1][1:]
    return seq


def _sequence(rnd: random.Random, team: str, roles: list, half: int, t0: float, how: str,
              start: tuple[float, float], k: float, cap: float, goal_passes: int) -> Seq:
    """One possession, pass by pass. k scales the odds of ending it (higher for the team
    with less ball); goal_passes > 0 builds a sequence that ends in a goal."""
    x, y = start
    seq = Seq(team, half, t0, how, start)
    seq.path.append((t0, x, y))
    t = hold_from = t0
    role = _near(rnd, roles, x, y)
    if how == "recovery":
        seq.events.append((t, "recovery", role, None, x, y, None, None))
    third, box = x >= 70, _in_box(x, y)
    goal_at = (round(rnd.uniform(91, 100), 1), round(rnd.uniform(22, 46), 1))
    while True:
        if goal_passes and seq.passes == goal_passes:
            tg, gy = t + rnd.uniform(0.3, 0.9), round(34 + rnd.uniform(-3.5, 3.5), 1)
            seq.holds.append((hold_from, t, role))
            seq.path.append((tg, 105.0, gy))
            seq.events.append((tg, "goal", None, None, None, None, None, None))
            return _close(seq, tg, "dead_ball")
        if goal_passes:
            f = (seq.passes + 1) / goal_passes
            tx = goal_at[0] if f == 1 else start[0] + f * (goal_at[0] - start[0]) + rnd.gauss(0, 3)
            ty = goal_at[1] if f == 1 else start[1] + f * (goal_at[1] - start[1]) + rnd.gauss(0, 4)
            to = _near(rnd, roles, tx, ty, skip=role)
        else:
            to, tx, ty = _receiver(rnd, roles, x, y, role)
            tx, ty = tx + rnd.gauss(0, 1.5), ty + rnd.gauss(0, 1.5)
        tx, ty = round(min(103.0, max(2.0, tx)), 1), round(min(66.0, max(2.0, ty)), 1)
        travel = max(0.5, math.hypot(tx - x, ty - y) / rnd.uniform(11, 18))
        if not goal_passes and t + travel > cap - 4:
            seq.holds.append((hold_from, t, role))
            return _close(seq, t, "dead_ball")
        if not goal_passes and rnd.random() < 0.13 * k:
            f = rnd.uniform(0.4, 0.9)
            ix, iy, ti = round(x + f * (tx - x), 1), round(y + f * (ty - y), 1), t + travel * f
            seq.events.append((ti, "pass_lost", role, None, x, y, ix, iy))
            seq.holds.append((hold_from, t, role))
            seq.path.append((ti, ix, iy))
            return _close(seq, ti, "loss")
        ta = t + travel
        seq.events.append((t, "pass", role, to, x, y, tx, ty))
        seq.holds.append((hold_from, t, role))
        seq.path.append((ta, tx, ty))
        seq.passes += 1
        if not third and tx >= 70:
            third = True
            seq.events.append((ta, "final_third_entry", to, None, tx, ty, None, None))
        if not box and _in_box(tx, ty):
            box = True
            seq.events.append((ta, "box_entry", to, None, tx, ty, None, None))
        x, y, role, hold_from = tx, ty, to, ta
        t = ta + rnd.uniform(0.8, 3.0)
        seq.path.append((t, x, y))
        if not goal_passes and t < cap - 4:
            r = rnd.random()
            if r < 0.05 * k:
                seq.events.append((t, "loss", role, None, x, y, None, None))
                seq.holds.append((hold_from, t, role))
                return _close(seq, t, "loss")
            if r < 0.09 * k:
                seq.holds.append((hold_from, t, role))
                return _close(seq, t, "dead_ball")
            if r < 0.10 * k:
                seq.holds.append((hold_from, t, role))
                return _close(seq, t, "radar_gap")


def _restart_point(rnd: random.Random) -> tuple[float, float]:
    r = rnd.random()
    if r < 0.7:    # throw-in
        return round(rnd.uniform(15, 90), 1), rnd.choice([0.5, 67.5])
    if r < 0.85:   # goal kick
        return 5.5, round(34 + rnd.uniform(-10, 10), 1)
    return round(rnd.uniform(25, 80), 1), round(rnd.uniform(10, 58), 1)


def _plan_goals(rnd: random.Random, goals: list[tuple[int, str]], half: int, t0: float,
                span: float) -> list[tuple[float, str]]:
    """(planned time, scoring team) of the goals of one half, one slot each, early enough
    for the sequence that scores to finish well before the half ends."""
    teams = [team for h, team in goals if h == half]
    rnd.shuffle(teams)
    slot = 0.75 * span / max(1, len(teams))
    return [(t0 + 20 + (j + rnd.uniform(0.1, 0.9)) * slot, team) for j, team in enumerate(teams)]


def _story(rnd: random.Random, duration: float, half2: float, roles: dict, share: float,
           goals: list[tuple[int, str]]) -> tuple[list[Seq], list[tuple[float, float]]]:
    """Possession sequences in time order and the radar gaps (no tracks) between some."""
    seqs: list[Seq] = []
    gaps: list[tuple[float, float]] = []
    for half, t0, cap in ((1, 3.0, half2 - 4), (2, half2, duration - 1)):
        pending = _plan_goals(rnd, goals, half, t0, cap - t0)
        t, team, how, start = t0, rnd.choice("ab"), "restart", CENTRE
        while t < cap - 10 or how == "recovery":
            due = bool(pending) and t >= pending[0][0] - 8
            goal = due and pending[0][1] == team
            n_goal = 0
            if goal:
                n_goal = rnd.randint(2, 5) if len(pending) <= 2 else 1
                pending.pop(0)
            own = share if team == "a" else 1 - share
            k = (0.5 / own) ** 0.7 * (3 if due and not goal else 1)
            seq = _sequence(rnd, team, roles[team], half, t, how, start, k, cap, n_goal)
            seqs.append(seq)
            t = seq.t_end
            if seq.end_how == "loss":
                team, how = _other(team), "recovery"
                start = (round(105 - seq.end[0], 1), round(68 - seq.end[1], 1))
            elif goal:
                # The game cuts the radar and the HUD at the goal for the replay, as on the recordings.
                replay = rnd.uniform(*REPLAY_S)
                gaps.append((t, min(t + replay, cap)))
                team, how, start, t = _other(team), "restart", CENTRE, t + replay + rnd.uniform(3, 6)
            elif seq.end_how == "radar_gap":
                gap = rnd.uniform(2, 5)
                gaps.append((t, t + gap))
                team, how, start = rnd.choice("ab"), "unknown", (rnd.uniform(20, 85), rnd.uniform(10, 58))
                t += gap
            else:
                t += rnd.uniform(3, 6)
                due = bool(pending) and t >= pending[0][0] - 8
                team = pending[0][1] if due else (_other(team) if rnd.random() < 0.65 else team)
                how, start = "restart", _restart_point(rnd)
        assert not pending, "goals left over: the half is too short for the score"
    return seqs, gaps


def _events(seqs: list[Seq]) -> list[Ev]:
    out: list[Ev] = []
    for i, s in enumerate(seqs):
        for t, type_, role, to, x, y, ex, ey in sorted(s.events, key=lambda e: e[0]):
            out.append(Ev(len(out), round(t, 2), s.half, i, s.team, type_, role, to, x, y, ex, ey))
    return out


def _won_back(recoveries: list[float], t: float) -> bool:
    """The team recovers the ball within COUNTERPRESS_S after t."""
    i = bisect.bisect_right(recoveries, t)
    return i < len(recoveries) and recoveries[i] - t <= COUNTERPRESS_S


def _event_metrics(events: list[Ev], seqs: list[Seq]) -> list[tuple[str, int, str, float]]:
    """(team, half, name, value) from the events, as events.team_metrics defines them."""
    rows = []
    for team in "ab":
        for half in (0, 1, 2):
            mine = [e for e in events if e.team == team and half in (0, e.half)]
            theirs = [e for e in events if e.team != team and half in (0, e.half)]
            att = [e for e in mine if e.type in ("pass", "pass_lost")]
            done = [e for e in mine if e.type == "pass"]
            rec = [e for e in mine if e.type == "recovery"]
            lost = [e for e in mine if e.type in ("pass_lost", "loss")]
            rec_t = sorted(e.t for e in events if e.team == team and e.type == "recovery")

            opp_passes = sum(1 for e in theirs if e.type in ("pass", "pass_lost") and e.x < 63)
            high_rec = sum(1 for e in rec if e.x >= 42)
            mine_seq = [s for s in seqs if s.team == team and half in (0, s.half)]
            values = {
                "passes": len(att), "passes_completed": len(done),
                "pass_accuracy": len(done) / len(att) if att else 0.0,
                "progressive_passes": sum(1 for e in done if e.end_x - e.x >= 10 and e.end_x > 52.5),
                "recoveries": len(rec), "recovery_x": sum(e.x for e in rec) / len(rec) if rec else 0.0,
                "losses": len(lost),
                "counterpress": sum(_won_back(rec_t, e.t) for e in lost) / len(lost) if lost else 0.0,
                "final_third_entries": sum(1 for e in mine if e.type == "final_third_entry"),
                "box_entries": sum(1 for e in mine if e.type == "box_entry"),
                "sequences": len(mine_seq),
                "seq_passes": sum(s.passes for s in mine_seq) / len(mine_seq) if mine_seq else 0.0,
                "seq_s": sum(s.t_end - s.t_start for s in mine_seq) / len(mine_seq) if mine_seq else 0.0,
                "ppda": opp_passes / high_rec if high_rec else float(opp_passes),
                "fast_breaks": sum(1 for s in mine_seq if s.how == "recovery" and any(
                    ev[1] == "box_entry" and ev[0] - s.t_start <= FAST_BREAK_S for ev in s.events)),
            }
            rows += [(team, half, name, float(values[name])) for name in EVENT_METRICS]
    return rows


# A team's typical value over the match, drawn once; PHASE_ADJ bends it by phase.
TYPICAL = {"gap_def_mid": (12, 19), "gap_mid_att": (10, 17), "press_dist": (5, 13),
           "press_count": (1.3, 3.6), "behind_ball": (4.5, 8.5), "space_share": (0.42, 0.58),
           "space_final_third": (0.35, 0.7)}
PHASE_ADJ = {("gap_def_mid", "trans_out"): 1.25, ("gap_def_mid", "in"): 1.05, ("gap_def_mid", "out"): 0.95,
             ("gap_mid_att", "trans_in"): 1.2, ("gap_mid_att", "trans_out"): 1.1, ("gap_mid_att", "in"): 0.95,
             ("press_dist", "trans_out"): 0.8, ("press_count", "trans_out"): 1.25,
             ("behind_ball", "in"): 0.65, ("behind_ball", "trans_in"): 0.75,
             ("behind_ball", "out"): 1.15, ("behind_ball", "trans_out"): 1.2,
             ("space_share", "in"): 1.18, ("space_share", "out"): 0.82}
CAPS = {"behind_ball": 10.0, "space_share": 1.0, "space_final_third": 1.0, "field_tilt": 1.0}
LANE_WEIGHT = {"lane_left": 0.8, "lane_half_left": 1.2, "lane_centre": 1.6, "lane_half_right": 1.2,
               "lane_right": 0.8}


def _shares(rnd: random.Random, weights: dict[str, float]) -> dict[str, float]:
    raw = {n: w * rnd.uniform(0.8, 1.2) for n, w in weights.items()}
    return {n: v / sum(raw.values()) for n, v in raw.items()}


def _tactics(rnd: random.Random, own: float) -> list[tuple[int, str, str, float]]:
    """(half, phase, name, value) of the shape/space metrics of one team."""
    base = {n: rnd.uniform(*r) for n, r in TYPICAL.items()}
    base["field_tilt"] = min(0.9, rnd.uniform(0.15, 0.5) * own / 0.5)
    blocks = {n: rnd.uniform(0.2, 1.0) for n in ("block_high", "block_mid", "block_low")}
    values: dict[tuple[int, str, str], float] = {}
    for half in (1, 2):
        block, lane = _shares(rnd, blocks), _shares(rnd, LANE_WEIGHT)
        for name, (phases, _) in TACTIC_METRICS.items():
            for phase in phases:
                if name in block or name in lane:
                    v = (block | lane)[name]
                else:
                    v = base[name] * PHASE_ADJ.get((name, phase), 1.0) * rnd.gauss(1, 0.04)
                    v = min(v, CAPS.get(name, 1e9))
                values[half, phase, name] = round(v, 3)
    for (half, phase, name) in [k for k in values if k[0] == 1]:
        values[0, phase, name] = round((values[1, phase, name] + values[2, phase, name]) / 2, 3)
    return [(h, p, n, v) for (h, p, n), v in values.items()]


def _clock(duration: float, half2: float, gaps: list, goals: list[tuple[float, str]],
           stoppage: tuple[float, float]) -> list[tuple]:
    """(t_s, game_s, home_goals, away_goals) once a second while the radar is on. Each half
    runs into stoppage time (past 45:00 / 90:00); half 2 restarts at 45:00. A goal shows on
    the HUD after its replay, at the first read past the gap."""
    rows = []
    for second in range(int(duration)):
        t = float(second)
        if any(a <= t < b for a, b in gaps):
            continue
        if t < half2:
            game = (2700 + stoppage[0]) * t / half2
        else:
            game = 2700 + (2700 + stoppage[1]) * (t - half2) / (duration - half2)
        home = sum(1 for gt, side in goals if side == "home" and gt <= t)
        away = sum(1 for gt, side in goals if side == "away" and gt <= t)
        rows.append((t, round(game, 1), home, away))
    return rows


def _smooth(a: np.ndarray, w: int) -> np.ndarray:
    """Moving average over w rows (edges held), same shape as a."""
    pad = np.pad(a, ((w // 2, w - 1 - w // 2), (0, 0)), mode="edge")
    c = np.cumsum(np.vstack([np.zeros((1, a.shape[1])), pad]), axis=0)
    return (c[w:] - c[:-w]) / w


def _frames(rnd: random.Random, mid: str, duration: float, half2: float, seqs: list[Seq],
            gaps: list, roles: dict) -> list[tuple]:
    """Team "a"-frame tracks at 10 Hz: the ball follows the sequences' passes, the players keep
    their formation spots shifted by the ball and phase, and the holder runs onto the ball."""
    n = int(duration * HZ)
    ts = np.arange(n) / HZ

    def to_a(team: str, x: float, y: float) -> tuple[float, float]:
        return (x, y) if team == "a" else (105 - x, 68 - y)

    wp, last = [], None
    for s in seqs:
        pts = [(t, *to_a(s.team, x, y)) for t, x, y in s.path]
        if last and s.t_start - last[0] > 1.5:
            wp.append((s.t_start - 1.0, last[1], last[2]))   # carried to the restart spot at the end of the stoppage
        wp += pts
        last = pts[-1]
    wp.sort(key=lambda p: p[0])
    wt = [p[0] for p in wp]
    for i in range(1, len(wt)):
        wt[i] = max(wt[i], wt[i - 1] + 1e-3)
    ball = np.stack([np.interp(ts, wt, [p[1] for p in wp]), np.interp(ts, wt, [p[2] for p in wp])], axis=1)

    def span(t0: float, t1: float) -> slice:
        i0, i1 = np.searchsorted(ts, [t0, t1])
        return slice(i0, i1)

    poss = np.full(n, -1)
    attract = np.zeros((n, 22))
    for s in seqs:
        poss[span(s.t_start, s.t_end)] = "ab".index(s.team)
        for t0, t1, role in s.holds:
            attract[span(t0, t1), 11 * "ab".index(s.team) + role - 1] = 1.0
    valid = np.ones(n, bool)
    for a, b in gaps:
        valid[span(a, b)] = False
    attract = _smooth(attract, 8)
    ball_slow = _smooth(ball, 30)

    rng = np.random.default_rng(rnd.getrandbits(64))
    period, phase = rng.uniform(6, 14, (22, 2)), rng.uniform(0, 2 * np.pi, (22, 2))
    wobble = 1.2 * np.sin(2 * np.pi * ts[:, None, None] / period + phase)
    out = np.empty((n, 22, 2))
    for ti, team in enumerate("ab"):
        norm = (lambda p: p) if team == "a" else (lambda p: PITCH - p)
        slow, now = norm(ball_slow), norm(ball)
        mine = _smooth(np.where(poss == ti, 1.0, np.where(poss < 0, 0.0, -1.0))[:, None], 30)
        pos = np.empty((n, 11, 2))
        pos[:, :, 0] = roles[team][None, :, 0] + SHIFT_X * (slow[:, :1] - 52.5) + IN_POSSESSION_X * mine
        pos[:, 0, 0] = 5 + 0.08 * (slow[:, 0] - 52.5)
        pos[:, :, 1] = roles[team][None, :, 1] + SHIFT_Y * (slow[:, 1:] - 34)
        pos += wobble[:, 11 * ti:11 * ti + 11]
        w = attract[:, 11 * ti:11 * ti + 11, None]
        pos = pos * (1 - w) + now[:, None, :] * w
        out[:, 11 * ti:11 * ti + 11] = norm(pos)   # the mirror is its own inverse
    for i in range(1, n):    # nobody outruns a sprint, not even to catch a pass
        d = out[i] - out[i - 1]
        out[i] = out[i - 1] + d * np.minimum(1.0, MAX_STEP_M / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9))[:, None]
    blobs = np.round(np.clip(out, 0, PITCH) * 10).astype("<i2").reshape(n, 44)
    possession = ("a", "b", "")
    return [(mid, round(i / HZ, 1), 1 if i / HZ < half2 else 2, possession[poss[i]], int(poss[i] < 0),
             float(round(ball[i, 0], 1)), float(round(ball[i, 1], 1)), blobs[i].tobytes())
            for i in np.flatnonzero(valid).tolist()]


def fill(con: sqlite3.Connection, rnd: random.Random, mid: str, duration: float, half2: float,
         roles: dict[str, np.ndarray], share: float, goals: list[tuple[int, str]],
         sides: dict[str, str], frames: bool) -> None:
    """Writes the version 4 rows of one match. goals: (half, team) of each goal, the score the
    match already has; roles: report-role spots (11, 2) of each team's formation."""
    spots = {t: r.tolist() for t, r in roles.items()}
    seqs, gaps = _story(rnd, duration, half2, spots, share, goals)
    events = _events(seqs)
    goal_times = [(e.t, sides[e.team]) for e in events if e.type == "goal"]

    con.executemany("INSERT INTO clock VALUES (?, ?, ?, ?, ?)",
                    [(mid, *row) for row in _clock(duration, half2, gaps, goal_times,
                                                   (rnd.uniform(*STOPPAGE_S), rnd.uniform(*STOPPAGE_S)))])
    con.executemany("INSERT INTO sequences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (mid, i, s.team, s.half, round(s.t_start, 2), round(s.t_end, 2), s.how, s.end_how, *s.start,
         *s.end, s.max_x, s.passes) for i, s in enumerate(seqs)])
    con.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [(mid, *e) for e in events])
    metrics = [(mid, team, half, "all", name, value) for team, half, name, value in _event_metrics(events, seqs)]
    for team in "ab":
        own = share if team == "a" else 1 - share
        metrics += [(mid, team, half, phase, name, value) for half, phase, name, value in _tactics(rnd, own)]
    con.executemany("INSERT INTO team_metrics VALUES (?, ?, ?, ?, ?, ?)", metrics)
    if frames:
        con.executemany("INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        _frames(rnd, mid, duration, half2, seqs, gaps, roles))
    devdb_v8.fill(con, mid, duration, half2, roles, seqs, events, gaps, metrics)
    devdb_screens.fill(con, mid, duration, half2, [(e.t, e.half, e.team) for e in events if e.type == "goal"], gaps)
