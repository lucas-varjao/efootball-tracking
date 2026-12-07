"""Metadata of a recording that recordings.toml does not list, read from the
recording itself, and the corrections typed in the dashboard.

Radar team "a" is always the user's (the selection ring). What has to be found:
- whether "a" was home or away: the team names on the lineup screens (own and
  opponent's) against the stats screen's ([home, away]), else the opponent's
  coach against the coaches under the stats table;
- the teams' names: beside the score on the stats screen (home left);
- their codes: the scoreboard of the HUD during play (home left), voted over
  a few frames.
What cannot be read is assumed and listed in `Found.notes`, so the dashboard
can ask for a check.
"""

import difflib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import gamestats as gs
from . import lineup, recordings
from .recordings import Recording, Team

# Scoreboard of the HUD (1080p): the home code left of the score, the away code right of it.
HUD = {"home": (100, 55, 270, 100), "away": (320, 55, 490, 100)}
CODE = re.compile(r"[A-Z]{2,3}")      # custom teams can have two letters ("SP")
HUD_FRAMES = 9
NAME_RATIO = 0.85                       # difflib ratio for a lineup panel text to name a team
OWN = "Lucas"
OPPONENT = "adversário"
# Club-type words that do not make a code ("FC Barcelona" -> BAR).
PREFIXES = {"fc", "cf", "ac", "as", "sc", "ss", "sv", "afc", "cd", "ud", "sd", "rc", "fk", "sk", "if", "bk"}


@dataclass
class Found:
    recording: Recording
    notes: list[str] = field(default_factory=list)   # what was assumed, in Portuguese (shown in the app)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]+", " ", s.lower()).strip()


def code_of(name: str) -> str:
    """A three-letter code from a club name, when the HUD gave none."""
    words = [w for w in _fold(name).split() if w not in PREFIXES] or _fold(name).split() or ["tim"]
    return words[0][:3].upper()


def hud_times(kickoff: float | None, end: float) -> list[float]:
    start = (kickoff or 0.0) + 30.0
    if end - start < 60:
        return []
    return [float(t) for t in np.linspace(start, end - 30.0, HUD_FRAMES)]


def hud_codes(boxes_per_frame: list[list[gs.Box]]) -> dict[str, str]:
    """{"home": code, "away": code}, each the most frequent read (replays and
    cut-scenes hide the scoreboard, so single frames are not trusted)."""
    votes: dict[str, Counter] = {"home": Counter(), "away": Counter()}
    for boxes in boxes_per_frame:
        for side, (x0, y0, x1, y1) in HUD.items():
            for b in boxes:
                text = b.text.strip()
                if x0 <= b.cx <= x1 and y0 <= b.cy <= y1 and CODE.fullmatch(text):
                    votes[side][text] += 1
    return {side: c.most_common(1)[0][0] for side, c in votes.items() if c and c.most_common(1)[0][1] >= 2}


def _squash(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _is_name(text: str, name: str) -> bool:
    """A lineup panel text that reads `name` (OCR drops spaces, wraps long names, mistakes O for 0)."""
    t, n = _squash(text), _squash(name)
    return len(t) >= 4 and (n.startswith(t) or difflib.SequenceMatcher(None, t, n).ratio() >= NAME_RATIO)


def _side_of(panel: list[str], names: list[str]) -> str | None:
    """The side ([home, away] names) that the panel texts name, when exactly one."""
    sides = {s for p in panel for s, n in zip(("home", "away"), names, strict=True) if _is_name(p, n)}
    return sides.pop() if len(sides) == 1 else None


def own_side(screens: list[gs.Screen], det: lineup.Detected | None) -> str | None:
    """"home" or "away" for radar team "a"; None when unknown. The team names on the
    lineup screens against the stats screen's, else the opponent's coach against
    the coaches under the stats table (they can be the same coach)."""
    names = next((s.teams for s in screens if len(s.teams) == 2), [])
    if names and det:
        found = set()
        if (own := det.teams.get("a")) and (s := _side_of(own.panel, names)):
            found.add(s)
        if (opp := det.teams.get("b")) and (s := _side_of(opp.panel, names)):
            found.add("away" if s == "home" else "home")
        if len(found) == 1:
            return found.pop()
    coaches = next((s.coaches for s in screens if len(s.coaches) == 2), [])
    opp = det.teams.get("b") if det else None
    if not coaches or not opp or not opp.coach:
        return None
    home, away = (_fold(c) for c in coaches)
    theirs = _fold(opp.coach)
    if theirs == home != away:
        return "away"
    if theirs == away != home:
        return "home"
    return None


def radar_hex(lab: list[float]) -> str:
    bgr = cv2.cvtColor(np.array(lab, np.float32).reshape(1, 1, 3), cv2.COLOR_Lab2BGR).reshape(3)
    b, g, r = (round(float(np.clip(v, 0, 1)) * 255) for v in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


def infer(rec_id: str, screens: list[gs.Screen], det: lineup.Detected | None,
          codes: dict[str, str], colours: dict[str, str]) -> Found:
    """The recording's teams from what its screens showed (see the module doc)."""
    notes = []
    side = own_side(screens, det)
    if side is None:
        side = "home"
        notes.append("Não deu para saber se você foi mandante ou visitante: considerei mandante.")
    names = next((s.teams for s in screens if len(s.teams) == 2), [])
    if not names:
        notes.append("Sem tela de estatísticas com os nomes dos times.")
    teams = {}
    for k, s in (("a", side), ("b", "away" if side == "home" else "home")):
        name = names[0 if s == "home" else 1] if names else ""
        code = codes.get(s) or (code_of(name) if name else "")
        name = name or code or ("Meu time" if k == "a" else "Adversário")
        code = code or ("EU" if k == "a" else "ADV")
        t = det.teams.get(k) if det else None
        formations = t.formations if t else {}
        teams[k] = Team(code, name, s, colours.get(k, ""), OWN if k == "a" else OPPONENT,
                        formations.get("defence") or formations.get(""),
                        formations.get("attack") or formations.get(""))
    if len(codes) < 2:
        notes.append("Placar do HUD não lido: códigos dos times tirados dos nomes.")
    return Found(Recording(rec_id, recordings.distinguish(teams), ""), notes)


def apply(rec: Recording, overrides: dict) -> Recording:
    """Corrections from the dashboard: {"own_side": "home"|"away", "home": {"code", "name"},
    "away": {...}, "opponent": "who played the other side"}; empty values keep what was found."""
    a, b = rec.teams["a"], rec.teams["b"]
    if overrides.get("own_side") in ("home", "away") and overrides["own_side"] != a.side:
        # Names and codes were read per side (home left, away right): they stay with the side.
        a.side, b.side = b.side, a.side
        (a.code, a.name), (b.code, b.name) = (b.code, b.name), (a.code, a.name)
    for t in rec.teams.values():
        fix = overrides.get(t.side) or {}
        t.code = (fix.get("code") or t.code).strip()
        t.name = (fix.get("name") or t.name).strip()
    if overrides.get("opponent"):
        rec.teams["b"].played_by = overrides["opponent"]
    rec.teams = recordings.distinguish(rec.teams)
    return rec


def load_overrides(path: str | None) -> dict:
    return json.loads(Path(path).read_text()) if path else {}
