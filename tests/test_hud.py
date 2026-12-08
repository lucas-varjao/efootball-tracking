"""The HUD scoreboard: game clock and score on the keyframes.

`parse` and the score cells are checked on OCR tokens / pixels of real keyframes
(hud-tokens.json: the strip's tokens as `Ocr.tokens` returned them, full-frame
pixels). `clean`, `goals` and `game_time` run on the raw reads of two whole
matches (hud-reads.json: AVI x UDI offline, BAR x BAR online; their stats
screens say 2-0 at half time and 4-0 at full time, and 3-1 and 8-3) and on
small made-up sequences. The end-to-end test reads the recording itself
(~40 s, skipped when the video is missing).
"""

import json
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from efootball_tracking import hud
from efootball_tracking.hud import Goal, Read, Token

FIXTURES = Path(__file__).parent / "fixtures"
FRAMES = {f["name"]: f for f in json.loads((FIXTURES / "hud-tokens.json").read_text())}
MATCHES = {k: [Read(*r) for r in v] for k, v in json.loads((FIXTURES / "hud-reads.json").read_text()).items()}
# name -> (half-time score, half-time stats screen at s, full-time score, goals)
SCREENS = {"avi-udi": ((2, 0), 545.95, (4, 0), 4), "bar-online": ((3, 1), 555.9, (8, 3), 11)}


def tok(text, x0=0.0, x1=50.0, y0=70.0, y1=108.0, score=1.0, words=None):
    return Token(text, score, x0, y0, x1, y1, words or [])


# --- parse -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(FRAMES))
def test_parse_real_keyframes(name):
    frame = FRAMES[name]
    assert list(hud.parse([Token(*t) for t in frame["tokens"]])) == frame["expect"]


def test_parse_known_values():
    expect = {n: f["expect"] for n, f in FRAMES.items()}
    assert expect["offline 4-0 late"] == [83 * 60 + 30, 4, 0]
    assert expect["online 0-1"] == [5 * 60 + 7, 0, 1]
    assert expect["offline replay"] == [None, None, None]
    assert expect["online folded board"] == [66 * 60 + 49, None, None]   # clock only: no score on this keyframe


@pytest.mark.parametrize("text, seconds", [("43:19", 2599), ("07.02", 422), ("4 3 : 1 9", 2599), ("105:30", 6330),
                                           ("5;07", 307), ("0:36", 36)])
def test_parse_clock_text(text, seconds):
    assert hud.parse([tok(text, 450, 560)])[0] == seconds


@pytest.mark.parametrize("text", ["43:75", "200:10", "AVI", "1930", "10", "43:19x"])
def test_parse_rejects_what_is_not_a_clock(text):
    assert hud.parse([tok(text, 450, 560)]) == (None, None, None)


def test_parse_ignores_an_unsure_clock():
    assert hud.parse([tok("43:19", 450, 560, score=0.3)])[0] is None


def test_parse_splits_a_score_read_as_one_box():
    tokens = [tok("AVI", 125, 190), tok("10", 213, 310), tok("UDI", 343, 410), tok("43:19", 450, 560)]
    assert hud.parse(tokens) == (2599.0, 1, 0)


def test_parse_needs_both_digits():
    tokens = [tok("AVI", 125, 190), tok("5", 213, 250), tok("UDI", 343, 410), tok("43:19", 450, 560)]
    assert hud.parse(tokens) == (2599.0, None, None)


def test_parse_score_belongs_to_the_scoreboard_row():
    # A number elsewhere (above the board, or right of the clock) is not the score.
    tokens = [tok("UDI", 343, 410), tok("43:19", 450, 560), tok("22", 213, 310, y0=10, y1=40),
              tok("33", 600, 650), tok("AVI", 125, 190)]
    assert hud.parse(tokens) == (2599.0, None, None)


# --- score cells -----------------------------------------------------------------------------

