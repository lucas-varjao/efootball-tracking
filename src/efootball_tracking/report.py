"""Match report: tracks -> sides and halves, possession, dead ball, roles,
formations, block metrics, heatmaps, ball events and extra team metrics, as
tables ready for store.py.

Halves are 1 and 2, 3 for extra time (both its halves), with 0 meaning the
whole match. Phases are "all", "in"
(the team has the ball) and "out" (the other team has it); frames whose
possession is unknown only count in "all". Dead-ball frames (from a stoppage
to the restart, states.py) count in no aggregate. Positions are normalized:
each team attacks toward x = 105.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import (
    events,
    formation,
    gamestate,
    metrics,
    phases,
    shots,
    states,
    tactics,
    track,
)
from .radar import TEAMS

SAMPLE_HZ = 10          # analysis rate; tracks are at the video rate
WINDOW_S = 5.0          # time series resolution
PHASES = ("all", "in", "out")
HALVES = (0, 1, 2, 3)   # 0 = whole match, 3 = extra time
SHOT_COLS = ["t_s", "half", "seq", "team", "role", "x", "y", "end_x", "end_y", "outcome", "xg"]
STATE_COLS = ["team", "state", "phase", "metric", "value"]
ROLE_MAX_DT_S = 0.5     # an event takes the roles of the nearest analysed frame this close


@dataclass
class Report:
    fps: float
    half2_start_s: float | None
    extra_start_s: float | None  # recording time extra time starts; None without it
    phases: pd.DataFrame        # team, half, phase, label, seconds, metrics...
    roles: pd.DataFrame         # team, half, phase, role, line, x, y
    windows: pd.DataFrame       # team, t_start, half, possession, metrics...
    possession: pd.DataFrame    # half, a_s, b_s, unknown_s
    heatmaps: pd.DataFrame      # team, half, phase, role, counts (seconds per cell, row-major)
    frames: pd.DataFrame        # t_s, half, possession, dead, ball_x, ball_y, players (bytes): table `frames`
    events: pd.DataFrame        # t_s, half, seq, team, type, role, to_role, x, y, end_x, end_y
    sequences: pd.DataFrame     # as the `sequences` table, without match_id
    team_metrics: pd.DataFrame  # team, half, phase, metric, value
    quality: dict[str, float] = field(default_factory=dict)
    shots: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=SHOT_COLS))   # table `shots`
    state_metrics: pd.DataFrame = field(                       # team, state, phase, metric, value
        default_factory=lambda: pd.DataFrame(columns=STATE_COLS))

    def half_at(self, t: float) -> int:
        """Half of a recording time: 3 from extra time's start, 2 from the second half's."""
        if self.extra_start_s is not None and t >= self.extra_start_s:
            return 3
        return 2 if self.half2_start_s is not None and t >= self.half2_start_s else 1


def _team_frames(players: pd.DataFrame, team: str, frames: np.ndarray) -> np.ndarray:
    d = players[(players["team"] == team) & players["frame"].isin(frames)]
    d = d.sort_values(["frame", "slot"])
    return d[["x", "y"]].to_numpy().reshape(len(frames), track.PLAYERS, 2)


def _subsets(half: np.ndarray, phase: np.ndarray):
    for h in HALVES:
        for ph in PHASES:
            m = (half == h if h else np.ones(len(half), bool)) & (phase == ph if ph != "all" else True)
            if m.any():
                yield h, ph, m


def _norm(xy: np.ndarray, attacks_right: np.ndarray) -> np.ndarray:
    """(n, k, 2) or (n, 2) positions for a side that attacks right where attacks_right."""
    ar = attacks_right[:, None] if xy.ndim == 3 else attacks_right
    x, y = phases.normalize(xy[..., 0], xy[..., 1], ar)
    return np.stack([x, y], axis=-1)


def _pack(players: np.ndarray) -> list[bytes]:
    """(n, 22, 2) metres -> per frame 44 little-endian int16 decimetres."""
    dm = np.clip(np.round(players * 10), -32768, 32767).astype("<i2")
    return [row.tobytes() for row in dm.reshape(len(dm), -1)]


def _roles_of(ev: pd.DataFrame, frames: np.ndarray, seg: np.ndarray, numbers: dict[str, np.ndarray],
              seg_of: pd.Series, fps: float) -> pd.DataFrame:
    """Report roles of the events' slots, from the nearest analysed frame of the same segment."""
    ev = ev.copy()
    ev["role"] = ev["to_role"] = pd.NA
    if not len(ev) or not len(frames):
        return ev
    i = np.clip(np.searchsorted(frames, ev["frame"].to_numpy()), 0, len(frames) - 1)
    prev = np.clip(i - 1, 0, len(frames) - 1)
    f = ev["frame"].to_numpy()
    i = np.where(np.abs(frames[prev] - f) < np.abs(frames[i] - f), prev, i)
    ok = (np.abs(frames[i] - f) <= ROLE_MAX_DT_S * fps) & (seg[i] == seg_of.loc[f].to_numpy())
    for col, slot_col, mask in (("role", "slot", ok), ("to_role", "to_slot", ok & (ev["type"] == "pass"))):
        out = []
        for k, (team, slot) in enumerate(zip(ev["team"], ev[slot_col], strict=True)):
            out.append(int(numbers[team][i[k], slot]) if mask[k] and slot >= 0 else pd.NA)
        ev[col] = pd.array(out, dtype="Int64")
    return ev


