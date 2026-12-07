"""Metadata of a recording read from the recording itself (no recordings.toml entry)."""

import json
from pathlib import Path

import cv2
import numpy as np

from efootball_tracking import gamestats as gs
from efootball_tracking import lineup, meta

FIXTURES = Path(__file__).parent / "fixtures"


def _detected(name: str) -> lineup.Detected:
    frames = [(f["t"], [gs.Box(*b) for b in f["boxes"]]) for f in json.loads((FIXTURES / name).read_text())]
    return lineup.detect(frames, kickoff=60.0)


AVI = _detected("lineup-avi-udi.json")       # opponent: Udinese, coach Paolo Zanetti
STATS = gs.Screen("half", 546.0, 2, 0, [], ["Arsène Wenger", "Paolo Zanetti"], ["Avispa Fukuoka", "Udinese Calcio"])
# Scoreboard boxes as RapidOCR read them on a gameplay frame (x0, y0, x1, y1, text).
HUD_FRAME = [gs.Box(131, 77, 195, 100, "AVI"), gs.Box(345, 75, 412, 98, "UDI"), gs.Box(212, 67, 322, 95, "00"),
             gs.Box(459, 74, 548, 97, "4:47")]


def test_own_side_from_the_opponents_coach():
    assert meta.own_side([STATS], AVI) == "home"       # Zanetti coached the away side
    swapped = gs.Screen("full", 970.0, 0, 4, [], ["Paolo Zanetti", "Arsène Wenger"], [])
    assert meta.own_side([swapped], AVI) == "away"
    assert meta.own_side([], AVI) is None
    same = gs.Screen("full", 970.0, 0, 4, [], ["Paolo Zanetti", "Paolo Zanetti"], [])
    assert meta.own_side([same], AVI) is None


FSO = _detected("lineup-fso-forfeit.json")    # own fSociety (Wenger), opponent coached by Lampard
FORFEIT = gs.Screen("full", 428.8, 0, 3, [], ["Frank Lampard", "Arsène Wenger"], ["Puxa teu handcap lixo", "f Society"])


def test_own_side_from_the_team_names():
    assert meta.own_side([FORFEIT], FSO) == "away"
    # The same coach on both sides (the coaches cannot tell): the names still do.
    same_coach = gs.Screen("half", 566.0, 2, 3, [], ["Arsène Wenger", "Arsène Wenger"], ["CONDADO - PE", "f Society"])
    assert meta.own_side([same_coach], FSO) == "away"
    # Only the opponent's screen seen: its (wrapped) name gives the other side.
    opp_only = lineup.Detected({"b": FSO.teams["b"]}, [], [])
    assert meta.own_side([FORFEIT], opp_only) == "away"
    # The same name on both sides: back to the coaches.
    twins = gs.Screen("half", 556.0, 3, 1, [], ["Arsène Wenger", "Paolo Zanetti"], ["FC Barcelona", "FC Barcelona"])
    assert meta.own_side([twins], AVI) == "home"


def test_hud_codes_need_two_reads():
    replay = [gs.Box(264, 89, 359, 110, "Replay")]
    assert meta.hud_codes([HUD_FRAME, replay, HUD_FRAME]) == {"home": "AVI", "away": "UDI"}
    assert meta.hud_codes([HUD_FRAME, replay]) == {}
    two = [gs.Box(150, 77, 190, 100, "SP"), gs.Box(345, 75, 412, 98, "FSO")]
    assert meta.hud_codes([two, two]) == {"home": "SP", "away": "FSO"}


def test_code_from_a_club_name():
    assert [meta.code_of(n) for n in ("FC Barcelona", "Udinese Calcio", "Avispa Fukuoka", "AC Milan")] == [
        "BAR", "UDI", "AVI", "MIL"]


def test_infer_teams():
    found = meta.infer("x", [STATS], AVI, {"home": "AVI", "away": "UDI"}, {"a": "#112233"})
    a, b = found.recording.teams["a"], found.recording.teams["b"]
    assert (a.code, a.name, a.side, a.played_by, a.radar_colour) == (
        "AVI", "Avispa Fukuoka", "home", meta.OWN, "#112233")
    assert (b.code, b.name, b.side, b.played_by) == ("UDI", "Udinese Calcio", "away", meta.OPPONENT)
    assert (a.lineup_attack, b.lineup_defence) == ("4-2-1-3", "3-1-4-2")
    assert found.notes == []


def test_infer_with_nothing_read_says_what_it_assumed():
    found = meta.infer("x", [], None, {}, {})
    a, b = found.recording.teams["a"], found.recording.teams["b"]
    assert (a.code, a.name, a.side, b.code, b.side) == ("EU", "Meu time", "home", "ADV", "away")
    assert len(found.notes) == 3


def test_same_club_both_sides():
    stats = gs.Screen("half", 556.0, 3, 1, [], ["Arsène Wenger", "Paolo Zanetti"], ["FC Barcelona", "FC Barcelona"])
    teams = meta.infer("x", [stats], AVI, {"home": "BAR", "away": "BAR"}, {}).recording.teams
    assert (teams["a"].code, teams["a"].name) == ("BAR-M", "FC Barcelona (mandante)")
    assert (teams["b"].code, teams["b"].name) == ("BAR-V", "FC Barcelona (visitante)")


def test_corrections_from_the_dashboard():
    rec = meta.infer("x", [STATS], AVI, {"home": "AVI", "away": "UDI"}, {}).recording
    rec = meta.apply(rec, {"own_side": "away", "away": {"name": "Avispa"}, "opponent": "CPU"})
    a, b = rec.teams["a"], rec.teams["b"]
    # Names and codes were read per side: they follow the side, the correction on top.
    assert (a.side, a.code, a.name) == ("away", "UDI", "Avispa")
    assert (b.side, b.code, b.name, b.played_by) == ("home", "AVI", "Avispa Fukuoka", "CPU")
    assert meta.apply(rec, {}).teams["a"].name == "Avispa"       # empty corrections keep everything


def test_radar_hex():
    red = cv2.cvtColor(np.array([[[0, 0, 1.0]]], np.float32), cv2.COLOR_BGR2Lab).reshape(3).tolist()
    assert meta.radar_hex(red) == "#ff0000"
