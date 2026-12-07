"""Reading the lineup, Titulares and individual-instructions screens.

The fixture holds RapidOCR boxes (1080p pixels, the overlay line dropped) of
keyframes from the BAR x BAR online match: Titulares (30 s), the opponent's
lineup (37 s), the own lineup with the instructions panel (43, 52, 55 s), two
tight-marking detail pages (46, 51 s) and the own lineup after the team style
was changed (57 s).
"""

import json
from pathlib import Path

import pytest

from efootball_tracking import lineup
from efootball_tracking.gamestats import Box

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict[float, list[Box]]:
    return {f["t"]: [Box(*b) for b in f["boxes"]] for f in json.loads((FIXTURES / name).read_text())}


FRAMES = _load("lineup-bar-online.json")
# AVI x UDI (offline, AI vs AI), written with `efb-match lineup <id> --fixture`: own
# lineup with a club badge ("SPFC") and popups over the cards (6, 11, 14, 41.25 s),
# Titulares (37.25), the defence tab (40.25), the opponent (47.25), own again (52.25).
AVI = _load("lineup-avi-udi.json")
# fSociety (own, away) x "Puxa teu handcap lixo" (online, the opponent gave up in the first
# half): the opponent's Titulares popup over the own lineup (20 s), the own lineup with
# the team selected (22), the own lineup (29), the opponent's lineup on its attack (30)
# and defence (31) layouts, the latter under a "Formação defensiva" banner.
FSO = _load("lineup-fso-forfeit.json")


def test_opponent_lineup():
    s = lineup.parse_screen(FRAMES[37.0], 37.0)
    assert (s.team, s.tab, s.formation, s.style, s.coach) == (
        "b", "", "4-1-3-2", "Contra-ataque rápido", "Antonio Conte")
    by_name = {c.name: c for c in s.cards}
    assert len(s.cards) == 11
    assert (by_name["Raphinha"].position, by_name["Raphinha"].rating) == ("MLE", 102)
    # Aubameyang's position label was not read: the card comes from its name plate.
    assert by_name["P. E. Aubameyang"].position == ""
    assert by_name["Joan García"].position == "GO"


def test_opponent_lineup_with_layouts():
    # The opponent's screen can also show "Ataque" / "Defesa": its coach's name tells it
    # from a transition frame.
    s = lineup.parse_screen(FSO[30.0], 30.0)
    assert (s.team, s.tab, s.coach) == ("b", "attack", "Frank Lampard")
    assert "Puxa teu handcap" in s.panel
    s = lineup.parse_screen(FSO[31.0], 31.0)
    assert (s.team, s.tab, s.formation) == ("b", "defence", "4-1-3-2")
    det = lineup.detect(list(FSO.items()), kickoff=60.0)
    assert det.teams["b"].coach == "Frank Lampard"
    assert det.teams["b"].formations == {"attack": "4-2-1-3", "defence": "4-1-3-2"}


def test_team_name_panels():
    assert "fSociety" in lineup.parse_screen(FSO[22.0], 22.0).panel
    det = lineup.detect(list(FSO.items()), kickoff=60.0)
    assert "fSociety" in det.teams["a"].panel
    assert "FC Barcelona" in lineup.parse_screen(FRAMES[37.0], 37.0).panel


def test_own_lineup_and_layout():
    s = lineup.parse_screen(FRAMES[52.0], 52.0)
    assert (s.team, s.tab, s.formation, s.style) == ("a", "defence", "4-2-1-3", "Posse de bola")
    assert {c.position for c in s.cards} >= {"GO", "ZC", "LD", "VOL", "MLG", "MAT", "SA", "CA"}
    assert lineup.parse_screen(FRAMES[57.0], 57.0).style == "Contra-ataque rápido"


def test_starters_list():
    rows = lineup.parse_starters(FRAMES[30.0])
    assert len(rows) == 11
    assert rows[0] == (1, "Joan García")
    assert (22, "Pau Cubarsí") in rows and (25, "P. E. Aubameyang") in rows
    assert lineup.parse_starters(FRAMES[37.0]) == []


def test_instruction_slots_and_details():
    assert lineup.parse_slots(FRAMES[52.0]) == {
        "attack1": "Defensivo", "attack2": "Defensivo",
        "defence1": "Marcação pressão", "defence2": "Marcação pressão"}
    assert lineup.parse_detail(FRAMES[46.0]) == ("Marcação pressão", "Lamine Yamal")
    assert lineup.parse_detail(FRAMES[51.0]) == ("Marcação pressão", "Raphinha")
    # The panel next to the lineup is not a detail page (a card label sits where the title would).
    assert lineup.parse_detail(FRAMES[43.0]) is None
    assert lineup.parse_detail(FRAMES[55.0]) is None


