"""Match report: tracks -> sides and halves, possession, roles, formations,
block metrics and heatmaps, as tables ready for store.py.

Halves are 1 and 2, with 0 meaning the whole match. Phases are "all", "in"
(the team has the ball) and "out" (the other team has it); frames whose
possession is unknown only count in "all". Positions are normalized: each
team attacks toward x = 105.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import formation, metrics, phases, track
from .radar import TEAMS

SAMPLE_HZ = 10          # analysis rate; tracks are at the video rate
WINDOW_S = 5.0          # time series resolution
PHASES = ("all", "in", "out")


@dataclass
class Report:
    fps: float
    half2_start_s: float | None
    phases: pd.DataFrame        # team, half, phase, label, seconds, metrics...
    roles: pd.DataFrame         # team, half, phase, role, line, x, y
    windows: pd.DataFrame       # team, t_start, half, possession, metrics...
    possession: pd.DataFrame    # half, a_s, b_s, unknown_s
    heatmaps: pd.DataFrame      # team, half, phase, role, counts (seconds per cell, row-major)
    quality: dict[str, float] = field(default_factory=dict)


def _team_frames(players: pd.DataFrame, team: str, frames: np.ndarray) -> np.ndarray:
    d = players[(players["team"] == team) & players["frame"].isin(frames)]
    d = d.sort_values(["frame", "slot"])
    return d[["x", "y"]].to_numpy().reshape(len(frames), track.PLAYERS, 2)


def _subsets(half: np.ndarray, phase: np.ndarray):
    for h in (0, 1, 2):
        for ph in PHASES:
            m = (half == h if h else np.ones(len(half), bool)) & (phase == ph if ph != "all" else True)
            if m.any():
                yield h, ph, m


def build(tr: track.Tracks, fps: float) -> Report:
    hv = phases.halves(phases.side_scores(tr.players))
    poss = phases.possession(tr.players, tr.ball, fps, tr.ring).set_index("frame")

    # Sampled frames in which both teams have all 11 slots.
    step = max(1, round(fps / SAMPLE_HZ))
    full = tr.players.groupby("frame")["slot"].size() == len(TEAMS) * track.PLAYERS
    frames = full.index[full & (full.index % step == 0)].to_numpy()
    seg = tr.players.drop_duplicates("frame").set_index("frame").loc[frames, "segment"].to_numpy()
    half = hv.loc[seg, "half"].to_numpy()
    a_left = hv.loc[seg, "a_left"].to_numpy().astype(bool)
    t = frames / fps
    owner = poss.loc[frames, "possession"].to_numpy()

    rows_ph, rows_roles, rows_win, rows_heat = [], [], [], []
    for team in TEAMS:
        xy = _team_frames(tr.players, team, frames)
        attacks_right = a_left if team == TEAMS[0] else ~a_left
        x, y = phases.normalize(xy[:, :, 0], xy[:, :, 1], attacks_right[:, None])
        xy = np.stack([x, y], axis=2)
        roles, templates = formation.assign_roles(xy, seg)
        number = np.concatenate([[1], formation.role_order(templates)])[roles]   # 1 = GK
        phase = np.where(owner == team, "in", np.where(owner == "", "", "out"))

        # Role order per frame: (n, 11) slot index of role number 1..11.
        by_role = np.argsort(number, axis=1)
        pos = np.take_along_axis(xy, by_role[:, :, None], axis=1)
        out = pos[:, 1:]
        rel = out - out.mean(axis=1, keepdims=True)

        whole_out = phase == "out"
        lines = formation.lines(rel[whole_out if whole_out.any() else slice(None)].mean(axis=0)[:, 0])
        back_line = len(lines[0])
        blk = metrics.block(out, back_line)

        for h, ph, m in _subsets(half, phase):
            groups = formation.lines(rel[m].mean(axis=0)[:, 0])
            line_of = {k: i for i, g in enumerate(groups) for k in g}
            rows_ph.append({"team": team, "half": h, "phase": ph, "label": formation.label(groups),
                            "seconds": m.sum() / SAMPLE_HZ,
                            **{k: float(v[m].mean()) for k, v in blk.items()}})
            mean = pos[m].mean(axis=0)
            for r in range(track.PLAYERS):
                rows_roles.append({"team": team, "half": h, "phase": ph, "role": r + 1,
                                   "line": 0 if r == 0 else line_of[r - 1] + 1,
                                   "x": float(mean[r, 0]), "y": float(mean[r, 1])})
                heat = metrics.heatmap(pos[m, r, 0], pos[m, r, 1], 1 / SAMPLE_HZ)
                rows_heat.append({"team": team, "half": h, "phase": ph, "role": r + 1,
                                  "counts": heat.round(2).ravel().tolist()})

        w = pd.DataFrame({"t_start": np.floor(t / WINDOW_S) * WINDOW_S, "half": half,
                          "known": owner != "", "has": owner == team, **blk})
        g = w.groupby("t_start")
        win = g[list(metrics.METRICS)].mean()
        win["half"] = g["half"].agg(lambda s: int(s.mode().iloc[0]))
        win["possession"] = g["has"].sum() / g["known"].sum().replace(0, np.nan)
        win["team"] = team
        rows_win.append(win.reset_index())

    known = owner != ""
    rows_poss = []
    for h in (0, 1, 2):
        m = half == h if h else np.ones(len(half), bool)
        if m.any():
            rows_poss.append({"half": h, **{f"{tm}_s": (m & (owner == tm)).sum() / SAMPLE_HZ for tm in TEAMS},
                              "unknown_s": (m & ~known).sum() / SAMPLE_HZ})
    h2 = hv[hv["half"] == 2]
    quality = {**tr.quality,
               "analysed_s": len(frames) / SAMPLE_HZ,
               "possession_known_share": float(known.mean()) if len(known) else 0.0,
               "possession_control_share": float((poss["control"] != "").mean())}
    return Report(fps, float(h2["first"].min() / fps) if len(h2) else None,
                  pd.DataFrame(rows_ph), pd.DataFrame(rows_roles),
                  pd.concat(rows_win, ignore_index=True), pd.DataFrame(rows_poss),
                  pd.DataFrame(rows_heat), quality)
