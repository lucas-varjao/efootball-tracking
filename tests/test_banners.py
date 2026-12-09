"""In-play banners: substitutions and incidents.

`parse` runs on made-up frame reads and on the real reads of a BAR x BAR match
that went to extra time (reads-bar-bar-extra-time.json: t, title, name, score,
mark per decoded frame, crests left out; both clubs are the same there, so
crests are not used). The OCR and the marks run on two real banner crops (the
STRIP region of a frame).
"""

import json
from pathlib import Path

import cv2
import pytest

from efootball_tracking import banners, banners_video
from efootball_tracking.banners_video import Frame
from efootball_tracking.lineup import Card, Detected, TeamLineup

FIXTURES = Path(__file__).parent / "fixtures" / "banners"
CREST_A = [200, 0, 200] * banners_video.CREST_SIZE ** 2      # pink
CREST_B = [255, 255, 255] * banners_video.CREST_SIZE ** 2    # white


def det_of(a: list[str], b: list[str], roles: bool = False) -> Detected:
    def cards(names):
        return [Card("", n, None, 0.0, 0.0, 0.0, role=(i + 1) if roles else None) for i, n in enumerate(names)]
    return Detected({"a": TeamLineup("a", cards=cards(a)), "b": TeamLineup("b", cards=cards(b))}, [], [])


def show(t: float, name: str, mark: str | None, title: str = "Substituições", crest=CREST_A,
         n: int = 3, score: float = 0.97) -> list[Frame]:
    """A name on the banner for n frames at 4 fps."""
    return [Frame(t + k / 4, title, name, score, mark, crest) for k in range(n)]


def sub(t: float, out: str, in_: str, crest=CREST_A) -> list[Frame]:
    """Going off, a blank strip, coming on: about 2 s."""
    return (show(t, out, "off", crest=crest) + [Frame(t + 0.75, "Substituições", "", 0.0, None, crest)]
            + show(t + 1.0, in_, "on", crest=crest))


# --- text -------------------------------------------------------------------------------------

@pytest.mark.parametrize("title,kind", [
    ("Substituições", "sub"), ("Substituiçoes", "sub"), ("Cartão amarelo", "yellow"),
    ("Cartao amarelo", "yellow"), ("Expulso", "red"), ("Em tratamento", "injury"),
    ("Voltou do tratamento", "injury_back"), ("Posse de bola", None), ("Passes conc. (%)", None),
    ("Estrela do primeiro tempo", None), ("Escanteios", None), ("", None), ("Sugisoes", None)])
def test_kind_of(title, kind):
    assert banners_video.kind_of(title) == kind


@pytest.mark.parametrize("a,b,same", [
    ("Kylian Mbappé", "Kylian Mbappe", True), ("Michael Olise", "Michaelolise", True),
    ("Michael Olise", "Michaelo", True), ("Adama Traoré", "Adama  Traoré", True),
    ("Neymar Jr", "Neymar", True), ("Gavi", "Pedri", False), ("Lionel Messi", "Luis Suárez", False),
    ("Diego Forlán", "Biegorunan", False), ("", "Gavi", False)])
def test_same_name(a, b, same):
    assert banners.same_name(a, b) is same


@pytest.mark.parametrize("card,name,same", [
    ("Carles Pr", "Carles Puyol", True), ("ank Lampard", "Frank Lampard", True),
    ("stiano Ronaldo", "Cristiano Ronaldo", True), ("AndrésIniesta", "Andrés Iniesta", True),
    ("Andrés Iniesta", "Andrés Guardado", False), ("Diego Forlán", "Diego Maradona", False),
    ("", "Gavi", False)])
def test_on_card(card, name, same):
    assert banners.on_card(card, name) is same


def test_same_club():
    from efootball_tracking.recordings import Team, distinguish

    def rec(home, away):
        teams = distinguish({"a": Team(home, home, "home", "", "", None, None),
                             "b": Team(away, away, "away", "", "", None, None)})
        return banners.Recording("x", teams, "")
    assert banners.same_club(rec("BAR", "BAR")) and not banners.same_club(rec("BAR", "RMA"))


# --- substitutions and incidents --------------------------------------------------------------

