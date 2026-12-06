"""Team shape, pressure and space metrics on hand-built positions (no recordings)."""

import numpy as np
import pytest

from efootball_tracking import tactics

NAN = np.nan
LINES_4_3_3 = [[0, 1, 2, 3], [4, 5, 6], [7, 8, 9]]
LINES_4_4_2 = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9]]


def team(outfield: list[tuple[float, float]], gk: tuple[float, float] = (5.0, 34.0)) -> np.ndarray:
    """(1, 11, 2): goalkeeper first, then the 10 outfield players in role order."""
    return np.array([[gk, *outfield]], float)


def stack(frames: list[np.ndarray]) -> np.ndarray:
    return np.concatenate(frames, axis=0)


def squad(x: float, y: float = 34.0) -> np.ndarray:
    """All 11 players of a team on one point (the bisector between two squads is exact)."""
    return np.full((1, 11, 2), (x, y), float)


FAR_OPP = squad(95.0)
FAR_BALL = np.array([[50.0, 34.0]])


def frame(own: np.ndarray, opp: np.ndarray = FAR_OPP, ball: np.ndarray = FAR_BALL, lines=LINES_4_3_3):
    return tactics.per_frame(own, opp, ball, lines)


def test_per_frame_has_every_metric_and_length():
    own = stack([squad(30.0)] * 3)
    res = tactics.per_frame(own, stack([squad(80.0)] * 3), np.array([[50.0, 34.0]] * 3), LINES_4_3_3)
    assert set(res) == set(tactics.METRICS)
    assert all(v.shape == (3,) for v in res.values())


def test_no_frames():
    res = tactics.per_frame(np.zeros((0, 11, 2)), np.zeros((0, 11, 2)), np.zeros((0, 2)), LINES_4_3_3)
    assert set(res) == set(tactics.METRICS)
    assert all(v.shape == (0,) for v in res.values())


def test_line_gaps_use_mean_x_of_each_line():
    # back line mean 20, midfield mean 40, attack mean 70; the goalkeeper is ignored
    own = team([(20, 10), (22, 20), (18, 40), (20, 50), (30, 10), (40, 30), (50, 50), (60, 10), (70, 30), (80, 50)],
               gk=(0.0, 34.0))
    res = frame(own)
    assert res["gap_def_mid"][0] == pytest.approx(20.0)
    assert res["gap_mid_att"][0] == pytest.approx(30.0)


def test_gap_mid_att_is_second_last_to_front_line_with_four_lines():
    # lines of 3, 3, 2, 2 at x = 10, 30, 50, 90: def-mid 20, mid-att 40 (not 60)
    xs = [10, 10, 10, 30, 30, 30, 50, 50, 90, 90]
    res = frame(team([(x, 10.0 + 5 * i) for i, x in enumerate(xs)]), lines=[[0, 1, 2], [3, 4, 5], [6, 7], [8, 9]])
    assert res["gap_def_mid"][0] == pytest.approx(20.0)
    assert res["gap_mid_att"][0] == pytest.approx(40.0)


def test_gaps_with_two_lines_are_equal_and_with_one_line_nan():
    xs = [10.0] * 4 + [40.0] * 6
    own = team([(x, 5.0 * i) for i, x in enumerate(xs)])
    two = frame(own, lines=[[0, 1, 2, 3], [4, 5, 6, 7, 8, 9]])
    assert two["gap_def_mid"][0] == pytest.approx(30.0) == pytest.approx(two["gap_mid_att"][0])
    one = frame(own, lines=[list(range(10))])
    assert np.isnan(one["gap_def_mid"][0]) and np.isnan(one["gap_mid_att"][0])


def test_pressure_and_players_behind_the_ball():
    ball = np.array([[50.0, 34.0]])
    own = team([(53, 38),      # 5 m, in front
                (56, 42),      # exactly 10 m: counts
                (50, 44.5),    # 10.5 m, level with the ball: not behind
                (30, 10), (20, 10), (20, 20), (20, 30), (20, 40), (20, 50), (20, 60)])
    res = frame(own, ball=ball)
    assert res["press_dist"][0] == pytest.approx(5.0)
    assert res["press_count"][0] == 2
    assert res["behind_ball"][0] == 7


def test_ball_unknown_gives_nan_for_ball_metrics_only():
    own = squad(30.0)
    res = frame(own, ball=np.array([[NAN, NAN]]))
    ball_metrics = {"press_dist", "press_count", "behind_ball", "field_tilt", "lane_left", "lane_half_left",
                    "lane_centre", "lane_half_right", "lane_right"}
    for name in ball_metrics:
        assert np.isnan(res[name][0]), name
    for name in set(tactics.METRICS) - ball_metrics:
        assert np.isfinite(res[name][0]), name


