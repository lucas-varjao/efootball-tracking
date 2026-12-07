"""Card identity (cards.py) on lineup-screen crops of real recordings.

Each fixture is a 260x200 piece of a 1080p frame with the card's OCR position
at its centre, so `locate` gets it as a frame and (130, 100) as the position.
"""

import sqlite3
from pathlib import Path

import cv2
import pytest

from efootball_tracking import cards, store

FIX = Path(__file__).parent / "fixtures" / "cards"
CENTRE = (130, 100)


def crop(name: str, dx: float = 0) -> cv2.typing.MatLike:
    frame = cv2.imread(str(FIX / f"{name}.png"))
    found = cards.locate(frame, CENTRE[0] + dx, CENTRE[1])
    assert found is not None, name
    assert found.shape == (cards.H, cards.W, 3)
    return found


def sig(name: str):
    return cards.signature(crop(name))


SAME = [
    ("messi-gold-a", "messi-gold-b"),         # the same card on the opponent's team
    ("garcia-a", "garcia-b"),
    ("campbell-a", "campbell-covered"),       # another card over a corner
    ("casillas-a", "casillas-selected"),      # drawn larger while selected
]
OTHER = [
    ("messi-gold-a", "messi-blue-b"),         # another Messi card
    ("garcia-a", "cubarsi-b"),                # another player on the same background
    ("campbell-a", "nesta-a"),                # same background, other player
]


@pytest.mark.parametrize(("a", "b"), SAME)
def test_same_card_is_close(a, b):
    assert cards.distance(sig(a), sig(b)) < cards.MATCH
    assert cards.distance(sig(b), sig(a)) < cards.MATCH


@pytest.mark.parametrize(("a", "b"), OTHER)
def test_other_cards_are_far(a, b):
    assert cards.distance(sig(a), sig(b)) > 2 * cards.MATCH


def test_locate_tolerates_a_cut_name_plate():
    # Nesta's plate was half covered: OCR placed the card 44 px to the left.
    assert cards.distance(cards.signature(crop("nesta-a", -44)), sig("nesta-a")) == 0


def test_locate_rejects_a_covered_card():
    assert cards.locate(cv2.imread(str(FIX / "popup.png")), *CENTRE) is None


def seen(team: str, idx: int, name: str, fixture: str) -> cards.Seen:
    return cards.Seen(team, idx, name, [sig(fixture)], crop(fixture))


def test_assign_registry(tmp_path):
    con = store.connect(tmp_path / "efb.sqlite")
    m1 = {("a", 1): seen("a", 1, "Lionel Messi", "messi-gold-a"), ("a", 2): seen("a", 2, "Joan García", "garcia-a")}
    m2 = {("a", 1): seen("a", 1, "Joan García", "garcia-b"), ("a", 2): seen("a", 2, "Pau Cubarsí", "cubarsi-b"),
          ("b", 1): seen("b", 1, "el Messi", "messi-gold-b"), ("b", 2): seen("b", 2, "Lionel Messi", "messi-blue-b")}
    with con:
        ids1 = cards.assign(con, "m1", m1, {("a", 1): "m1/card-a-01.png"})
        ids2 = cards.assign(con, "m2", m2, {})
    messi, garcia = ids1[("a", 1)][0], ids1[("a", 2)][0]
    assert ids1[("a", 1)][1] is None and ids1[("a", 2)][1] is None        # new cards
    assert ids2[("b", 1)][0] == messi and ids2[("a", 1)][0] == garcia
    assert ids2[("b", 1)][1] < cards.MATCH
    assert len({ids2[("a", 2)][0], ids2[("b", 2)][0], messi, garcia}) == 4
    assert con.execute("SELECT name, image FROM cards WHERE id = ?", (messi,)).fetchone() == (
        "Lionel Messi", "m1/card-a-01.png")
    # A match processed again finds its own cards and adds no signatures.
    before = con.execute("SELECT count(*) FROM card_signatures").fetchone()[0]
    with con:
        again = cards.assign(con, "m2", m2, {})
    assert {k: v[0] for k, v in again.items()} == {k: v[0] for k, v in ids2.items()}
    assert all(d is not None and d < cards.MATCH for _, d in again.values())
    assert con.execute("SELECT count(*) FROM card_signatures").fetchone()[0] == before == 6


def test_check_reports_merges_and_splits():
    con = sqlite3.connect(":memory:")
    con.executescript(store.SCHEMA)
    con.execute("INSERT INTO cards (id, name) VALUES (1, 'x'), (2, 'y')")
    for mid, card in (("m1", 1), ("m2", 2), ("m3", 1)):
        con.execute("INSERT INTO matches VALUES (?, 60, 900, 450, 5, '')", (mid,))
        con.execute("INSERT INTO teams VALUES (?, 'a', 'home', 'A', 'A', '', '', NULL, NULL)", (mid,))
        con.execute("INSERT INTO lineups VALUES (?, 'a', NULL, NULL, NULL, '', NULL, NULL, NULL)", (mid,))
        con.execute("INSERT INTO lineup_players VALUES (?, 'a', 1, 'CA', 'P', NULL, NULL, 0.5, 0.5, NULL, NULL)", (mid,))
        con.execute("INSERT INTO lineup_cards VALUES (?, 'a', 1, ?, NULL)", (mid, card))
    truth = {"m1": {"teams": {"a": [{"idx": 1, "card": "P"}]}}, "m2": {"teams": {"a": [{"idx": 1, "card": "P"}]}},
             "m3": {"teams": {"a": [{"idx": 1, "card": "Q"}]}}, "m4": {"teams": {"a": [{"idx": 1, "card": "Q"}]}}}
    merges, splits, found = cards.check(con, truth)
    assert merges == ["card 1: ['P', 'Q']"]
    assert splits == ["P: cards [1, 2]"]
    assert found == 3