def strip_with_cells(left=210, digits=((0, 1), (1, 2))):
    """A made-up strip: navy board, two yellow cells with a dark rule between them and a dark
    digit block in each (the digit's position differs, as "1" and "0" do)."""
    img = np.zeros((80, 720, 3), np.uint8)
    img[:] = (60, 20, 10)
    img[10:64, left:left + 104] = (0, 220, 225)                     # BGR yellow
    img[10:64, left + 51:left + 53] = (60, 20, 10)                  # the rule
    for k, (dx, w) in enumerate(((10, 24), (15, 12))):
        x = left + 52 * k + dx
        img[22:52, x:x + w] = (60, 20, 10)
    return img


def test_score_cells_split_the_yellow_extent_in_half():
    cells = hud.score_cells(strip_with_cells(), left=197, right=320, y0=14, y1=60)
    assert cells == [(210, 262), (262, 314)]


def test_score_cells_ignore_yellow_left_of_the_bound():
    img = strip_with_cells()
    img[18:56, 180:192] = (0, 220, 225)                             # a yellow letter of the home code
    assert hud.score_cells(img, left=197, right=320, y0=14, y1=60) == [(210, 262), (262, 314)]


def test_score_cells_need_a_plausible_width():
    img = strip_with_cells()
    assert hud.score_cells(img, left=197, right=230, y0=14, y1=60) == []        # one cell's worth
    assert hud.score_cells(np.zeros((80, 720, 3), np.uint8), 197, 320, 14, 60) == []


def test_glyph_box_is_the_tight_box_of_the_dark_digit():
    img = strip_with_cells()
    assert hud.glyph_box(img, 210, 262, 8, 66) == (220, 22, 244, 52)
    assert hud.glyph_box(img, 262, 314, 8, 66) == (277, 22, 289, 52)
    img[10:64, 210:262] = (0, 220, 225)                                          # an empty cell
    assert hud.glyph_box(img, 210, 262, 8, 66) is None


# --- clean -----------------------------------------------------------------------------------

def run(t0, g0, n, rate=9.0, home=0, away=0, step=1.0):
    return [Read(t0 + i * step, g0 + i * step * rate, home, away) for i in range(n)]


def test_clean_drops_a_misread_clock():
    reads = run(0, 600, 60)
    reads[30] = Read(30, 5000.0, 0, 0)        # a digit misread: far ahead
    reads[40] = Read(40, 100.0, 0, 0)         # ...and far behind
    out = hud.clean(reads)
    assert [r.t for r in out] == [r.t for i, r in enumerate(reads) if i not in (30, 40)]


def test_clean_keeps_the_clock_stopped_during_replays():
    reads = run(0, 600, 20) + run(20, 771, 15, rate=0.0) + run(35, 771, 20)
    assert len(hud.clean(reads)) == len(reads)


def test_clean_second_half_restarts_at_45_after_stoppage_time():
    first = run(0, 2500, 60)                              # 41:40 ... 50:31 of game clock: stoppage past 45:00
    first = [r for r in first if r.game_s <= 2830]        # the half ended at 47:10
    start = first[-1].t + 70                              # the half-time screen, 70 s of recording
    second = run(start, 2700, 50)
    out = hud.clean(first + second)
    assert len(out) == len(first) + len(second)
    assert [r.t for r in out] == [r.t for r in first + second]
    drops = [(a.game_s, b.game_s) for a, b in pairwise(out) if b.game_s < a.game_s]
    assert drops == [(first[-1].game_s, 2700.0)]


def test_clean_extra_time_restarts_at_90_and_105():
    first = run(0, 2500, 40)                              # 41:40 -> 47:31
    second = run(110, 2700, 340)                          # 45:00 -> 95:51: stoppage past 90:00
    et1 = run(500, 5400, 110)                             # 90:00 -> 106:21
    et2 = run(660, 6300, 100)                             # 105:00 -> 119:51
    reads = first + second + et1 + et2
    out = hud.clean(reads)
    assert [r.t for r in out] == [r.t for r in reads]
    drops = [b.game_s for a, b in pairwise(out) if b.game_s < a.game_s]
    assert drops == [2700.0, 5400.0, 6300.0]


