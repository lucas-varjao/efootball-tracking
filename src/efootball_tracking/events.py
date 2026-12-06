"""Possession sequences and ball events, from the per-frame control of the ball.

`phases.possession` gives, per frame, the team in control (`control`, raw) and
the team in possession (`possession`, with hysteresis). The tracks give who is
nearest the ball. From them:

- a sequence is one team keeping the ball in open play; it starts with a
  recovery, a restart after dead ball, or unknown (segment start), and ends
  with a loss, dead ball or a radar gap (segment end);
- a pass: the ball leaves one player and is next controlled by a teammate
  (`pass`) or by an opponent (`pass_lost`, which also ends the sequence);
- a loss: the carrier loses the ball to an opponent without a pass (tackle);
  every `pass_lost`/`loss` of one team has a `recovery` of the other at the
  same moment;
- `final_third_entry` / `box_entry`: the ball first enters the opponent's
  final third (x >= 70) / penalty area (x >= 88.5, 13.84 <= y <= 54.16) in a
  sequence.

Contract (used by report/store; do not change the signatures):

- `detect(players, ball, poss, dead, ctx, fps)` -> (events, sequences)
  - `players`, `ball`: `track.Tracks` (radar coordinates); `poss`: output of
    `phases.possession`; `dead`: output of `states.classify`; `ctx`: one row per
    frame of `ball` with `frame`, `half` (1/2) and `a_left` (bool: team "a"
    defends the left goal).
  - events columns: frame, t, half, seq (int), team, type, slot (int, the
    player's slot in `players` at that frame; -1 when unknown), to_slot (int,
    receiver of a pass, else -1), x, y, end_x, end_y (float, NaN when not
    applicable). Positions normalized for `team` (attacks toward x = 105).
    Sorted by frame. type is one of TYPES.
  - sequences columns: seq, team, half, frame_start, frame_end, t_start,
    t_end, start_how, end_how, start_x, start_y, end_x, end_y, max_x, passes
    (values as in the `sequences` table of schema.sql).
- `team_metrics(events, sequences, ctx)` -> DataFrame with columns team, half
  (0 = match, 1, 2), phase ("all"), metric, value: one row per team, half and
  name in METRICS.
"""

import pandas as pd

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
}


def detect(players: pd.DataFrame, ball: pd.DataFrame, poss: pd.DataFrame, dead: pd.DataFrame,
           ctx: pd.DataFrame, fps: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    raise NotImplementedError


def team_metrics(events: pd.DataFrame, sequences: pd.DataFrame, ctx: pd.DataFrame) -> pd.DataFrame:
    raise NotImplementedError
