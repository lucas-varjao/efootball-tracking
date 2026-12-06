"""Game clock and score from the HUD scoreboard, read by OCR on keyframes.

The scoreboard (top left, 1080p) shows the home code, the score, the away code
and the game clock ("29:34"). It is hidden in replays and cut-scenes, and the
game clock runs faster than the recording. Reads are cached in
data/hud/<id>.json.

Contract (used by match_cli/report; do not change the signatures):

- `read(video, refresh)`: one `Read` per keyframe where the scoreboard was
  read at all, in time order.
- `clean(reads)`: only consistent reads: the clock never runs back inside a
  half (it restarts at 45:00 for the second half), scores never drop, an
  isolated read that disagrees with its neighbours is dropped. Every kept read
  has game_s, home and away set.
- `goals(reads)`: one `Goal` per score change of the cleaned reads.
- `game_time(reads, t)`: game seconds at recording times `t`, interpolated
  between consecutive cleaned reads less than MAX_GAP_S apart, NaN elsewhere.
"""

from dataclasses import dataclass

import numpy as np

CACHE_DIR = "data/hud"
MAX_GAP_S = 30.0


@dataclass
class Read:
    t: float                 # recording seconds of the keyframe
    game_s: float | None     # clock in seconds ("29:34" -> 1774.0), None when not read
    home: int | None
    away: int | None


@dataclass
class Goal:
    t: float                 # recording seconds of the first read with the new score
    game_s: float | None
    side: str                # "home" or "away", who scored
    home: int                # score after the goal
    away: int


def read(video: str, refresh: bool = False) -> list[Read]:
    raise NotImplementedError


def clean(reads: list[Read]) -> list[Read]:
    raise NotImplementedError


def goals(reads: list[Read]) -> list[Goal]:
    raise NotImplementedError


def game_time(reads: list[Read], t: np.ndarray) -> np.ndarray:
    raise NotImplementedError
