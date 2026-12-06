"""The recordings catalogue (recordings.toml at the repo root)."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

CATALOGUE = Path("recordings.toml")


@dataclass
class Team:
    code: str
    name: str
    side: str               # "home" or "away"
    radar_colour: str
    played_by: str
    lineup_defence: str | None
    lineup_attack: str | None


@dataclass
class Recording:
    id: str
    teams: dict[str, Team]  # by radar team, "a" / "b"
    length: str


def _split(name: str) -> tuple[str, str]:
    m = re.fullmatch(r"\s*(\S+)\s*\((.+)\)\s*", name)
    return (m[1], m[2]) if m else (name[:3].upper(), name)


def load(rec_id: str, path: Path = CATALOGUE) -> Recording:
    with path.open("rb") as f:
        entries = tomllib.load(f)["recording"]
    for e in entries:
        if e["id"] != rec_id:
            continue
        teams = {}
        for radar_team, side in e.get("radar_team", {"a": "home", "b": "away"}).items():
            code, name = _split(e[side])
            lineup = e.get("formation", {}).get(side, {})
            teams[radar_team] = Team(code, name, side, e["radar"][side], e["played_by"][side],
                                     lineup.get("defence"), lineup.get("attack"))
        a, b = teams.values()
        if a.code == b.code:            # same club on both sides: tell them apart by side
            for t in teams.values():
                suffix = "M" if t.side == "home" else "V"
                t.code = f"{t.code}-{suffix}"
                t.name = f"{t.name} ({'mandante' if t.side == 'home' else 'visitante'})"
        return Recording(rec_id, teams, e.get("length", ""))
    raise KeyError(f"{rec_id} is not in {path}")
