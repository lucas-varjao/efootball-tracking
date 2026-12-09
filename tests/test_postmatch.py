import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from efootball_tracking import postmatch as pm
from efootball_tracking.gamestats import Box, Screen
from efootball_tracking.postmatch import Rating, Row, Scorer
from efootball_tracking.recordings import Recording, Team

FIXTURES = Path(__file__).parent / "fixtures" / "postmatch"


def _boxes(name: str) -> list[Box]:
    return [Box(*b) for b in json.loads((FIXTURES / name).read_text())["boxes"]]


def _rec(a_side: str = "away") -> Recording:
    b_side = "home" if a_side == "away" else "away"
    return Recording("x", {"a": Team("BAR", "Barcelona", a_side, "cyan", "Lucas", None, None),
                           "b": Team("MDC", "Madrid", b_side, "magenta", "CPU", None, None)}, "")


TITLE = Box(1080, 323, 1302, 347, "Pontuação dos jogadores")


def _row(y: int, number: str, name: str, rating: str, x: int = 0) -> list[Box]:
    return [Box(580 + x, y - 12, 600 + x, y + 12, number), Box(630 + x, y - 12, 800 + x, y + 12, name),
            Box(1030 + x, y - 12, 1062 + x, y + 12, rating)]


@pytest.mark.parametrize("text,want", [("29'", "29'"), ("45+1'", "45+1'"), ("90+2'", "90+2'"),
                                       ("90 + 2’", "90+2'"), ("6", "6'"), ("Pepe", None), ("0'", None)])
def test_minute_marks(text, want):
    assert pm.minute(text) == want


def test_minute_key_orders_stoppage_time_inside_its_half():
    marks = ["46'", "45+2'", "3'", "45'", "90+1'", "45+1'"]
    assert sorted(marks, key=pm.minute_key) == ["3'", "45'", "45+1'", "45+2'", "46'", "90+1'"]


def test_ratings_two_columns_numbers_and_star_text():
    boxes = [TITLE, *_row(376, "1", "Thibaut Courtois", "5.0"), *_row(415, "24", "Raphaël Varane", "6,0"),
             *_row(376, "1", "Thibaut Courtois", "6.0", x=669), *_row(415, "22", "Pau Cubarsí", "7.5", x=669),
             Box(1770, 403, 1800, 427, "★"),
             Box(1500, 880, 1530, 905, "RS"), Box(200, 300, 300, 320, "Próximo")]
    assert pm.parse_ratings(boxes) == [
        Rating("home", 1, "Thibaut Courtois", 5.0, False), Rating("home", 24, "Raphaël Varane", 6.0, False),
        Rating("away", 1, "Thibaut Courtois", 6.0, False), Rating("away", 22, "Pau Cubarsí", 7.5, True)]


def test_ratings_number_and_name_in_one_box_and_missing_number():
    boxes = [TITLE, Box(580, 364, 800, 388, "6 Kylian Mbappé"), Box(1030, 364, 1062, 388, "7.5"),
             Box(630, 403, 800, 427, "Pepe"), Box(1030, 403, 1062, 427, "6.0"),
             Box(573, 832, 800, 856, "100 Michael Olise"), Box(1019, 832, 1050, 856, "5.0")]
    assert pm.parse_ratings(boxes) == [Rating("home", 6, "Kylian Mbappé", 7.5, False),
                                       Rating("home", None, "Pepe", 6.0, False),
                                       Rating("home", 100, "Michael Olise", 5.0, False)]


def test_ratings_title_read_without_spaces():
    title = Box(1080, 323, 1302, 347, "Pontuação dosjogadores")
    assert pm.parse_ratings([title, *_row(376, "12", "Jan Oblak", "6.0")]) == [
        Rating("home", 12, "Jan Oblak", 6.0, False)]


def test_ratings_need_the_title():
    assert pm.parse_ratings(_row(376, "1", "Thibaut Courtois", "5.0")) == []