def test_pairs_off_then_on_and_filters_noise():
    frames = (sub(100.0, "Neymar Jr", "Anthony Gordon")
              # a half-read name as the strip fades, a stats banner, an unreadable title
              + [Frame(102.5, "Substituições", "Lais Suaree", 0.56, None, CREST_A),
                 Frame(103.0, "Posse de bola", "51%", 0.99, None, CREST_A),
                 Frame(103.5, "THE PITCH IS OURS", "VAMOS!", 0.9, "off", CREST_A)]
              + sub(104.0, "Jude Bellingham", "Raphinha"))
    found = banners.parse(frames, None)
    assert [(s.t, s.player_out, s.player_in) for s in found.substitutions] == [
        (100.0, "Neymar Jr", "Anthony Gordon"), (104.0, "Jude Bellingham", "Raphinha")]
    assert found.incidents == []


def test_unpaired_names_are_dropped():
    # the name coming on cut by the final whistle, then a lone "on" much later
    frames = show(100.0, "Federico Valverde", "off") + show(300.0, "Dani Olmo", "on") \
        + sub(400.0, "Luis Suárez", "P. E. Aubameyang")
    assert [(s.player_out, s.player_in) for s in banners.parse(frames, None).substitutions] == [
        ("Luis Suárez", "P. E. Aubameyang")]


def test_one_frame_reads_are_the_panel_changing():
    # the arrow of the next name read on the frame where the panel switches
    frames = (sub(100.0, "Frank Lampard", "Dennis Bergkamp") + show(102.5, "Lionel Messi", "on", n=1)
              + show(102.75, "Lionel Messi", "off") + show(103.75, "Michaer Utise", "on", n=1)
              + show(104.0, "James Rodríguez", "on"))
    assert [(s.player_out, s.player_in) for s in banners.parse(frames, None).substitutions] == [
        ("Frank Lampard", "Dennis Bergkamp"), ("Lionel Messi", "James Rodríguez")]


def test_name_read_most_often_wins_and_repeats_merge():
    frames = (show(100.0, "Andrés Iniesta", "off", n=2) + show(100.5, "Andrés Inies", "off", n=1, score=0.9)
              + show(103.0, "Andrés Iniesta", "off", n=2)          # shown again after a blink
              + show(104.0, "Adama Traoré", "on"))
    [s] = banners.parse(frames, None).substitutions
    assert (s.t, s.player_out, s.player_in) == (100.0, "Andrés Iniesta", "Adama Traoré")


def test_incidents():
    frames = (show(10.0, "Pau Cubarsí", None, "Cartão amarelo", n=8)
              + show(13.0, "Gavi", None, "Em tratamento", n=8)
              + show(50.0, "Gavi", None, "Voltou do tratamento", n=8)
              + show(80.0, "Ronald Araújo", "off", "Expulso", n=4)   # the red card's colour reads as "off"
              + show(82.0, "Ronald Araújo", "off", "Expulso", n=4))
    found = banners.parse(frames, det_of(["Pau Cubarsí", "Gavi", "Ronald Araújo"], ["Messi"]))
    assert [(n.t, n.kind, n.team, n.player) for n in found.incidents] == [
        (10.0, "yellow", "a", "Pau Cubarsí"), (13.0, "injury", "a", "Gavi"),
        (50.0, "injury_back", "a", "Gavi"), (80.0, "red", "a", "Ronald Araújo")]
    assert found.substitutions == []


# --- teams and roles --------------------------------------------------------------------------

def test_team_by_lineup_names_and_role_of_a_sub_of_a_sub():
    det = det_of(["Thibaut Courtois", "Neymar Jr", "Gavi"], ["Vítor Baía", "Marcelo", "Gavi"], roles=True)
    frames = (sub(100.0, "Neymar Jr", "Anthony Gordon")
              + sub(500.0, "Marcelo", "Adama Traoré", crest=CREST_B)
              + sub(800.0, "Anthony Gordon", "Raphinha")                 # a sub of a sub
              + sub(900.0, "Gavi", "Pedri"))                             # both teams have a Gavi
    subs = banners.parse(frames, det, same_club=True).substitutions
    assert [(s.team, s.player_out, s.player_in, s.role) for s in subs] == [
        ("a", "Neymar Jr", "Anthony Gordon", 2), ("b", "Marcelo", "Adama Traoré", 2),
        ("a", "Anthony Gordon", "Raphinha", 2), (None, "Gavi", "Pedri", None)]


