"""Shots: the ball released toward the goal mouth from events.SHOT_FROM_X or
closer, with where it ended (goal, saved, off, blocked) and a simple xG.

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

import pandas as pd

OUTCOMES = ("goal", "saved", "off", "blocked")
SHOT_COLS = ["frame", "t", "half", "seq", "team", "slot", "x", "y", "end_x", "end_y", "outcome", "xg"]


def detect(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, dead: pd.DataFrame,
           ctx: pd.DataFrame, fps: float, events: pd.DataFrame, sequences: pd.DataFrame,
           goals: Sequence[tuple[float, str]] = ()) -> pd.DataFrame:
    return pd.DataFrame(columns=SHOT_COLS)


def check(rec, rep, screens) -> dict[str, float]:
    return {}