def test_detect_takes_the_last_settings_before_kickoff():
    det = lineup.detect(list(FRAMES.items()), kickoff=60.0)
    a, b = det.teams["a"], det.teams["b"]
    assert a.style == "Contra-ataque rápido"          # changed at 57 s, just before leaving
    assert b.coach == "Antonio Conte" and len(b.cards) == 11
    numbers = {c.name: c.number for c in a.cards}
    assert numbers["Pau Cubarsí"] == 22 and numbers["Gavi"] == 6
    assert sorted(numbers.values()) == [1, 6, 9, 10, 15, 18, 19, 21, 22, 23, 25]
    assert [(s.slot, s.instruction, s.player) for s in det.slots] == [
        ("attack1", "Defensivo", None), ("attack2", "Defensivo", None),
        ("defence1", "Marcação pressão", "Lamine Yamal"), ("defence2", "Marcação pressão", "Raphinha")]
    assert det.changes == []


def test_detect_reports_changes_after_kickoff():
    det = lineup.detect(list(FRAMES.items()), kickoff=56.0)
    assert det.teams["a"].style == "Posse de bola"
    assert [(c.t, c.team, c.what, c.value) for c in det.changes] == [(57.0, "a", "style", "Contra-ataque rápido")]


def test_badges_and_popups_are_not_cards():
    s = lineup.parse_screen(AVI[6.0], 6.0)
    assert (s.team, s.tab) == ("a", "attack")
    names = {c.name for c in s.cards}
    assert "SPFC" not in names and "Informações básicas" not in names
    # A popup that does read as a name plate is a card of one frame: it loses the vote.
    assert "MAME IP" in {c.name for c in lineup.parse_screen(AVI[14.0], 14.0).cards}


def test_detect_avi_full_lineups():
    det = lineup.detect(list(AVI.items()), kickoff=60.0)
    a, b = det.teams["a"], det.teams["b"]
    assert (a.tab, a.style, a.formations) == ("attack", "Posse de bola", {"attack": "4-2-1-3"})
    names = [c.name for c in a.cards]
    assert len(names) == 11 and not {"MAME IP", "Condição", "Formação ofensiva", "SPFC"} & set(names)
    # The goalkeeper's GO label is read on few frames; it still wins its card.
    assert (a.cards[0].position, a.cards[0].name) == ("GO", "Iker Casillas")
    # "Paol" and "Maldini" plates of one card join; the Titulares list gives the full name.
    assert {"Paolo Maldini", "Alessandro Nesta", "Fabio Cannavaro"} <= set(names)
    numbers = {c.name: c.number for c in a.cards}
    assert numbers["Paolo Maldini"] == 2 and numbers["Lionel Messi"] == 22
    assert numbers["Iker Casillas"] is None           # OCR misses his number on the Titulares list
    assert (b.coach, b.style, b.formations, len(b.cards)) == ("Paolo Zanetti", "Por fora", {"": "3-1-4-2"}, 11)
    assert (b.cards[0].position, b.cards[0].name) == ("GO", "Maduka Okoye")
    assert det.slots == [] and det.changes == []


def test_match_roles_by_shape():
    # A 4-4-2 on the lineup pitch (x across, y up) and the same shape as report roles,
    # numbered in a different order, stretched (the screen is not to scale).
    shape = [(0.5, 0.05), (0.15, 0.3), (0.38, 0.25), (0.62, 0.25), (0.85, 0.3),
             (0.15, 0.55), (0.38, 0.5), (0.62, 0.5), (0.85, 0.55), (0.4, 0.8), (0.6, 0.8)]
    x0, y0, x1, y1 = lineup.PITCH
    cards = [lineup.Card("GO" if i == 0 else "", f"p{i}", None, x0 + x * (x1 - x0), y1 - y * (y1 - y0), 0)
             for i, (x, y) in enumerate(shape)]
    order = [1, 5, 3, 2, 4, 9, 7, 6, 8, 11, 10]            # role of each card
    roles = {r: (5 + shape[i][1] * 80, shape[i][0] * 60) for i, r in enumerate(order)}
    assert lineup.match_roles(cards, roles) == dict(enumerate(order))
    assert lineup.match_roles(cards[:5], roles) == {}


VIDEO = Path("data/raw/2026-12-05_22-40-50.mp4")


@pytest.mark.skipif(not VIDEO.exists(), reason="recording not present")
def test_candidates_find_the_menus():
    times = lineup.candidates(str(VIDEO))
    assert {30.0, 37.0, 52.0} <= set(times)
    assert len(times) < 200                  # gameplay is filtered out