def test_team_by_crest_when_the_clubs_differ():
    det = det_of(["Neymar Jr", "Gavi"], ["Marcelo", "Gavi"])
    frames = (sub(100.0, "Neymar Jr", "Anthony Gordon") + sub(400.0, "Marcelo", "Adama Traoré", crest=CREST_B)
              + sub(800.0, "Gavi", "Pedri", crest=CREST_B))
    assert [s.team for s in banners.parse(frames, det).substitutions] == ["a", "b", "b"]
    # the same banners when both sides are the same club: the crest says nothing
    assert [s.team for s in banners.parse(frames, det, same_club=True).substitutions] == ["a", "b", None]


def test_team_by_blocks_at_one_stoppage():
    # Forlán and Bellingham are on both lineups; one team's changes come together.
    det = det_of(["Diego Forlán", "Neymar Jr", "Jude Bellingham", "Frenkie de Jong"],
                 ["Diego Forlán", "Jude Bellingham", "Marcelo"])
    frames = (sub(100.0, "Diego Forlán", "Kylian Mbappé") + sub(104.0, "Neymar Jr", "Anthony Gordon")
              + sub(108.0, "Jude Bellingham", "Raphinha") + sub(112.0, "Frenkie de Jong", "Gavi")
              + sub(116.0, "Jude Bellingham", "Dani Olmo") + sub(120.0, "Marcelo", "Adama Traoré")
              + sub(124.0, "Diego Forlán", "David Villa"))
    subs = banners.parse(frames, det, same_club=True).substitutions
    assert [s.team for s in subs] == ["a", "a", "a", "a", "b", "b", "b"]


def test_real_reads_bar_bar_extra_time():
    rows = json.loads((FIXTURES / "reads-bar-bar-extra-time.json").read_text())
    frames = [Frame(t, title, name, score, mark, [0]) for t, title, name, score, mark in rows]
    det = det_of(["Thibaut Courtois", "Gerard Martín", "Pau Cubarsí", "Ibrahima Konaté", "Jules Koundé",
                  "Aurélien Tchouaméni", "Frenkie de Jong", "Jude Bellingham", "Neymar Jr", "Diego Forlán",
                  "Luis Suárez"],
                 ["Vítor Baía", "Martín Cáceres", "Rafael Márquez", "", "Yaya Touré", "Jude Bellingham",
                  "Marcelo", "Dani Carvajal", "Lionel Messi", "Diego Forlán", "Luis Suárez"])
    subs = banners.parse(frames, det, same_club=True).substitutions
    assert [(s.team, s.player_out, s.player_in) for s in subs] == [
        ("a", "Diego Forlán", "Kylian Mbappé"), ("a", "Neymar Jr", "Anthony Gordon"),
        ("a", "Jude Bellingham", "Raphinha"), ("a", "Frenkie de Jong", "Gavi"),
        ("a", "Aurélien Tchouaméni", "Rodrigo"), ("b", "Jude Bellingham", "Dani Olmo"),
        ("b", "Marcelo", "Adama Traoré"), ("b", "Lionel Messi", "Antoine Griezmann"),
        ("b", "Diego Forlán", "David Villa"),
        # Federico Valverde went off as normal time ended; who came on was never shown.
        # Extra time: Suárez is on both lineups and alone at that stoppage.
        (None, "Luis Suárez", "P. E. Aubameyang")]


# --- real crops -------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ocr():
    return banners_video.Ocr()


@pytest.mark.parametrize("name,title,player,mark", [
    ("sub-on-anthony-gordon", "Substituições", "Anthony Gordon", "on"),
    ("red-ronald-araujo", "Expulso", "Ronald Araújo", "off")])
def test_real_banner_crops(ocr, name, title, player, mark):
    img = cv2.imread(str(FIXTURES / f"{name}.png"))
    assert banners_video.title_yellow(img) >= banners_video.MIN_TITLE_YELLOW
    f = ocr.frame(1.0, img)
    assert (f.title, f.name, f.mark) == (title, player, mark)
    assert f.name_score >= banners.MIN_NAME_SCORE
    assert len(f.crest) == 3 * banners_video.CREST_SIZE ** 2


def test_runs():
    assert banners_video.runs([5.0, 1.0, 2.0, 3.5, 20.0, 22.0, 30.0]) == [(1.0, 5.0), (20.0, 22.0), (30.0, 30.0)]
