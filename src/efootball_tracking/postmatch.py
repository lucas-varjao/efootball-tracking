"""Screens around the final whistle and after goals: the "Pontuação dos
jogadores" ratings screen that follows the full-time stats, and the scorer and
minute the game shows a few seconds after each goal, read by OCR.

Contract (match_cli.py and store.py use these; do not change them):

- `detect(video, rec, screens, goals, refresh=False)` -> Found. `screens`: every
  stats screen found (gamestats.for_video); `goals`: (recording time, radar
  team) of each HUD goal, at the moment the ball went in (match_checks.goal_moment).
- Scorer.t: the goal's recording time from `goals` (None when it could not be
  matched); scorers in time order.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from .gamestats import Screen
from .recordings import Recording


@dataclass
class Rating:
    team: str                   # radar team
    number: int | None
    name: str
    rating: float
    motm: bool


@dataclass
class Scorer:
    team: str
    t: float | None
    minute: str                 # as shown: "29'", "45+1'"
    scorer: str


@dataclass
class Found:
    ratings: list[Rating] = field(default_factory=list)     # per team in screen order
    scorers: list[Scorer] = field(default_factory=list)


def detect(video: str, rec: Recording, screens: Sequence[Screen], goals: Sequence[tuple[float, str]],
           refresh: bool = False) -> Found:
    return Found()
