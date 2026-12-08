"""Halves and sides from the per-segment side scores."""

import pandas as pd

from efootball_tracking import phases


def scores(*segs):
    """(score, seconds at 60 fps) per segment, back to back."""
    rows, first = [], 0
    for score, s in segs:
        rows.append({"score": score, "frames": s * 60, "first": first, "last": first + s * 60 - 1})
        first += s * 60 + 600
    return pd.DataFrame(rows)


def test_one_switch_at_half_time():
    out = phases.halves(scores((60, 100), (-5, 10), (65, 200), (-60, 150), (-62, 140)))
    assert out["half"].tolist() == [1, 1, 1, 2, 2]
    assert out["a_left"].tolist() == [True, True, True, False, False]


def test_no_switch_is_all_first_half():
    out = phases.halves(scores((-60, 100), (-62, 200)))
    assert out["half"].tolist() == [1, 1]
    assert out["a_left"].tolist() == [False, False]


def test_extra_time_switches_on_its_own():
    # 2026-12-08_00-19-47: sides switch at half-time and again at each half of extra time.
    s = scores((64, 300), (66, 160), (-62, 90), (-64, 230), (79, 41), (65, 38), (64, 22), (-69, 10), (-68, 47),
               (-55, 41))
    extra_from = s.loc[4, "first"] - 100
    out = phases.halves(s, extra_from)
    assert out["half"].tolist() == [1, 1, 2, 2, 3, 3, 3, 3, 3, 3]
    assert out["a_left"].tolist() == [True, True, False, False, True, True, True, False, False, False]
    # Without knowing about extra time, its first half would come out mirrored.
    assert phases.halves(s)["a_left"].tolist()[4:7] == [False, False, False]