def test_clean_drops_a_lone_restart_read_in_the_second_half():
    reads = run(0, 2700, 40) + run(40, 3060, 30)
    reads[50] = Read(reads[50].t, 2700.0, 0, 0)           # "45:00" read on a late keyframe
    out = hud.clean(reads)
    assert reads[50].t not in [r.t for r in out]
    assert len(out) == len(reads) - 1


def test_clean_handles_stoppage_time_after_90():
    reads = run(0, 5300, 60)                              # 88:20 -> 97:11
    assert len(hud.clean(reads)) == 60


def test_clean_drops_an_isolated_score_misread_and_never_lets_the_score_drop():
    reads = run(0, 100, 40)
    for r in reads[20:]:
        r.home = 1
    reads[10].home, reads[10].away = 3, 0                 # a lone misread
    reads[30].home = 0                                    # a lone "drop"
    out = hud.clean(reads)
    assert len(out) == len(reads)
    scores = [(r.home, r.away) for r in out]
    assert scores == [(0, 0)] * 20 + [(1, 0)] * 20
    assert all(a <= b for a, b in pairwise(scores))


def test_clean_gives_folded_board_reads_the_score_around_them():
    reads = run(0, 100, 30)
    for r in reads[:15]:
        r.home, r.away = 1, 0
    for r in reads[15:]:
        r.home, r.away = 2, 0
    for k in (3, 4, 14, 15, 25):
        reads[k].home = reads[k].away = None
    out = {r.t: (r.home, r.away) for r in hud.clean(reads)}
    assert out[3.0] == out[4.0] == (1, 0)                 # between equal scores
    assert out[25.0] == (2, 0)                            # between equal scores again
    assert 14.0 not in out and 15.0 not in out           # a goal happened somewhere in between


def test_clean_before_the_first_score_only_assumes_nil_nil():
    zero = run(0, 10, 5) + run(5, 55, 10, home=0, away=0)
    for r in zero[:5]:
        r.home = r.away = None
    assert len(hud.clean(zero)) == 15
    one = run(0, 10, 5) + run(5, 55, 10, home=1, away=0)
    for r in one[:5]:
        r.home = r.away = None
    assert [r.t for r in hud.clean(one)] == [float(t) for t in range(5, 15)]


def test_clean_nothing_to_keep():
    assert hud.clean([]) == []
    assert hud.clean([Read(1.0, None, None, None)]) == []
    assert hud.clean(run(0, 10, 10, home=None, away=None)) == []     # never a score: no read has all three


def test_clean_unsorted_input():
    reads = run(0, 100, 30)
    assert [r.t for r in hud.clean(reads[::-1])] == [r.t for r in reads]


# --- goals -----------------------------------------------------------------------------------

def test_goals_one_per_score_change():
    reads = run(0, 100, 10) + run(10, 190, 10, home=1) + run(20, 280, 10, home=1, away=1)
    assert hud.goals(reads) == [Goal(10.0, 190.0, "home", 1, 0), Goal(20.0, 280.0, "away", 1, 1)]


def test_goals_two_at_once_are_listed_home_first():
    reads = run(0, 100, 3) + run(3, 130, 3, home=1, away=1)
    assert hud.goals(reads) == [Goal(3.0, 130.0, "home", 1, 0), Goal(3.0, 130.0, "away", 1, 1)]
    reads = run(0, 100, 3) + run(3, 130, 3, home=3)
    assert [(g.side, g.home, g.away) for g in hud.goals(reads)] == [("home", 1, 0), ("home", 2, 0), ("home", 3, 0)]


def test_goals_none():
    assert hud.goals([]) == []
    assert hud.goals(run(0, 100, 20)) == []
    assert hud.goals([Read(0.0, 1.0, None, None), Read(1.0, 2.0, 1, 0)]) == []   # no score before: nothing to compare


