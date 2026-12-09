import numpy as np
import pandas as pd

from efootball_tracking import events, gamestate, metrics, tactics

GOALS = [(100.0, "b"), (150.0, "a")]


def test_state_of_before_and_after_a_goal():
    goals = [(100.0, "b")]
    assert gamestate.state_of(99.9, goals, "a") == "level"
    assert gamestate.state_of(100.0, goals, "a") == "behind"     # a goal counts from its time on
    assert gamestate.state_of(100.0, goals, "b") == "ahead"
    assert gamestate.state_of(500.0, goals, "b") == "ahead"


def test_state_of_equaliser_and_lead_changes():
    assert [gamestate.state_of(t, GOALS, "a") for t in (50, 120, 150, 200)] == ["level", "behind", "level", "level"]
    goals = [(10.0, "a"), (20.0, "a"), (30.0, "b"), (40.0, "b"), (50.0, "b")]
    assert [gamestate.state_of(t, goals, "a") for t in (5, 15, 25, 35, 45, 55)] == [
        "level", "ahead", "ahead", "ahead", "level", "behind"]


def test_state_of_without_goals_is_level():
    assert gamestate.state_of(123.0, [], "a") == "level"
    assert list(gamestate.states_of(np.array([0.0, 1.0]), [], "b")) == ["level", "level"]


def _frames(n: int):
    """One open-play frame per second: team's tactics value (behind_ball) is 3 before t = 100 and 6 after."""
    t = np.arange(n, dtype=float)
    values = {name: np.ones(n) for name in tactics.METRICS}
    values["behind_ball"] = np.where(t < 100, 3.0, 6.0)
    blk = {name: np.full(n, 10.0) for name in metrics.METRICS}
    blk["line_height"] = np.where(t < 100, 20.0, 40.0)
    return t, values, blk, np.full(n, "out"), np.full(n, np.inf)


def _events() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = [(10.0, "a", "pass", 10.0, 30.0), (20.0, "a", "pass", 10.0, 30.0), (30.0, "b", "pass", 50.0, 60.0),
            (120.0, "a", "pass_lost", 10.0, np.nan), (130.0, "b", "recovery", 60.0, np.nan)]
    ev = pd.DataFrame(rows, columns=["t", "team", "type", "x", "end_x"])
    ev["seq"] = [0, 0, 1, 2, 3]
    seqs = pd.DataFrame({"seq": [0, 1, 2], "team": ["a", "b", "a"], "t_start": [5.0, 25.0, 110.0],
                         "t_end": [15.0, 35.0, 125.0], "passes": [2, 1, 0],
                         "start_how": ["kickoff", "recovery", "pass_lost"]})
    return ev, seqs


def _get(df: pd.DataFrame, state: str, phase: str, metric: str) -> float:
    r = df[(df["state"] == state) & (df["phase"] == phase) & (df["metric"] == metric)]["value"]
    return float(r.iloc[0]) if len(r) else float("nan")


def test_by_state_splits_tactics_and_block_metrics_by_the_teams_state():
    ev, seqs = _events()
    a = gamestate.by_state("a", [(100.0, "b")], 1.0, *_frames(200), ev, seqs)
    b = gamestate.by_state("b", [(100.0, "b")], 1.0, *_frames(200), ev, seqs)
    assert set(a["state"]) == {"level", "behind"} and set(b["state"]) == {"level", "ahead"}
    assert _get(a, "level", "out", "behind_ball") == 3 and _get(a, "behind", "out", "behind_ball") == 6
    assert _get(b, "level", "out", "behind_ball") == 3 and _get(b, "ahead", "out", "behind_ball") == 6
    assert _get(a, "behind", "out", "line_height") == 40 and _get(a, "level", "all", "line_height") == 20
    assert np.isnan(_get(a, "level", "in", "line_height"))            # no possession frames
    assert np.isnan(_get(a, "level", "in", "behind_ball"))
    assert _get(a, "level", "all", "gap_def_mid") == 1 and _get(a, "level", "out", "line_height") == 20


def test_by_state_open_play_seconds_add_up_to_the_frames():
    t, values, blk, phase, since = _frames(200)
    keep = np.arange(200) % 2 == 0                                    # 100 frames at 0.5 Hz = 200 s of play
    ev, seqs = _events()
    df = gamestate.by_state("a", [(100.0, "b")], 0.5, t[keep], {k: v[keep] for k, v in values.items()},
                            {k: v[keep] for k, v in blk.items()}, phase[keep], since[keep], ev, seqs)
    assert {s: _get(df, s, "all", "open_play_s") for s in ("level", "behind")} == {"level": 100.0, "behind": 100.0}


def test_by_state_event_metrics_use_the_events_of_each_state():
    ev, seqs = _events()
    a = gamestate.by_state("a", [(100.0, "b")], 1.0, *_frames(200), ev, seqs)
    assert _get(a, "level", "all", "passes") == 2 and _get(a, "level", "all", "passes_completed") == 2
    assert _get(a, "behind", "all", "passes") == 1 and _get(a, "behind", "all", "passes_completed") == 0
    assert _get(a, "level", "all", "sequences") == 1 and _get(a, "behind", "all", "sequences") == 1
    assert _get(a, "level", "all", "seq_passes") == 2
    # b's recovery at t = 130 is in a's "behind" state, so it is not a's recovery but b's own, "ahead".
    b = gamestate.by_state("b", [(100.0, "b")], 1.0, *_frames(200), ev, seqs)
    assert _get(b, "ahead", "all", "recoveries") == 1 and _get(b, "level", "all", "recoveries") == 0
    assert set(a["metric"]) >= set(events.METRICS) | {gamestate.OPEN_PLAY_S}


def test_by_state_without_goals_is_all_level():
    ev, seqs = _events()
    df = gamestate.by_state("a", [], 1.0, *_frames(200), ev, seqs)
    assert set(df["state"]) == {"level"} and _get(df, "level", "all", "open_play_s") == 200
    assert _get(df, "level", "out", "behind_ball") == 4.5
