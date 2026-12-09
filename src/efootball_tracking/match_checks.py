"""Checks of a built report against the game's own screens and the HUD, and
the HUD goals as events: what `efb-match build` records in `quality` and the
notes it prints."""

import numpy as np
import pandas as pd

from . import gamestats, hud, recordings, report


def possession_check(rec: recordings.Recording, rep: report.Report,
                      screens: list[gamestats.Screen]) -> dict[str, float]:
    """Estimated minus game possession of team "a", in points: half-time screen
    vs half 1, full-time screen vs the whole match."""
    out = {}
    home_is_a = rec.teams["a"].side == "home"
    for s in screens:
        game = s.value(gamestats.POSSESSION)
        half = 1 if s.moment == "half" else 0
        row = rep.possession[rep.possession["half"] == half]
        if game is None or row.empty or not (known := row["a_s"].iloc[0] + row["b_s"].iloc[0]):
            continue
        game_a = (game[0] if home_is_a else game[1]) / sum(game)
        out[f"possession_error_{s.moment}"] = 100 * (row["a_s"].iloc[0] / known - game_a)
    return out


GOAL_LOOKBACK_S = 30.0


def goal_moment(ball: pd.DataFrame, t: float) -> float:
    """When the goal went in: the HUD shows the new score only after the
    replay, and the game cuts the radar the moment the ball crosses the line, so
    it is the end of the last radar segment before the read (on the matches
    recorded so far the ball is on the goal line there, inside the posts)."""
    ends = ball.groupby("segment")["t"].max()
    before = ends[ends < t]
    if len(before) and t - before.iloc[-1] <= GOAL_LOOKBACK_S:
        return float(before.iloc[-1])
    return t


def goal_events(rec: recordings.Recording, rep: report.Report, goals: list[hud.Goal],
                 ball: pd.DataFrame) -> pd.DataFrame:
    """Goals read on the HUD as events of the scoring radar team (no position)."""
    team_of = {tm.side: k for k, tm in rec.teams.items()}
    rows = []
    for g in goals:
        t = goal_moment(ball, g.t)
        rows.append({"t_s": t, "half": rep.half_at(t), "seq": pd.NA,
                     "team": team_of[g.side], "type": "goal", "role": pd.NA, "to_role": pd.NA,
                     "x": np.nan, "y": np.nan, "end_x": np.nan, "end_y": np.nan})
    return pd.DataFrame(rows, columns=rep.events.columns)


HUD_SCORE_FROM = 45 * 60     # the dashboard's store.HUDScoreFrom: a last HUD read in the 2nd half


def score_notes(screens: list[gamestats.Screen], reads: list[hud.Read]) -> list[str]:
    """Without a full-time score the dashboard shows the last HUD read's (from the 2nd half)."""
    if any(s.moment == "full" and s.home_goals is not None and s.away_goals is not None for s in screens):
        return []
    last = next((r for r in reversed(reads) if r.game_s is not None and r.home is not None), None)
    if last is None or last.game_s < HUD_SCORE_FROM:
        return ["Sem placar final: a gravação não tem a tela de fim de jogo."]
    note = (f"Sem a tela de fim de jogo (desistência ou gravação cortada): placar do HUD aos "
            f"{int(last.game_s) // 60}', {last.home} x {last.away}. Numa desistência o placar "
            "oficial pode ser outro (3 x 0).")
    return [note]


def hud_check(reads: list[hud.Read], goals: list[hud.Goal], screens: list[gamestats.Screen],
               rep: report.Report) -> dict[str, float]:
    """Share of the analysed time with a game clock, and whether the HUD's goals
    add up to each stats screen's score (1 yes, 0 no)."""
    out = {"clock_share": 0.0}
    if len(rep.frames):
        game = hud.game_time(reads, rep.frames["t_s"].to_numpy()) if reads else np.full(len(rep.frames), np.nan)
        out["clock_share"] = float(np.isfinite(game).mean())
    for s in screens:
        if s.home_goals is None or s.away_goals is None:
            continue
        before = [g for g in goals if g.t <= s.t]
        score = (before[-1].home, before[-1].away) if before else (0, 0)
        out[f"hud_goals_ok_{s.moment}"] = float(score == (s.home_goals, s.away_goals))
    return out


PASSES = ("passes",)
PASSES_OK = ("passes certos",)


def passes_check(rec: recordings.Recording, rep: report.Report,
                  screens: list[gamestats.Screen]) -> dict[str, float]:
    """Detected minus game passes (attempted and completed) per radar team, in
    percent of the game's: half-time screen vs half 1, full-time vs the match."""
    out = {}
    ev = rep.events
    for s in screens:
        half = ev["half"] == 1 if s.moment == "half" else np.ones(len(ev), bool)
        for names, types, key in ((PASSES, ("pass", "pass_lost"), "passes"), (PASSES_OK, ("pass",), "passes_ok")):
            game = s.value(names)
            if game is None:
                continue
            for k, tm in rec.teams.items():
                g = game[0] if tm.side == "home" else game[1]
                n = int((half & (ev["team"] == k) & ev["type"].isin(types)).sum())
                if g:
                    out[f"{key}_error_{s.moment}_{k}"] = 100 * (n - g) / g
    return out