def test_star_found_by_its_pixels():
    img = np.zeros((1080, 1920, 3), np.uint8)
    star = np.array([[1115, 752], [1122, 768], [1139, 768], [1126, 778], [1131, 794], [1115, 784],
                     [1099, 794], [1104, 778], [1091, 768], [1108, 768]], np.int32)
    cv2.fillPoly(img, [star], (255, 255, 255))
    boxes = [TITLE, *_row(766, "6", "Kylian Mbappé", "7.5"), *_row(805, "7", "Xabi Alonso", "6.0")]
    assert [r.motm for r in pm.parse_ratings(boxes, img)] == [True, False]


def test_ratings_real_screen():
    rows = pm.parse_ratings(_boxes("ratings_2026-12-08_00-01-40.json"))
    home = [r for r in rows if r.team == "home"]
    away = [r for r in rows if r.team == "away"]
    assert len(home) == len(away) == 13
    assert home[0] == Rating("home", 1, "Thibaut Courtois", 5.0, False)
    assert home[10] == Rating("home", 6, "Kylian Mbappé", 7.5, False)     # the star is in the pixels only
    assert away[1] == Rating("away", 22, "Pau Cubarsí", 6.0, False)
    assert away[-1] == Rating("away", 5, "Raphinha", 5.5, False)
    assert all(r.number is not None for r in rows)


def test_rows_side_by_x_and_bottom_first():
    boxes = [Box(207, 810, 300, 833, "Rui Costa"), Box(795, 810, 825, 833, "20'"),
             Box(207, 846, 320, 869, "Paul Scholes"), Box(795, 846, 825, 869, "12'"),
             Box(1095, 774, 1190, 797, "Neymar Jr"), Box(1683, 774, 1713, 797, "45+1'"),
             Box(1095, 846, 1230, 869, "Frank Lampard 18'"),
             Box(560, 905, 820, 930, "CONDADO - PE"), Box(870, 900, 895, 935, "2")]
    assert pm.parse_rows(boxes) == {"home": [Row("Paul Scholes", "12'"), Row("Rui Costa", "20'")],
                                    "away": [Row("Frank Lampard", "18'"), Row("Neymar Jr", "45+1'")]}


def test_rows_name_without_minute_kept():
    assert pm.parse_rows([Box(207, 846, 320, 869, "Lionel Messi")]) == {"home": [Row("Lionel Messi", None)],
                                                                        "away": []}


def test_rows_minute_read_again_from_its_cell():
    class Reader:
        def __init__(self):
            self.cells = []

        def boxes(self, img):
            self.cells.append(img.shape)
            return [Box(20, 20, 60, 50, "6'")]

    reader = Reader()
    band = np.zeros((pm.BAND.h, pm.BAND.w, 3), np.uint8)
    rows = pm.parse_rows([Box(204, 845, 320, 870, "Lionel Messi")], reader, band, pm.BAND.y)
    assert rows["home"] == [Row("Lionel Messi", "6'")]
    assert reader.cells == [(36 * 2 + 40, pm.MINUTE_W * 2 + 40, 3)]


def test_rows_real_summary_and_band():
    # whole-band OCR missed the "6'" on this frame: detect reads it again from its cell (`_minute_cell`)
    assert pm.parse_rows(_boxes("band_2026-12-08_13-09-52_571.json")) == {
        "home": [Row("Lionel Messi", None), Row("Lamine Yamal", "19'")],
        "away": [Row("Diego Forlán", "3'"), Row("Diego Forlán", "16'")]}
    assert pm.parse_rows(_boxes("band_2026-12-08_13-09-52_1018.json")) == {
        "home": [], "away": [Row("Luis Suárez", "90+2'")]}


def test_combine_maps_sides_to_radar_teams_and_orders_scorers():
    goals = [(200.0, "a"), (100.0, "b")]
    bands = [{"away": Row("Neymar Jr", "20'")}, {"home": Row("Pepe", "9'")}]
    got = pm.combine(_rec("away"), [Rating("home", 3, "Pepe", 7.0, True)], goals, bands, [])
    assert got.ratings == [Rating("b", 3, "Pepe", 7.0, True)]
    assert got.scorers == [Scorer("b", 100.0, "9'", "Pepe"), Scorer("a", 200.0, "20'", "Neymar Jr")]