def test_block_shares_by_back_line_height():
    # the back four at x = h, everyone else at 80: line_height = h
    heights = [50.0, 45.0, 44.9, 30.0, 29.9]
    own = stack([team([(h, 10.0 * i) for i in range(4)] + [(80.0, 10.0 * i) for i in range(6)]) for h in heights])
    n = len(heights)
    res = tactics.per_frame(own, stack([FAR_OPP] * n), np.array([[50.0, 34.0]] * n), LINES_4_3_3)
    np.testing.assert_array_equal(res["block_high"], [1, 1, 0, 0, 0])
    np.testing.assert_array_equal(res["block_mid"], [0, 0, 1, 1, 0])
    np.testing.assert_array_equal(res["block_low"], [0, 0, 0, 0, 1])


def test_block_uses_back_line_size_of_the_formation():
    # three at x = 20, seven at 60: with a back line of 3 the height is 20, with 4 it is 30 (mid)
    own = team([(20, 10), (20, 20), (20, 30)] + [(60, 5.0 * i) for i in range(7)])
    assert frame(own, lines=[[0, 1, 2], [3, 4, 5, 6], [7, 8, 9]])["block_low"][0] == 1
    assert frame(own, lines=[[0, 1, 2, 3], [4, 5, 6], [7, 8, 9]])["block_mid"][0] == 1


def test_space_split_in_half_by_the_bisector():
    # bisector at x = 52.5, a grid edge: 21 of 42 columns each, whatever the cell size
    res = frame(squad(20.0), squad(85.0))
    assert res["space_share"][0] == pytest.approx(0.5)
    assert res["space_final_third"][0] == pytest.approx(0.0)
    mirrored = frame(squad(85.0), squad(20.0))
    assert mirrored["space_share"][0] == pytest.approx(0.5)
    assert mirrored["space_final_third"][0] == pytest.approx(1.0)


def test_space_cells_nearer_to_the_team():
    # bisector at x = 75: columns 0..29 of 42 are ours; of the final third (x >= 70, 14 columns) only 2
    res = frame(squad(60.0), squad(90.0))
    assert res["space_share"][0] == pytest.approx(30 / 42)
    assert res["space_final_third"][0] == pytest.approx(2 / 14)


def test_space_equidistant_cells_count_half():
    # same position for both teams: every cell is a tie
    assert frame(squad(50.0), squad(50.0))["space_share"][0] == pytest.approx(0.5)


def test_space_with_incomplete_positions_is_nan():
    own = squad(30.0)
    own[0, 3] = (NAN, NAN)
    res = frame(own, squad(80.0))
    assert np.isnan(res["space_share"][0]) and np.isnan(res["space_final_third"][0])


def test_space_resolution_is_stable():
    rng = np.random.default_rng(7)
    own = rng.uniform((0, 0), (105, 68), (40, 11, 2))
    opp = rng.uniform((0, 0), (105, 68), (40, 11, 2))
    coarse, coarse_final = tactics._space(own, opp, 2.5)
    fine, fine_final = tactics._space(own, opp, 1.0)
    assert np.abs(coarse - fine).max() < 0.03
    assert np.abs(coarse_final - fine_final).max() < 0.06


def test_space_chunks_do_not_change_the_result(monkeypatch):
    rng = np.random.default_rng(3)
    own = rng.uniform((0, 0), (105, 68), (10, 11, 2))
    opp = rng.uniform((0, 0), (105, 68), (10, 11, 2))
    whole = tactics._space(own, opp)
    monkeypatch.setattr(tactics, "_CHUNK", 3)
    for a, b in zip(whole, tactics._space(own, opp), strict=True):
        np.testing.assert_array_equal(a, b)


def test_field_tilt_and_lanes():
    balls = np.array([[80, 5], [60, 20], [69.9, 34], [90, 50], [100, 67.9], [100, 0.0]])
    n = len(balls)
    res = tactics.per_frame(stack([squad(30.0)] * n), stack([FAR_OPP] * n), balls, LINES_4_3_3)
    np.testing.assert_array_equal(res["field_tilt"], [1, 0, 0, 1, 1, 1])
    np.testing.assert_array_equal(res["lane_left"], [1, 0, 0, 0, 0, 1])
    np.testing.assert_array_equal(res["lane_half_left"], [0, 1, 0, 0, 0, 0])
    np.testing.assert_array_equal(res["lane_centre"], [0, 0, 1, 0, 0, 0])
    np.testing.assert_array_equal(res["lane_half_right"], [0, 0, 0, 1, 0, 0])
    np.testing.assert_array_equal(res["lane_right"], [0, 0, 0, 0, 1, 0])


def test_ball_off_the_pitch_falls_in_the_edge_lane():
    balls = np.array([[50.0, -2.0], [50.0, 70.0]])
    res = tactics.per_frame(stack([squad(30.0)] * 2), stack([FAR_OPP] * 2), balls, LINES_4_3_3)
    np.testing.assert_array_equal(res["lane_left"], [1, 0])
    np.testing.assert_array_equal(res["lane_right"], [0, 1])


def test_ten_thousand_frames_run_in_seconds():
    import time

    rng = np.random.default_rng(1)
    n = 10_000
    own = rng.uniform((0, 0), (105, 68), (n, 11, 2))
    opp = rng.uniform((0, 0), (105, 68), (n, 11, 2))
    ball = rng.uniform((0, 0), (105, 68), (n, 2))
    t0 = time.perf_counter()
    res = tactics.per_frame(own, opp, ball, LINES_4_3_3)
    assert time.perf_counter() - t0 < 10.0
    assert all(v.shape == (n,) for v in res.values())


