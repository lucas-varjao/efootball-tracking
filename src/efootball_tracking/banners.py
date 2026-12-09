"""In-play banners: the yellow panel beside the HUD clock that names who goes off
and who comes on in a substitution, and who got a yellow or red card or is being
treated, read by OCR.

Contract (match_cli.py and store.py use these; do not change them):

- `detect(video, rec, det, refresh=False)` -> Found, in time order. `rec`: the
  recording's teams (sides, codes); `det`: the lineup screens (cards with names
  and report roles), None when not read.
- Substitution.role: the report role of player_out (from the lineup cards, or
  an earlier substitution's player_in), which player_in takes over.
"""

from dataclasses import dataclass, field

from .lineup import Detected
from .recordings import Recording

KINDS = ("yellow", "red", "injury", "injury_back")


@dataclass
class Substitution:
    t: float                    # recording time of the banner
    game_s: float | None        # HUD clock then
    team: str | None            # radar team; None when it could not be told
    player_out: str
    player_in: str
    role: int | None = None


@dataclass
class Incident:
    t: float
    game_s: float | None
    kind: str                   # one of KINDS
    team: str | None
    player: str


@dataclass
class Found:
    substitutions: list[Substitution] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)


def detect(video: str, rec: Recording, det: Detected | None, refresh: bool = False) -> Found:
    return Found()