# --- game_time -------------------------------------------------------------------------------

def test_game_time_interpolates_between_close_reads():
    reads = [Read(10.0, 100.0, 0, 0), Read(12.0, 118.0, 0, 0), Read(14.0, 136.0, 0, 0)]
    out = hud.game_time(reads, np.array([10.0, 11.0, 12.0, 13.5, 14.0]))
    assert out.tolist() == [100.0, 109.0, 118.0, 131.5, 136.0]


def test_game_time_is_nan_across_gaps_and_outside_the_reads():
    reads = [Read(10.0, 100.0, 0, 0), Read(11.0, 109.0, 0, 0), Read(50.0, 459.0, 0, 0), Read(51.0, 468.0, 0, 0)]
    out = hud.game_time(reads, np.array([5.0, 10.5, 20.0, 49.9, 50.5, 60.0]))
    assert np.isnan(out[[0, 2, 3, 5]]).all()
    assert out[1] == pytest.approx(104.5) and out[4] == pytest.approx(463.5)


def test_game_time_gap_limit():
    reads = [Read(0.0, 0.0, 0, 0), Read(hud.MAX_GAP_S - 0.1, 270.0, 0, 0), Read(hud.MAX_GAP_S * 2, 540.0, 0, 0)]
    out = hud.game_time(reads, np.array([10.0, hud.MAX_GAP_S + 10]))
    assert not np.isnan(out[0])
    assert np.isnan(out[1])


def test_game_time_is_nan_where_the_clock_restarts():
    reads = [Read(0.0, 2800.0, 0, 0), Read(1.0, 2809.0, 0, 0), Read(20.0, 2700.0, 0, 0), Read(21.0, 2709.0, 0, 0)]
    out = hud.game_time(reads, np.array([0.5, 10.0, 20.5]))
    assert out[0] == pytest.approx(2804.5) and np.isnan(out[1]) and out[2] == pytest.approx(2704.5)


def test_game_time_at_a_read_is_that_read_even_across_a_gap():
    reads = [Read(10.0, 100.0, 0, 0), Read(11.0, 109.0, 0, 0), Read(50.0, 459.0, 0, 0)]
    assert hud.game_time(reads, np.array([11.0, 50.0, 30.0])).tolist()[:2] == [109.0, 459.0]
    assert np.isnan(hud.game_time(reads, np.array([30.0]))).all()


def test_game_time_degenerate_inputs():
    assert np.isnan(hud.game_time([], np.array([1.0]))).all()
    assert hud.game_time([Read(1.0, 5.0, 0, 0)], np.array([1.0, 2.0]))[0] == 5.0
    assert np.isnan(hud.game_time([Read(1.0, 5.0, 0, 0)], np.array([2.0]))).all()
    assert hud.game_time(run(0, 0, 5), np.array([])).shape == (0,)


# --- real matches ----------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(MATCHES))
def test_whole_match_goals_and_scores(name):
    half, half_t, full, count = SCREENS[name]
    raw = MATCHES[name]
    out = hud.clean(raw)
    assert len(out) >= 0.95 * len(raw)
    assert all(r.game_s is not None and r.home is not None and r.away is not None for r in out)
    assert (out[-1].home, out[-1].away) == full
    last_first_half = [r for r in out if r.t < half_t][-1]
    assert (last_first_half.home, last_first_half.away) == half
    found = hud.goals(out)
    assert len(found) == count
    assert (found[-1].home, found[-1].away) == full
    assert [(g.home, g.away) for g in found if g.t < half_t][-1] == half
    for g in found:
        assert 0 < g.game_s < 100 * 60
        assert g.t > 0 and g.side in ("home", "away")
    assert [g.t for g in found] == sorted(g.t for g in found)
    # Every goal raises exactly one side's score by one.
    pairs = [(0, 0)] + [(g.home, g.away) for g in found]
    assert all(abs(b[0] - a[0]) + abs(b[1] - a[1]) == 1 for a, b in pairwise(pairs))


