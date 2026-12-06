"""Dead ball and transitions, per frame, from the tracks.

Dead ball is the time from a stoppage (ball out, foul, offside, goal) until
the restart is taken: kick-offs, throw-ins, corners, free kicks and goal kicks
while they are being set up. Once the restart is played the frame is open play
again. Dead-ball frames are left out of every aggregate of the report.

A transition is the first TRANSITION_S seconds after possession changes hands
in open play: for the team that won the ball ("trans_in") and the team that
lost it ("trans_out").

Contract (used by report/events/tactics; do not change the signature):

- `classify(players, ball, poss, fps)` -> DataFrame with one row per frame of
  `ball` (same order):
  - `frame`
  - `dead` (bool)
  - `since_change_s` (float): seconds since the last possession change in open
    play within the same segment; NaN before the first one. A restart after
    dead ball is not a change.

Inputs are `track.Tracks.players` / `.ball` (radar coordinates, metres) and
the output of `phases.possession` (frame, possession, control).
"""

import pandas as pd

TRANSITION_S = 6.0


def classify(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, fps: float) -> pd.DataFrame:
    raise NotImplementedError
