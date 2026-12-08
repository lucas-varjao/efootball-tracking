"""Reading the game's stats screens.

`parse` is checked on the OCR boxes of the AVI x UDI half-time screen (as
RapidOCR returned them, 1080p pixels). The end-to-end test reads the screens
from the recording itself (~45 s, skipped when the video is missing).
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from efootball_tracking import gamestats as gs

# (x0, y0, x1, y1, text) from RapidOCR on the frame at 546 s.
HALF_TIME = [
    (4, 4, 763, 26, 'GPU 75% 49° 30% | VRAM 9.6 | FPS 60'),   # an overlay, ignored
    (1799, 61, 1845, 97, '58'),                              # the screen's countdown
    (504, 182, 829, 234, 'AvispaFukuoka'), (858, 179, 904, 234, '2'),
    (1017, 181, 1058, 233, '0'), (1087, 181, 1390, 233, 'Udinese Calcio'),
    (901, 249, 1018, 284, 'Intervalo'),
    (685, 288, 755, 329, '51%'), (873, 289, 1045, 328, 'Posse de bola'), (1163, 288, 1237, 328, '49%'),
    (703, 332, 736, 368, '6'), (913, 330, 1007, 369, 'Chutes'), (1184, 333, 1214, 367, '0'),
    (696, 584, 743, 620, '69'), (914, 584, 1007, 622, 'Passes'), (1176, 583, 1223, 620, '75'),
    (697, 625, 741, 663, '61'), (874, 626, 1044, 662, 'Passes certos'), (1176, 623, 1225, 664, '62'),
    (707, 797, 733, 828, '0'), (907, 795, 1014, 830, 'Defesas'), (1189, 797, 1209, 827, '1'),
    (754, 835, 948, 875, 'Arsène Wenger'), (973, 837, 1138, 871, 'Paolo Zanetti'),
]


def boxes(rows):
    return [gs.Box(*r) for r in rows]


def test_parse_half_time_screen():
    s = gs.parse(boxes(HALF_TIME), t=546.0)
    assert s is not None
    assert (s.moment, s.home_goals, s.away_goals) == ("half", 2, 0)
    assert s.value(gs.POSSESSION) == (51.0, 49.0)
    assert s.stats == [("Posse de bola", 51, 49), ("Chutes", 6, 0), ("Passes", 69, 75),
                       ("Passes certos", 61, 62), ("Defesas", 0, 1)]
    assert s.teams == ["Avispa Fukuoka", "Udinese Calcio"]     # the glued name is split again
    assert s.coaches == ["Arsène Wenger", "Paolo Zanetti"]


def test_spaced_team_names():
    assert [gs.spaced(n) for n in ("FCBarcelona", "AvispaFukuoka", "FC Barcelona", "Udinese Calcio", "AC Milan")] == [
        "FC Barcelona", "Avispa Fukuoka", "FC Barcelona", "Udinese Calcio", "AC Milan"]


def test_parse_rejects_other_screens():
    no_moment = [r for r in HALF_TIME if r[4] != "Intervalo"]
    no_table = [r for r in HALF_TIME if r[4] != "Posse de bola"]
    assert gs.parse(boxes(no_moment)) is None
    assert gs.parse(boxes(no_table)) is None
    assert gs.parse([]) is None


def test_parse_full_time_marker():
    full = [(*r[:4], "Fim de jogo") if r[4] == "Intervalo" else r for r in HALF_TIME]
    assert gs.parse(boxes(full)).moment == "full"


FIXTURES = Path(__file__).parent / "fixtures"
# Half-time screen of FSO's match on 2026-12-06 22:41 (score 0 x 1): the crop at (400, 150)
# of the frame at 528 s, and the boxes RapidOCR read on the whole frame (it missed the "1").
SCORE_CROP = (400, 150)
MISSED_ONE = [
    (437, 179, 833, 236, 'Faz Neymar... 2015'), (860, 184, 902, 233, '0'), (1084, 176, 1265, 239, 'fSociety'),
    (900, 250, 1017, 285, 'Intervalo'), (873, 290, 1044, 328, 'Posse de bola'),
]


def test_score_read_again_cell_by_cell():
    s = gs.parse(boxes(MISSED_ONE))
    assert (s.moment, s.home_goals, s.away_goals) == ("half", None, None)
    crop = cv2.imread(str(FIXTURES / "stats-half-score-0-1.png"))
    img = np.zeros((1080, 1920, 3), np.uint8)
    x, y = SCORE_CROP
    img[y:y + crop.shape[0], x:x + crop.shape[1]] = crop
    assert gs.score_cells(gs.Reader(), img, boxes(MISSED_ONE)) == (0, 1)


# Half-time screen of 2026-12-08_00-19-47 (564.2 s), possession 59% x 41%: RapidOCR read
# the "59%" as "%6S" on the whole frame. The crop at (640, 270) is the possession row.
POSSESSION_CROP = (640, 270)
GARBLED_59 = [
    (859, 182, 905, 233, '0'), (1016, 181, 1059, 233, '1'), (901, 250, 1018, 284, 'Intervalo'),
    (682, 288, 757, 328, '%6S'), (874, 291, 1044, 325, 'Posse de bola'), (1165, 285, 1235, 329, '41%'),
    (703, 332, 736, 368, '2'), (913, 331, 1008, 369, 'Chutes'), (1184, 334, 1213, 367, '3'),
]


def test_possession_misread_is_dropped():
    s = gs.parse(boxes(GARBLED_59))
    assert s.value(gs.POSSESSION) is None
    assert s.stats == [("Chutes", 2, 3)]
    # A pair that does not add up to 100 is a misread too (the game's always do).
    wrong = [(*r[:4], '39%') if r[4] == '%6S' else r for r in GARBLED_59]
    assert gs.parse(boxes(wrong)).value(gs.POSSESSION) is None
    right = [(*r[:4], '59%') if r[4] == '%6S' else r for r in GARBLED_59]
    assert gs.parse(boxes(right)).value(gs.POSSESSION) == (59, 41)


def _possession_frame(crop):
    img = np.zeros((1080, 1920, 3), np.uint8)
    x, y = POSSESSION_CROP
    img[y:y + crop.shape[0], x:x + crop.shape[1]] = crop
    return img


def test_possession_read_again_cell_by_cell():
    crop = cv2.imread(str(FIXTURES / "stats-half-possession-59-41.png"))
    reader = gs.Reader()
    assert gs.possession_cells(reader, _possession_frame(crop), boxes(GARBLED_59)) == (59, 41)
    # One side unreadable: nothing, rather than 100 minus the other side.
    blank = crop.copy()
    blank[:, :160] = blank[35, 5]       # the panel's navy over the "59%"
    assert gs.possession_cells(reader, _possession_frame(blank), boxes(GARBLED_59)) is None


VIDEO = Path("data/raw/2026-12-05_15-50-45.mp4")


@pytest.mark.skipif(not VIDEO.exists(), reason="recording not present")
def test_reads_both_screens_of_the_full_match():
    screens = gs.pick(gs.find(str(VIDEO)))
    assert [(s.moment, s.home_goals, s.away_goals) for s in screens] == [("half", 2, 0), ("full", 4, 0)]
    half, full = screens
    assert half.value(gs.POSSESSION) == (51, 49)
    assert full.value(gs.POSSESSION) == (53, 47)
    assert len(half.stats) == len(full.stats) == 13
    assert ("Passes", 150, 141) in full.stats


def _screen(moment, t, home, away, n=13):
    return gs.Screen(moment, t, home, away, [(f"s{i}", 0, 0) for i in range(n)])


def test_pick_one_screen_per_moment_the_most_complete():
    screens = [_screen("half", 518, 1, 0, 12), _screen("half", 564, 1, 0, 13), _screen("full", 1000, 2, 0)]
    assert [(s.moment, s.t) for s in gs.pick(screens)] == [("half", 564), ("full", 1000)]


def test_pick_with_extra_time():
    # 2026-12-08_00-19-47: half-time, "Fim de jogo" after 90', extra time's interval, the real full time.
    screens = [_screen("half", 518.2, 0, None, 12), _screen("half", 564.2, 0, 1, 12),
               _screen("full", 920.2, 1, 1), _screen("half", 1160.3, 1, 3), _screen("half", 1164.3, 1, 3),
               _screen("full", 1361.3, 2, 4), _screen("full", 1363.3, 2, 4)]
    assert [(s.moment, s.t, s.home_goals, s.away_goals) for s in gs.pick(screens)] == \
        [("half", 564.2, 0, 1), ("full", 1361.3, 2, 4)]
    assert gs.normal_time_end(screens) == 920.2


def test_pick_without_screens():
    assert gs.pick([]) == []
    assert [s.moment for s in gs.pick([_screen("full", 900, 1, 1)])] == ["full"]


def test_no_extra_time_with_one_full_time_screen():
    screens = [_screen("half", 500, 0, 0), _screen("full", 900, 1, 1), _screen("full", 930, 1, 1)]
    assert gs.normal_time_end(screens) is None
    assert gs.normal_time_end([]) is None


def test_old_cache_is_read_again(tmp_path, monkeypatch):
    monkeypatch.setattr(gs, "CACHE_DIR", tmp_path)
    (tmp_path / "x.json").write_text("[]")
    found = [_screen("full", 920, 1, 1), _screen("full", 1361, 2, 4)]
    monkeypatch.setattr(gs, "find", lambda video: found)
    assert [s.t for s in gs.for_video("raw/x.mp4")] == [920, 1361]
    monkeypatch.setattr(gs, "find", lambda video: pytest.fail("cache not used"))
    assert [(s.t, s.stats[0]) for s in gs.for_video("raw/x.mp4")] == [(920, ("s0", 0, 0)), (1361, ("s0", 0, 0))]