# ---- aggregate --------------------------------------------------------------

def _values(**given: list[float]) -> dict[str, np.ndarray]:
    n = len(next(iter(given.values())))
    vals = {name: np.full(n, np.nan) for name in tactics.METRICS}
    vals.update({k: np.array(v, float) for k, v in given.items()})
    return vals


def _by_key(df) -> dict[tuple[int, str, str], float]:
    return {(r.half, r.phase, r.metric): r.value for r in df.itertuples()}


HALF = np.array([1, 1, 1, 1, 2, 2, 2, 2])
PHASE = np.array(["in", "in", "out", "", "out", "out", "in", "in"])
SINCE = np.array([NAN, 2, 10, 1, 3, 20, 5, 7])
# trans_in: frames 1, 6; trans_out: frame 4 (frame 3 has no possession: never a transition)


def test_aggregate_phases_and_halves():
    df = tactics.aggregate(_values(gap_def_mid=[1, 2, 3, 4, 5, 6, 7, 8]), HALF, PHASE, SINCE)
    assert list(df.columns) == ["half", "phase", "metric", "value"]
    got = _by_key(df)
    assert got == {
        (1, "all", "gap_def_mid"): 2.5, (1, "in", "gap_def_mid"): 1.5, (1, "out", "gap_def_mid"): 3.0,
        (1, "trans_in", "gap_def_mid"): 2.0,
        (2, "all", "gap_def_mid"): 6.5, (2, "in", "gap_def_mid"): 7.5, (2, "out", "gap_def_mid"): 5.5,
        (2, "trans_in", "gap_def_mid"): 7.0, (2, "trans_out", "gap_def_mid"): 5.0,
        (0, "all", "gap_def_mid"): 4.5, (0, "in", "gap_def_mid"): 4.5, (0, "out", "gap_def_mid"): pytest.approx(14 / 3),
        (0, "trans_in", "gap_def_mid"): 4.5, (0, "trans_out", "gap_def_mid"): 5.0,
    }


def test_aggregate_only_the_phases_listed_for_each_metric():
    v = _values(press_dist=[9, 9, 10, 9, 20, 30, 9, 9], block_high=[1, 0, 1, 0, 0, 1, 1, 1],
                field_tilt=[1, 0, 1, 1, 0, 1, 0, 1])
    got = _by_key(tactics.aggregate(v, HALF, PHASE, SINCE))
    assert {k for k in got if k[2] == "press_dist"} == {
        (1, "out", "press_dist"), (2, "out", "press_dist"), (0, "out", "press_dist"),
        (2, "trans_out", "press_dist"), (0, "trans_out", "press_dist")}
    assert got[(1, "out", "press_dist")] == 10.0
    assert got[(2, "out", "press_dist")] == 25.0
    assert got[(0, "out", "press_dist")] == 20.0
    assert got[(2, "trans_out", "press_dist")] == 20.0
    assert {k[1] for k in got if k[2] == "block_high"} == {"out"}
    assert got[(0, "out", "block_high")] == pytest.approx(2 / 3)       # frames 2, 4, 5: 1, 0, 1
    assert {k[1] for k in got if k[2] == "field_tilt"} == {"in"}
    assert got[(1, "in", "field_tilt")] == 0.5                          # frames 0, 1: 1, 0
    assert got[(2, "in", "field_tilt")] == 0.5                          # frames 6, 7: 0, 1


def test_aggregate_skips_nan_values_and_empty_groups():
    v = _values(lane_centre=[0.5, NAN, 1, 0, 1, 1, NAN, NAN], block_low=[NAN] * 8)
    got = _by_key(tactics.aggregate(v, HALF, PHASE, SINCE))
    assert got[(1, "in", "lane_centre")] == 0.5          # NaN ignored, not averaged in
    assert (2, "in", "lane_centre") not in got           # every "in" frame of half 2 is NaN
    assert not any(k[2] == "block_low" for k in got)
    assert (1, "trans_out", "gap_def_mid") not in got    # no frame, no row


def test_aggregate_trans_needs_known_possession_and_a_change():
    phase = np.array(["in", "", "out", "out"])
    since = np.array([NAN, 1.0, 5.9, 6.0])               # < TRANSITION_S (6) is a transition
    df = tactics.aggregate(_values(behind_ball=[1, 2, 3, 4]), np.ones(4, int), phase, since)
    got = _by_key(df)
    assert got[(1, "trans_out", "behind_ball")] == 3.0
    assert (1, "trans_in", "behind_ball") not in got
    assert got[(1, "out", "behind_ball")] == 3.5


def test_aggregate_empty():
    df = tactics.aggregate(_values(gap_def_mid=[]), np.array([], int), np.array([], str), np.array([]))
    assert df.empty and list(df.columns) == ["half", "phase", "metric", "value"]
