"""Dead ball and time since a possession change, on hand-built tracks."""

import numpy as np
import pandas as pd
import pytest

from efootball_tracking import states

FPS = 20.0


def _path(n: int, keys: dict[int, tuple[float, float]]) -> np.ndarray:
    f = sorted(keys)
    xy = np.array([keys[k] for k in f], float)
    i = np.arange(n)
    return np.stack([np.interp(i, f, xy[:, 0]), np.interp(i, f, xy[:, 1])], axis=1)


def _ball(xy: np.ndarray, segment: np.ndarray | None = None) -> pd.DataFrame:
    n = len(xy)
    return pd.DataFrame({"frame": np.arange(n), "t": np.arange(n) / FPS,
                         "segment": np.zeros(n, int) if segment is None else segment,
                         "x": xy[:, 0], "y": xy[:, 1], "observed": True})


def _players(paths: dict[tuple[str, int], np.ndarray]) -> pd.DataFrame:
    rows = []
    for (team, slot), xy in paths.items():
        n = len(xy)
        rows.append(pd.DataFrame({"frame": np.arange(n), "t": np.arange(n) / FPS, "segment": 0,
                                  "team": team, "slot": slot, "x": xy[:, 0], "y": xy[:, 1],
                                  "observed": True}))
    return pd.concat(rows, ignore_index=True)


def _poss(control: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"frame": np.arange(len(control)), "possession": "", "control": control})


def test_corner_set_up_at_segment_start_is_dead_until_kicked():
    # 3 s with the ball at the corner flag, then crossed at 10 m/s.
    xy = _path(120, {0: (104.0, 1.0), 60: (104.0, 1.0), 119: (75.0, 30.0)})
    dead = states.dead_ball(_ball(xy), FPS)
    assert dead[:50].all()
    assert not dead[60:].any()


def test_ball_carried_outside_the_touchline_is_dead_until_thrown_back():
    # 4 s of play, rolls out over the touchline, is carried along it at 2 m/s,
    # thrown in at 10 m/s.
    xy = _path(150, {0: (30.0, 62.0), 80: (50.0, 62.0), 109: (50.0, 69.25), 110: (50.0, 69.5),
                     129: (52.0, 69.5), 149: (52.0, 59.5)})
    dead = states.dead_ball(_ball(xy), FPS)
    assert np.flatnonzero(dead).tolist() == list(range(107, 131))


def test_open_play_dribble_is_never_dead():
    xy = _path(200, {0: (20.0, 34.0), 100: (45.0, 34.0), 199: (45.0, 59.0)})
    assert not states.dead_ball(_ball(xy), FPS).any()


def test_short_gap_between_still_ball_and_ball_out_is_bridged():
    # 4 s of play, out over the touchline, brought back in (0.5 s), held still
    # for a free kick: one stoppage.
    xy = _path(240, {0: (10.0, 60.0), 80: (30.0, 60.0), 99: (30.0, 69.5), 110: (30.0, 69.5),
                     120: (31.5, 68.0), 180: (31.5, 68.0), 239: (40.0, 40.0)})
    dead = states.dead_ball(_ball(xy), FPS)
    first, last = np.flatnonzero(dead)[[0, -1]]
    assert dead[first:last + 1].all()
    assert 95 <= first <= 100
    assert 172 <= last <= 180


def test_since_change_starts_at_the_change_and_stops_at_dead_ball():
    # "a" has the ball, "b" wins it at frame 20, the ball goes still at frame 60
    # (free kick to "a") and "a" restarts at frame 100.
    xy = _path(160, {0: (30.0, 34.0), 60: (45.0, 34.0), 100: (45.0, 34.0), 159: (60.0, 34.0)})
    ball = _ball(xy)
    taker = xy + [0.5, 0.0]
    players = _players({("a", 0): taker, ("b", 0): xy + [0.0, 10.0]})
    control = ["a"] * 20 + ["b"] * 40 + [""] * 40 + ["a"] * 60
    out = states.classify(players, ball, _poss(control), FPS)
    since = out["since_change_s"].to_numpy()
    assert out["frame"].tolist() == list(range(160))
    assert np.isnan(since[:20]).all()
    assert since[20] == 0.0
    assert since[30] == 0.5
    assert out["dead"].to_numpy()[70:95].all()
    assert np.isnan(since[70:95]).all()
    assert not out["dead"].to_numpy()[105:].any()
    assert np.isnan(since[105:]).all()      # the restart is not a change


def test_in_play_team_dates_a_change_from_first_control_and_restarts_with_the_taker():
    xy = _path(160, {0: (30.0, 34.0), 60: (45.0, 34.0), 100: (45.0, 34.0), 159: (60.0, 34.0)})
    ball = _ball(xy)
    players = _players({("a", 0): xy + [0.5, 0.0], ("b", 0): xy + [0.0, 10.0]})
    # "b" is in control up to the stoppage, but "a" (next to the ball) takes the free kick.
    control = ["a"] * 20 + ["b"] * 80 + [""] * 60
    dead = states.dead_ball(ball, FPS)
    team = states.in_play_team(players, ball, _poss(control), dead, FPS)
    assert team[:20].tolist() == ["a"] * 20
    assert team[20:60].tolist() == ["b"] * 40
    assert set(team[dead]) == {""}
    assert team[105:].tolist() == ["a"] * 55


def test_a_new_segment_resets_since_change():
    xy = _path(80, {0: (30.0, 34.0), 79: (50.0, 34.0)})
    seg = np.r_[np.zeros(40, int), np.ones(40, int)]
    ball = _ball(xy, seg)
    players = _players({("a", 0): xy + [0.5, 0.0], ("b", 0): xy + [0.0, 10.0]})
    players["segment"] = np.tile(seg, 2)
    control = ["a"] * 10 + ["b"] * 30 + ["b"] * 40
    since = states.classify(players, ball, _poss(control), FPS)["since_change_s"].to_numpy()
    assert since[39] == pytest.approx(1.45)
    assert np.isnan(since[40:]).all()