def build(tr: track.Tracks, fps: float, extra_from_s: float | None = None,
          goals: Sequence[tuple[float, str]] = ()) -> Report:
    """`extra_from_s`: recording time after the end of normal time when the
    match went to extra time (match_cli.extra_from), else None. `goals`: the
    HUD's goals as (recording time, radar team that scored), in time order."""
    hv = phases.halves(phases.side_scores(tr.players), None if extra_from_s is None else extra_from_s * fps)
    poss_df = phases.possession(tr.players, tr.ball, fps, tr.ring)
    st = states.classify(tr.players, tr.ball, poss_df, fps).set_index("frame")
    poss = poss_df.set_index("frame")
    ball_ix = tr.ball.set_index("frame")

    # Sampled frames in which both teams have all 11 slots.
    step = max(1, round(fps / SAMPLE_HZ))
    full = tr.players.groupby("frame")["slot"].size() == len(TEAMS) * track.PLAYERS
    frames = full.index[full & (full.index % step == 0)].to_numpy()
    seg = tr.players.drop_duplicates("frame").set_index("frame").loc[frames, "segment"].to_numpy()
    half = hv.loc[seg, "half"].to_numpy()
    a_left = hv.loc[seg, "a_left"].to_numpy().astype(bool)
    t = frames / fps
    owner = poss.loc[frames, "possession"].to_numpy()
    dead = st.loc[frames, "dead"].to_numpy().astype(bool)
    since = st.loc[frames, "since_change_s"].to_numpy(dtype=float)
    live = ~dead
    ball_raw = ball_ix.loc[frames, ["x", "y"]].to_numpy(dtype=float)
    raw = {team: _team_frames(tr.players, team, frames) for team in TEAMS}

    rows_ph, rows_roles, rows_win, rows_heat, rows_tm = [], [], [], [], []
    numbers, in_a_frame, open_play = {}, {}, {}
    for team in TEAMS:
        other = TEAMS[1] if team == TEAMS[0] else TEAMS[0]
        attacks_right = a_left if team == TEAMS[0] else ~a_left
        xy = _norm(raw[team], attacks_right)
        roles, templates = formation.assign_roles(xy, seg, fit=live)
        number = np.concatenate([[1], formation.role_order(templates)])[roles]   # 1 = GK
        numbers[team] = number
        phase = np.where(owner == team, "in", np.where(owner == "", "", "out"))

        # Role order per frame: (n, 11) slot index of role number 1..11.
        by_role = np.argsort(number, axis=1)
        pos_all = np.take_along_axis(xy, by_role[:, :, None], axis=1)
        in_a_frame[team] = _norm(np.take_along_axis(raw[team], by_role[:, :, None], axis=1), a_left)
        opp_all = _norm(raw[other], attacks_right)
        ball_all = _norm(ball_raw, attacks_right)

        # Aggregates: open play only.
        pos, opp, ball, ph, hf, tl, sc = (a[live] for a in (pos_all, opp_all, ball_all, phase, half, t, since))
        out = pos[:, 1:]
        rel = out - out.mean(axis=1, keepdims=True)
        whole_out = ph == "out"
        lines = formation.lines(rel[whole_out if whole_out.any() else slice(None)].mean(axis=0)[:, 0])
        blk = metrics.block(out, len(lines[0]))

        for h, p, m in _subsets(hf, ph):
            groups = formation.lines(rel[m].mean(axis=0)[:, 0])
            line_of = {k: i for i, g in enumerate(groups) for k in g}
            rows_ph.append({"team": team, "half": h, "phase": p, "label": formation.label(groups),
                            "seconds": m.sum() / SAMPLE_HZ,
                            **{k: float(v[m].mean()) for k, v in blk.items()}})
            mean = pos[m].mean(axis=0)
            for r in range(track.PLAYERS):
                rows_roles.append({"team": team, "half": h, "phase": p, "role": r + 1,
                                   "line": 0 if r == 0 else line_of[r - 1] + 1,
                                   "x": float(mean[r, 0]), "y": float(mean[r, 1])})
                heat = metrics.heatmap(pos[m, r, 0], pos[m, r, 1], 1 / SAMPLE_HZ)
                rows_heat.append({"team": team, "half": h, "phase": p, "role": r + 1,
                                  "counts": heat.round(2).ravel().tolist()})

        w = pd.DataFrame({"t_start": np.floor(tl / WINDOW_S) * WINDOW_S, "half": hf,
                          "known": ph != "", "has": ph == "in", **blk})
        g = w.groupby("t_start")
        win = g[list(metrics.METRICS)].mean()
        win["half"] = g["half"].agg(lambda s: int(s.mode().iloc[0]))
        win["possession"] = g["has"].sum() / g["known"].sum().replace(0, np.nan)
        win["team"] = team
        rows_win.append(win.reset_index())

        values = tactics.per_frame(pos, opp, ball, lines)
        rows_tm.append(tactics.aggregate(values, hf, ph, sc).assign(team=team))
        open_play[team] = (tl, values, blk, ph, sc)

    seg_of = tr.ball.set_index("frame")["segment"]
    # Segments too short to track any player have no side: they take the previous one's.
    side = hv[["half", "a_left"]].reindex(np.arange(int(seg_of.max()) + 1)).ffill().bfill()
    ctx = pd.DataFrame({"frame": tr.ball["frame"].to_numpy(),
                        "half": side.loc[tr.ball["segment"], "half"].to_numpy().astype(int),
                        "a_left": side.loc[tr.ball["segment"], "a_left"].to_numpy().astype(bool)})
    ev, seqs = events.detect(tr.players, tr.ball, poss_df, st.reset_index(), ctx, fps)
    rows_tm.append(events.team_metrics(ev, seqs, ctx))
    state_metrics = pd.concat(
        [gamestate.by_state(team, goals, SAMPLE_HZ, *open_play[team], ev, seqs).assign(team=team)
         for team in TEAMS], ignore_index=True)[STATE_COLS]
    sh = shots.detect(tr.players, tr.ball, poss_df, st.reset_index(), ctx, fps, ev, seqs, goals)
    sh = _roles_of(sh.assign(type="shot", to_slot=-1), frames, seg, numbers, seg_of, fps)
    sh = sh.assign(t_s=sh["t"])[SHOT_COLS]
    ev = _roles_of(ev, frames, seg, numbers, seg_of, fps)
    ev = ev.assign(t_s=ev["t"])[["t_s", "half", "seq", "team", "type", "role", "to_role",
                                 "x", "y", "end_x", "end_y"]]

    known = owner != ""
    rows_poss = []
    for h in HALVES:
        m = (half == h if h else np.ones(len(half), bool)) & live
        if m.any():
            rows_poss.append({"half": h, **{f"{tm}_s": (m & (owner == tm)).sum() / SAMPLE_HZ for tm in TEAMS},
                              "unknown_s": (m & ~known).sum() / SAMPLE_HZ})
    ball_a = _norm(ball_raw, a_left)
    frames_df = pd.DataFrame({
        "t_s": t, "half": half, "possession": owner, "dead": dead,
        "ball_x": ball_a[:, 0], "ball_y": ball_a[:, 1],
        "players": _pack(np.concatenate([in_a_frame[TEAMS[0]], in_a_frame[TEAMS[1]]], axis=1))})
    start = {h: float(hv.loc[hv["half"] == h, "first"].min() / fps) if (hv["half"] == h).any() else None
             for h in (2, 3)}
    quality = {**tr.quality,
               "analysed_s": len(frames) / SAMPLE_HZ,
               "dead_share": float(dead.mean()) if len(dead) else 0.0,
               "possession_known_share": float(known[live].mean()) if live.any() else 0.0,
               "possession_control_share": float((poss["control"] != "").mean())}
    tm = pd.concat(rows_tm, ignore_index=True)
    return Report(fps, start[2], start[3],
                  pd.DataFrame(rows_ph), pd.DataFrame(rows_roles),
                  pd.concat(rows_win, ignore_index=True), pd.DataFrame(rows_poss),
                  pd.DataFrame(rows_heat), frames_df, ev, seqs,
                  tm[["team", "half", "phase", "metric", "value"]], quality, sh, state_metrics)
