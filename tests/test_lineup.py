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

from efootball_tracking import lineup, lineup_roles, lineup_video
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
# fSociety x Madrid Chamartin B (online): own fluid formation, attack (33 s) and defence
# (35, its "4-3-3" from the enlarged cell, lineup_video.formation_cells) layouts; the
# opponent without one (44); at half time the opponent's switches between 5-1-2-2 and
# 5-2-3 (795.6, 798.6) and the own defence layout before its label shows (805.6).
FLUID = _load("lineup-fluid.json")
# 2026-12-08_00-19-47: the opponent (FC Barcelona, fluid, back three) on its attack (40 s)
# and defence (42) layouts. Its right centre-back's name plate ("Martín Cáceres") sits on
# the style's row, and its card covers the style's start (".tra-ataque").
BACK_THREE = _load("lineup-back-three.json")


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


def test_style_next_to_a_name_plate():
    for t, tab, formation in ((40.0, "attack", "3-1-3-3"), (42.0, "defence", "5-2-3")):
        s = lineup.parse_screen(BACK_THREE[t], t)
        assert (s.team, s.tab, s.formation, s.style) == ("b", tab, formation, "Contra-ataque")
        assert "Martín Cáceres" in {c.name for c in s.cards}


def test_team_style_only_from_the_catalogue():
    assert [lineup.team_style(r) for r in (
        "Posse de bola", "Contra-ataque rápido", ".tra-ataque", "ue rápido", "e de bola", "Sobreposição",
    )] == ["Posse de bola", "Contra-ataque rápido", "Contra-ataque", "Contra-ataque rápido", "Posse de bola",
           "Sobreposição"]
    # Player names, reads too short to tell and slips are not styles.
    assert [lineup.team_style(r) for r in ("Martín Cáceres", "Jules Koundé", "Ataque", "itra-ataque", "")] == [
        None, None, None, None, None]


def test_team_styles_match_the_catalogue_seed():
    seed = json.loads((Path(__file__).parents[1] / "internal/app/catalog_seed.json").read_text())
    assert {i["name"] for i in seed["items"] if i["kind"] == "team_style"} == set(lineup.TEAM_STYLES)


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
    assert lineup_roles.match_roles(cards, roles) == dict(enumerate(order))
    assert lineup_roles.match_roles(cards[:5], roles) == {}


def test_formation_label_adds_up_to_ten():
    assert lineup.formation_label(" 4-3-3 ") == "4-3-3"
    assert lineup.formation_label("4-2-1-3") == "4-2-1-3"
    assert lineup.formation_label("2-1-3") is None          # part of "4-2-1-3"
    assert lineup.formation_label("Posse de bola") is None


def test_fluid_formation_own_and_not_the_opponent():
    det = lineup.detect(list(FLUID.items()), kickoff=92.35)
    a, b = det.teams["a"], det.teams["b"]
    assert (a.fluid, a.formations) == (True, {"attack": "4-2-1-3", "defence": "4-3-3"})
    assert (b.fluid, b.formations) == (False, {"": "5-2-3"})
    assert all(c.at == {} for c in b.cards)
    # Every own card in both layouts, though the defence one shows on one frame with
    # names cut short ("Ibrahi", "Cubarsí"). Bellingham drops from attacking midfield.
    at = {c.name: c.at for c in a.cards}
    assert len(at) == 11 and all(set(v) == {"attack", "defence"} for v in at.values())
    assert at["Jude Bellingham"]["attack"][1] < at["Jude Bellingham"]["defence"][1] - 100


def test_fluid_screen_without_its_label_is_a_transition():
    # At 805.6 s the own defence layout is fading in: no "Defesa" label yet. It is no
    # change of formation; the opponent's half-time switches (no labels) are.
    det = lineup.detect(list(FLUID.items()), kickoff=92.35)
    assert [(c.t, c.team, c.what, c.value) for c in det.changes if c.what.startswith("formation")] == [
        (795.6, "b", "formation", "5-1-2-2"), (798.6, "b", "formation", "5-2-3")]


def test_opponent_with_layouts_is_fluid():
    det = lineup.detect(list(FSO.items()), kickoff=60.0)
    b = det.teams["b"]
    # One frame per layout, the defence one under a "Formação defensiva" banner.
    assert b.fluid and sum(len(c.at) == 2 for c in b.cards) == 8


def test_two_tabs_with_one_lineup_are_not_fluid():
    # The same screen under both labels: one formation, every card in place.
    att = FLUID[33.0]
    dfc = [Box(b.x0, b.y0, b.x1, b.y1, "Defesa" if b.text == "Ataque" else b.text) for b in att]
    det = lineup.detect([(33.0, att), (34.0, dfc)])
    assert not det.teams["a"].fluid and all(c.at == {} for c in det.teams["a"].cards)


def test_names_pair_across_layouts():
    cards = [lineup.Card("", n, None, 0, 0, 0) for n in ("Ibrahima Konaté", "Pau Cubarsí", "Gerard Martín")]
    others = [lineup.Card("", n, None, i, 0, 0) for i, n in enumerate(("Cubarsí", "Xonaté", "Ibrahi"))]
    pairs = {c.name: o.name for c, o in lineup._pair_by_name(cards, others)}
    assert pairs == {"Ibrahima Konaté": "Ibrahi", "Pau Cubarsí": "Cubarsí"}


VIDEO = Path("data/raw/2026-12-05_22-40-50.mp4")
FLUID_VIDEO = Path("data/raw/2026-12-07_23-17-14.mp4")


@pytest.mark.skipif(not FLUID_VIDEO.exists(), reason="recording not present")
def test_formation_cell_read_again(tmp_path, monkeypatch):
    # The whole-frame OCR misses the defence layout's "4-3-3" at 35 s; the enlarged cell has it.
    monkeypatch.setattr(lineup_video, "CACHE_DIR", tmp_path)
    boxes = [b for b in FLUID[35.0] if (b.x0, b.y0, b.x1, b.y1) != lineup_video.FORMATION_BOX]
    assert lineup.parse_screen(boxes, 35.0).formation is None
    assert lineup_video.formation_cells(str(FLUID_VIDEO), [(35.0, boxes), (33.0, FLUID[33.0])]) == {35.0: "4-3-3"}


@pytest.mark.skipif(not VIDEO.exists(), reason="recording not present")
def test_candidates_find_the_menus():
    times = lineup_video.candidates(str(VIDEO))
    assert {30.0, 37.0, 52.0} <= set(times)
    assert len(times) < 200                  # gameplay is filtered out
