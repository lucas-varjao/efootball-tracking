"""Team metrics split by score state: how a team plays when it is ahead, level or behind.

The state is the team's own, from the HUD goals: (recording time, radar team
that scored), in time order. A goal counts from its time on. Without goals
every moment is `level`.

`by_state` gives, for one team and the whole match, the open-play metrics of
`report.build` restricted to each state that has open-play frames:

- tactics metrics (`tactics.METRICS`, each in its own phases) from the
  analysed frames of the state;
- block metrics (`metrics.METRICS`) in phases all / in / out;
- event metrics (`events.team_values`, phase "all") from the events and
  sequences whose time falls in the state (a sequence counts by its start);
- `open_play_s` (phase "all"): open-play seconds in the state.
"""

from collections.abc import Sequence

import numpy as np
import pandas as pd

from . import events, metrics, tactics

STATES = ("ahead", "level", "behind")
OPEN_PLAY_S = "open_play_s"


def states_of(t: np.ndarray, goals: Sequence[tuple[float, str]], team: str) -> np.ndarray:
    """State of `team` at each recording time in t: "ahead", "level" or "behind"."""
    t = np.asarray(t, dtype=float)
    own = np.sort([g for g, scorer in goals if scorer == team])
    other = np.sort([g for g, scorer in goals if scorer != team])
    diff = np.searchsorted(own, t, side="right") - np.searchsorted(other, t, side="right")
    return np.where(diff > 0, "ahead", np.where(diff < 0, "behind", "level"))


def state_of(t: float, goals: Sequence[tuple[float, str]], team: str) -> str:
    return str(states_of(np.array([t]), goals, team)[0])


def _mean_rows(state: str, phase: str, name: str, v: np.ndarray) -> list[dict]:
    v = v[np.isfinite(v)]
    return [{"state": state, "phase": phase, "metric": name, "value": float(v.mean())}] if len(v) else []


def by_state(team: str, goals: Sequence[tuple[float, str]], hz: float, t: np.ndarray,
             values: dict[str, np.ndarray], blk: dict[str, np.ndarray], phase: np.ndarray,
             since: np.ndarray, ev: pd.DataFrame, seqs: pd.DataFrame) -> pd.DataFrame:
    """Rows (state, phase, metric, value) of one team.

    t, values, blk, phase, since: the team's open-play analysed frames (recording
    time, `tactics.per_frame` values, `metrics.block` values, phase "in" / "out" /
    "" and seconds since possession changed). ev, seqs: all the match's events and
    sequences (`t`, `team`, `type` / `t_start`, `team`); hz: analysed frames a second."""
    frame_state = states_of(t, goals, team)
    ev_state = states_of(ev["t"].to_numpy(), goals, team)
    seq_state = states_of(seqs["t_start"].to_numpy(), goals, team)
    mine, theirs = (ev["team"] == team).to_numpy(), (ev["team"] != team).to_numpy()
    rec_t = ev.loc[mine & (ev["type"] == "recovery").to_numpy(), "t"].to_numpy()
    rows: list[dict] = []
    for state in STATES:
        m = frame_state == state
        if not m.any():
            continue
        agg = tactics.aggregate({k: v[m] for k, v in values.items()}, np.zeros(m.sum(), int),
                                phase[m], since[m])
        rows += [{"state": state, "phase": r.phase, "metric": r.metric, "value": r.value}
                 for r in agg.itertuples()]
        for ph in ("all", "in", "out"):
            pm = m if ph == "all" else m & (phase == ph)
            for name in metrics.METRICS:
                rows += _mean_rows(state, ph, name, blk[name][pm])
        in_state = ev_state == state
        vals = events.team_values(ev[mine & in_state], ev[theirs & in_state],
                                  seqs[(seqs["team"] == team).to_numpy() & (seq_state == state)], rec_t)
        rows += [{"state": state, "phase": "all", "metric": k, "value": float(v)} for k, v in vals.items()]
        rows.append({"state": state, "phase": "all", "metric": OPEN_PLAY_S, "value": m.sum() / hz})
    return pd.DataFrame(rows, columns=["state", "phase", "metric", "value"])