@pytest.mark.parametrize("name", list(MATCHES))
def test_whole_match_clock_is_monotonic_per_half(name):
    out = hud.clean(MATCHES[name])
    drops = [(a, b) for a, b in pairwise(out) if b.game_s < a.game_s]
    assert len(drops) == 1                                       # the second half restarting
    a, b = drops[0]
    assert a.game_s >= 45 * 60 and 45 * 60 - 2 <= b.game_s <= 46 * 60
    assert b.t - a.t > 5                                         # the half-time break is in between
    assert out[-1].game_s > 90 * 60                              # the match ran to full time


@pytest.mark.parametrize("name", list(MATCHES))
def test_whole_match_game_time_covers_the_clock_reads(name):
    out = hud.clean(MATCHES[name])
    t = np.array([r.t for r in out])
    g = hud.game_time(out, t)
    assert np.allclose(g, [r.game_s for r in out])
    mid = (t[1:] + t[:-1]) / 2
    close = np.diff(t) < hud.MAX_GAP_S
    gaps = hud.game_time(out, mid)
    assert np.isfinite(gaps[close & (np.diff([r.game_s for r in out]) >= 0)]).all()


# --- cache and the recording -----------------------------------------------------------------

def test_read_is_cached_by_video_stem(tmp_path, monkeypatch):
    calls = []

    def fake(video):
        calls.append(video)
        return [Read(1.0, 10.0, 0, 0), Read(2.0, 19.0, None, None)]

    monkeypatch.setattr(hud, "CACHE_DIR", str(tmp_path / "hud"))
    monkeypatch.setattr(hud, "read_video", fake)
    first = hud.read("/x/rec 1.mp4")
    assert first == hud.read("/other/rec 1.mp4") and len(calls) == 1
    assert json.loads((tmp_path / "hud" / "rec 1.json").read_text())[1] == {"t": 2.0, "game_s": 19.0, "home": None, "away": None}
    hud.read("/x/rec 1.mp4", refresh=True)
    assert len(calls) == 2


VIDEO = Path("data/raw/2026-12-05_15-50-45.mp4")


@pytest.mark.skipif(not VIDEO.exists(), reason="recording not present")
def test_reads_the_clock_and_score_of_the_full_match(tmp_path, monkeypatch):
    monkeypatch.setattr(hud, "CACHE_DIR", str(tmp_path))
    out = hud.clean(hud.read(str(VIDEO)))
    assert [(g.home, g.away) for g in hud.goals(out)] == [(1, 0), (2, 0), (3, 0), (4, 0)]
    assert len(out) > 600


def test_a_goal_on_the_last_score_read_is_kept():
    # 1-0 shows on one keyframe only, then the board stays folded to the end.
    reads = [Read(float(t), 9.0 * t, 0, 0) for t in range(20)]
    reads += [Read(20.0, 180.0, 1, 0)] + [Read(float(t), 9.0 * t, None, None) for t in range(21, 30)]
    clean = hud.clean(reads)
    assert [(g.t, g.side, g.home, g.away) for g in hud.goals(clean)] == [(20.0, "home", 1, 0)]
    assert (clean[-1].home, clean[-1].away) == (1, 0)


def test_a_misread_last_score_two_goals_up_is_dropped():
    reads = [Read(float(t), 9.0 * t, 0, 0) for t in range(20)] + [Read(20.0, 180.0, 2, 0)]
    assert hud.goals(hud.clean(reads)) == []


def test_normal_time_end_is_the_last_read_before_the_restart_at_90():
    second = run(110, 2700, 340)                          # 45:00 -> 95:51
    et1 = run(500, 5400, 110)
    reads = hud.clean(run(0, 2500, 40) + second + et1)
    assert hud.normal_time_end(reads) == second[-1].t
    assert hud.normal_time_end(hud.clean(run(0, 2500, 40) + second)) is None
