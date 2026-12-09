"""Sequences, passes, losses and entries on hand-built tracks (no recordings)."""

import numpy as np
import pandas as pd
import pytest

from efootball_tracking import events, phases, states

FPS = 20.0


def _path(n: int, keys: dict[int, tuple[float, float]]) -> np.ndarray:
    f = sorted(keys)
    xy = np.array([keys[k] for k in f], float)
    i = np.arange(n)
    return np.stack([np.interp(i, f, xy[:, 0]), np.interp(i, f, xy[:, 1])], axis=1)


def _scene(n: int, ball: dict, players: dict[tuple[str, int], dict]):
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
    return events.detect(p, b, poss, dead, ctx, FPS), dead


# "a" (attacks toward x = 105) passes a0 -> a1, a1's next pass is cut out by
# b0, who is then tackled by a0.
OPEN_PLAY = {
    "n": 101,
    "ball": {0: (30, 34), 20: (35, 34), 30: (47, 34), 50: (52, 34), 57: (52, 41), 80: (46, 41),
             100: (41, 41)},
    "players": {("a", 0): {0: (30, 34), 20: (35, 34), 60: (40, 38), 80: (46, 41), 100: (41, 41)},
                ("a", 1): {0: (47, 30), 30: (47, 34), 50: (52, 34), 70: (55, 30)},
                ("b", 0): {0: (60, 45), 57: (52, 41), 80: (46, 41), 84: (50, 43), 100: (50, 43)},
                ("b", 1): {0: (90, 10), 100: (90, 10)}},
}


def test_open_play_pass_interception_and_tackle():
    (ev, _), _ = _scene(**OPEN_PLAY)
    got = [(e.team, e.type, e.slot, e.to_slot, e.seq) for e in ev.itertuples()]
    assert got == [("a", "pass", 0, 1, 0),
                   ("a", "pass_lost", 1, -1, 0),
                   ("b", "recovery", 0, -1, 1),
                   ("b", "loss", 0, -1, 1),
                   ("a", "recovery", 0, -1, 2)]
    assert ev["frame"].is_monotonic_increasing
    p = ev.iloc[0]
    assert (p.x, p.y, p.end_x, p.end_y) == pytest.approx((35, 34, 47, 34), abs=1.0)
    lost = ev.iloc[1]
    assert (lost.x, lost.y, lost.end_x, lost.end_y) == pytest.approx((52, 34, 52, 41), abs=1.0)
    # "b" attacks toward x = 0: its positions are mirrored.
    tackle = ev.iloc[3]
    assert (tackle.x, tackle.y) == pytest.approx((105 - 46, 68 - 41), abs=1.0)
    assert ev.iloc[3].frame == ev.iloc[4].frame      # a tackle and its recovery are one moment


def test_every_loss_is_followed_by_the_other_teams_recovery():
    (ev, _), _ = _scene(**OPEN_PLAY)
    lost = ev[ev["type"].isin(["pass_lost", "loss"])]
    rec = ev[ev["type"] == "recovery"]
    assert len(lost) == len(rec)
    for (_, lo), (_, re) in zip(lost.iterrows(), rec.iterrows(), strict=True):
        assert re.team != lo.team
        assert re.frame >= lo.frame
        assert re.seq == lo.seq + 1


def test_open_play_sequences():
    (_, seq), _ = _scene(**OPEN_PLAY)
    got = [(s.seq, s.team, s.half, s.start_how, s.end_how, s.passes) for s in seq.itertuples()]
    assert got == [(0, "a", 1, "unknown", "loss", 1),
                   (1, "b", 1, "recovery", "loss", 0),
                   (2, "a", 1, "recovery", "radar_gap", 0)]
    assert seq["frame_start"].iloc[0] == 0
    assert seq["frame_end"].iloc[-1] == 100
    assert (seq["frame_start"].iloc[1:].to_numpy() == seq["frame_end"].iloc[:-1].to_numpy() + 1).all()
    assert seq["t_start"].iloc[1] == seq["frame_start"].iloc[1] / FPS
    assert seq["max_x"].iloc[0] == pytest.approx(52, abs=0.5)
    assert list(seq.columns) == events.SEQ_COLS


def test_corner_kick_is_a_restart_whose_cross_is_a_pass_into_the_box():
    # The corner taker a0 stands at the flag for 3 s, then crosses to a1.
    (ev, seq), dead = _scene(
        n=120,
        ball={0: (104, 1), 60: (104, 1), 80: (95, 34), 119: (90, 30)},
        players={("a", 0): {0: (104.5, 0.5), 119: (100, 5)},
                 ("a", 1): {0: (93, 36), 80: (95, 34), 119: (90, 30)},
                 ("b", 0): {0: (100, 30), 119: (100, 30)},
                 ("b", 1): {0: (60, 30), 119: (60, 30)}},
    )
    assert dead["dead"].to_numpy()[:50].all()
    got = [(e.team, e.type, e.slot, e.to_slot) for e in ev.itertuples()]
    assert got == [("a", "pass", 0, 1), ("a", "box_entry", 0, -1)]
    assert [(s.team, s.start_how, s.end_how, s.passes) for s in seq.itertuples()] == [
        ("a", "restart", "radar_gap", 1)]


