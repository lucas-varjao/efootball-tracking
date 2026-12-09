"""Shots and their outcomes on hand-built tracks (no recordings)."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from efootball_tracking import events, gamestats, phases, shots, states

FPS = 20.0


def _path(n: int, keys: dict[int, tuple[float, float]]) -> np.ndarray:
    f = sorted(keys)
    xy = np.array([keys[k] for k in f], float)
    i = np.arange(n)
    return np.stack([np.interp(i, f, xy[:, 0]), np.interp(i, f, xy[:, 1])], axis=1)


def _shots(n: int, ball: dict, players: dict[tuple[str, int], dict], goals=()) -> pd.DataFrame:
    frames = np.arange(n)
    bxy = _path(n, ball)
    b = pd.DataFrame({"frame": frames, "t": frames / FPS, "segment": 0,
                      "x": bxy[:, 0], "y": bxy[:, 1], "observed": True})
    p = pd.concat([pd.DataFrame({"frame": frames, "t": frames / FPS, "segment": 0, "team": team,
                                 "slot": slot, "x": xy[:, 0], "y": xy[:, 1], "observed": True})
                   for (team, slot), keys in players.items() for xy in [_path(n, keys)]],
                  ignore_index=True)
    poss = phases.possession(p, b, FPS)
    dead = states.classify(p, b, poss, FPS)
    ctx = pd.DataFrame({"frame": frames, "half": 1, "a_left": True})
    ev, seq = events.detect(p, b, poss, dead, ctx, FPS)
    return shots.detect(p, b, poss, dead, ctx, FPS, ev, seq, goals)


# "a" attacks toward x = 105; a0 carries the ball from (80, 34) to (88, 34) in
# 2 s, then shoots. b0 is the goalkeeper, b1 a defender, a1 a teammate.
CARRY = {0: (80, 34), 40: (88, 34)}
KEEPER = {0: (103, 34)}
OTHERS = {("a", 1): {0: (70, 50)}, ("b", 1): {0: (60, 10)}}


def test_a_shot_the_goalkeeper_holds_is_saved():
    sh = _shots(100, ball={**CARRY, 55: (103, 34), 99: (99, 30)},
                players={("a", 0): {**CARRY, 99: (90, 34)}, ("b", 0): {0: (103, 34), 55: (103, 34), 99: (99, 30)},
                         **OTHERS})
    assert list(sh.columns) == shots.SHOT_COLS
    got = [(s.team, s.slot, s.outcome, s.half) for s in sh.itertuples()]
    assert got == [("a", 0, "saved", 1)]
    s = sh.iloc[0]
    assert (s.x, s.y, s.end_x) == pytest.approx((88, 34, 103), abs=1.0)
    assert 0.05 < s.xg < 0.4
    assert s.seq == 0


def test_an_outfield_opponent_stopping_it_near_the_release_blocks_it():
    sh = _shots(100, ball={**CARRY, 43: (92, 34), 99: (80, 40)},
                players={("a", 0): {**CARRY, 99: (90, 34)}, ("b", 0): KEEPER,
                         ("b", 1): {0: (92, 34), 43: (92, 34), 99: (80, 40)}, ("a", 1): {0: (70, 50)}})
    assert [(s.team, s.slot, s.outcome) for s in sh.itertuples()] == [("a", 0, "blocked")]
    assert sh["end_x"].iloc[0] == pytest.approx(92, abs=1.0)


def test_a_shot_wide_of_the_post_going_out_is_off():
    sh = _shots(100, ball={**CARRY, 58: (106, 44), 99: (106, 44)},
                players={("a", 0): {**CARRY, 99: (90, 34)}, ("b", 0): KEEPER, **OTHERS})
    assert [(s.team, s.outcome) for s in sh.itertuples()] == [("a", "off")]


def test_a_shot_ending_at_a_hud_goal_is_a_goal():
    # The radar cuts as the ball crosses the line (the last frame), beside the keeper.
    n = 58
    sh = _shots(n, ball={**CARRY, 57: (105.3, 34)},
                players={("a", 0): {**CARRY, 57: (90, 34)}, ("b", 0): {0: (103, 40)}, **OTHERS},
                goals=[((n - 1) / FPS, "a")])
    assert [(s.team, s.slot, s.outcome) for s in sh.itertuples()] == [("a", 0, "goal")]
    assert (sh["x"].iloc[0], sh["end_x"].iloc[0]) == pytest.approx((88, 105.3), abs=1.0)


def test_a_hud_goal_without_a_shot_adds_one_from_the_scorers_last_touch():
    # a0 walks the ball to (100, 34) and rolls it in slowly: no kick fast enough.
    n = 90
    sh = _shots(n, ball={0: (90, 34), 50: (100, 34), 89: (105.3, 34)},
                players={("a", 0): {0: (90, 34), 50: (100, 34), 89: (100, 34)}, ("b", 0): {0: (103, 42)},
                         **OTHERS},
                goals=[((n - 1) / FPS, "a")])
    assert [(s.team, s.slot, s.outcome) for s in sh.itertuples()] == [("a", 0, "goal")]
    assert 99 <= sh["x"].iloc[0] <= 103


def test_a_cross_from_the_byline_is_not_a_shot():
    sh = _shots(100, ball={0: (95, 8), 40: (102, 8), 55: (103, 34), 99: (99, 30)},
                players={("a", 0): {0: (95, 8), 40: (102, 8), 99: (100, 10)},
                         ("b", 0): {0: (103, 34), 55: (103, 34), 99: (99, 30)}, **OTHERS})
    assert sh.empty
    assert list(sh.columns) == shots.SHOT_COLS


def test_xg_falls_with_distance_and_angle():
    near, spot, far, wide = shots.xg([99, 94, 75, 94], [34, 34, 34, 60])
    assert near > spot > far
    assert spot > wide
    assert near == pytest.approx(0.40, abs=0.05)
    assert far == pytest.approx(0.02, abs=0.01)


def test_check_compares_with_the_stats_screens_per_radar_team():
    rec = SimpleNamespace(teams={"a": SimpleNamespace(side="away"), "b": SimpleNamespace(side="home")})
    sh = pd.DataFrame({"half": [1, 1, 2, 2, 1], "team": ["a", "a", "a", "b", "b"],
                       "outcome": ["goal", "off", "saved", "blocked", "saved"]})
    screens = [gamestats.Screen("half", 500.0, 0, 1, [("Chutes", 2, 3), ("Chutes a gol", 1, 1)]),
               gamestats.Screen("full", 1000.0, 0, 1, [("Chutes", 3, 4), ("Chutes a gol", 1, 3)])]
    got = shots.check(rec, SimpleNamespace(shots=sh), screens)
    assert got == {"shots_error_half_a": -1.0, "shots_error_half_b": -1.0,
                   "shots_on_target_error_half_a": 0.0, "shots_on_target_error_half_b": 0.0,
                   "shots_error_full_a": -1.0, "shots_error_full_b": -1.0,
                   "shots_on_target_error_full_a": -1.0, "shots_on_target_error_full_b": 0.0}
    assert shots.check(rec, SimpleNamespace(shots=sh), []) == {}