def test_combine_fills_missing_bands_from_the_summary_in_order():
    goals = [(100.0, "b"), (300.0, "b"), (400.0, "a"), (900.0, "b")]
    bands = [{}, {"home": Row("Lamine Yamal", "19'")}, {}, {}]
    half = {"home": [Row("Lionel Messi", "6'"), Row("Lamine Yamal", "19'")], "away": [Row("Forlán", "30'")]}
    got = pm.combine(_rec("away"), [], goals, bands, [(500.0, half)])
    assert got.scorers == [Scorer("b", 100.0, "6'", "Lionel Messi"), Scorer("b", 300.0, "19'", "Lamine Yamal"),
                           Scorer("a", 400.0, "30'", "Forlán")]


def test_combine_skips_a_summary_that_does_not_fit():
    goals = [(100.0, "b"), (300.0, "b"), (600.0, "b")]
    # one row for three goals: the band of the last goal, not a summary
    late = {"home": [Row("Luis Suárez", "90+2'")]}
    assert pm.combine(_rec(), [], goals, [{}, {}, {}], [(700.0, late)]).scorers == []
    # rows that disagree with a band read
    summary = {"home": [Row("Messi", "6'"), Row("Yamal", "19'"), Row("Suárez", "80'")]}
    bands = [{}, {"home": Row("Yamal", "21'")}, {}]
    assert pm.combine(_rec(), [], goals, bands, [(700.0, summary)]).scorers == [Scorer("b", 300.0, "21'", "Yamal")]


def test_combine_capped_summary_fills_the_first_goals():
    goals = [(float(t), "b") for t in range(100, 800, 100)]
    rows = [Row(f"P{i}", f"{10 * i}'") for i in range(1, 6)]
    got = pm.combine(_rec(), [], goals, [{}] * 7, [(900.0, {"home": rows})])
    assert [(s.t, s.minute) for s in got.scorers] == [(100.0, "10'"), (200.0, "20'"), (300.0, "30'"),
                                                      (400.0, "40'"), (500.0, "50'")]


def test_combine_summary_rows_beyond_the_hud_goals_have_no_time():
    goals = [(300.0, "b")]
    summary = {"home": [Row("Messi", "6'"), Row("Yamal", "19'")]}
    got = pm.combine(_rec(), [], goals, [{"home": Row("Yamal", "19'")}], [(500.0, summary)])
    assert got.scorers == [Scorer("b", None, "6'", "Messi"), Scorer("b", 300.0, "19'", "Yamal")]


def test_screen_starts_one_per_shown_screen():
    reads = [Screen("half", t, 1, 0) for t in (480.0, 481.0, 516.0)] + \
            [Screen("full", t, 1, 0) for t in (920.0, 921.0, 1361.0, 1362.0)] + [Screen("half", 1160.0, 1, 0)]
    assert pm._screen_starts(reads) == [480.0, 920.0, 1160.0, 1361.0]


def test_detect_uses_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "CACHE_DIR", tmp_path)
    (tmp_path / "m.json").write_text(json.dumps({
        "version": pm.CACHE_VERSION,
        "ratings": {"1000.00": {"t": 1002.0, "rows": [{"team": "home", "number": 9, "name": "Villa", "rating": 7.5,
                                                       "motm": True}]}},
        "bands": {"300.00": {"home": ["Villa", "29'"]}},
        "summaries": {"500.00": {}, "1000.00": {"home": [["Villa", "29'"]]}}}))
    monkeypatch.setattr(pm, "Reader", lambda: pytest.fail("nothing should be read"))
    screens = [Screen("half", 500.0, 1, 0), Screen("full", 1000.0, 1, 0)]
    got = pm.detect("data/raw/m.mp4", _rec("away"), screens, [(300.0, "b")])
    assert got.ratings == [Rating("b", 9, "Villa", 7.5, True)]
    assert got.scorers == [Scorer("b", 300.0, "29'", "Villa")]