def test_entries_need_the_ball_to_cross_into_the_zone():
    # a0 dribbles from midfield into the box.
    (ev, _), _ = _scene(
        n=200,
        ball={0: (50, 34), 199: (95, 34)},
        players={("a", 0): {0: (50, 34), 199: (95, 34)},
                 ("b", 0): {0: (20, 60), 199: (20, 60)}},
    )
    got = [(e.type, e.slot, round(e.x)) for e in ev.itertuples()]
    assert got == [("final_third_entry", 0, 70), ("box_entry", 0, 89)]


def test_team_metrics():
    ev = pd.DataFrame(
        [(10, 1.0, 1, 0, "a", "pass", 0, 1, 20.0, 30.0, 40.0, 30.0),
         (20, 2.0, 1, 0, "a", "pass", 1, 2, 40.0, 30.0, 45.0, 30.0),
         (30, 3.0, 1, 0, "a", "pass_lost", 2, -1, 45.0, 30.0, 60.0, 30.0),
         (31, 3.1, 1, 1, "b", "recovery", 3, -1, 45.0, 38.0, np.nan, np.nan),
         (40, 4.0, 1, 1, "b", "pass", 3, 4, 45.0, 38.0, 50.0, 38.0),
         (50, 5.0, 1, 1, "b", "loss", 4, -1, 50.0, 38.0, np.nan, np.nan),
         (50, 5.0, 1, 2, "a", "recovery", 5, -1, 55.0, 30.0, np.nan, np.nan),
         (90, 9.0, 2, 3, "a", "box_entry", 5, -1, 90.0, 34.0, np.nan, np.nan)],
        columns=events.EVENT_COLS)
    seq = pd.DataFrame(
        [(0, "a", 1, 0, 30, 0.0, 3.0, "unknown", "loss", 20, 30, 45, 30, 45, 2),
         (1, "b", 1, 31, 50, 3.1, 5.0, "recovery", "loss", 45, 38, 50, 38, 50, 1),
         (2, "a", 1, 50, 80, 5.0, 8.0, "recovery", "dead_ball", 55, 30, 60, 30, 60, 0),
         (3, "a", 2, 85, 95, 8.5, 9.5, "restart", "radar_gap", 80, 34, 90, 34, 90, 0)],
        columns=events.SEQ_COLS)
    ctx = pd.DataFrame({"frame": np.arange(100), "half": np.r_[np.ones(80, int), np.full(20, 2)],
                        "a_left": True})
    tm = events.team_metrics(ev, seq, ctx)
    assert list(tm.columns) == ["team", "half", "phase", "metric", "value"]
    assert len(tm) == 2 * 3 * len(events.METRICS)
    assert set(tm["phase"]) == {"all"}
    v = tm.set_index(["team", "half", "metric"])["value"]
    assert v[("a", 0, "passes")] == 3
    assert v[("a", 0, "passes_completed")] == 2
    assert v[("a", 0, "pass_accuracy")] == pytest.approx(2 / 3)
    assert v[("a", 0, "progressive_passes")] == 0      # 20 -> 40 ends before halfway
    assert v[("b", 0, "losses")] == 1
    assert v[("a", 0, "losses")] == 1
    assert v[("a", 0, "counterpress")] == 1.0          # lost at 3.0 s, won back at 5.0 s
    assert v[("b", 0, "counterpress")] == 0.0
    assert v[("a", 0, "recovery_x")] == 55.0
    assert v[("a", 0, "sequences")] == 3
    assert v[("a", 1, "sequences")] == 2
    assert v[("a", 2, "box_entries")] == 1
    assert v[("a", 0, "seq_passes")] == pytest.approx(2 / 3)
    assert v[("a", 0, "seq_s")] == pytest.approx((3.0 + 3.0 + 1.0) / 3)
    # b passes in its own 60 % (x < 63): 1; a recoveries at x >= 42: 1.
    assert v[("a", 0, "ppda")] == 1.0
    assert np.isnan(v[("b", 2, "pass_accuracy")])
    assert v[("a", 0, "fast_breaks")] == 0           # its box entry came after a restart


def test_fast_breaks_count_recoveries_reaching_the_box_within_15_s():
    def seq(k, how, t0):
        return (k, "a", 1, 0, 0, t0, t0 + 30, how, "loss", 30, 34, 90, 34, 90, 0)

    def entry(k, t):
        return (0, t, 1, k, "a", "box_entry", 0, -1, 89.0, 34.0, np.nan, np.nan)

    s = pd.DataFrame([seq(0, "recovery", 0.0), seq(1, "recovery", 100.0), seq(2, "restart", 200.0),
                      seq(3, "recovery", 300.0)], columns=events.SEQ_COLS)
    e = pd.DataFrame([entry(0, 14.0), entry(1, 116.0), entry(2, 205.0)], columns=events.EVENT_COLS)
    none = pd.DataFrame(columns=events.EVENT_COLS)
    assert events.team_values(e, none, s, np.array([]))["fast_breaks"] == 1
    assert events.team_values(none, none, s.iloc[:0], np.array([]))["fast_breaks"] == 0
