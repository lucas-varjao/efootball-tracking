import json
import re
import sqlite3
from itertools import pairwise

import numpy as np
import pytest

from efootball_tracking import devdb, events, gamestate, metrics, store, tactics
from efootball_tracking import shots as shots_mod
from efootball_tracking.metrics import HEAT_SHAPE

TABLES = ["matches", "teams", "phases", "roles", "windows", "possession", "quality", "game_screens",
          "game_stats", "lineups", "lineup_players", "lineup_instructions",
          "clock", "sequences", "events", "team_metrics", "shots", "state_metrics", "substitutions"]


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    db = tmp_path_factory.mktemp("devdb") / "efb.sqlite"
    devdb.generate(db, matches=6, seed=3)
    return sqlite3.connect(db)


def test_devdb_fills_every_table(tmp_path):
    db = tmp_path / "efb.sqlite"
    devdb.generate(db, matches=3)
    con = sqlite3.connect(db)
    assert con.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    for t in TABLES + ["frames"]:
        assert con.execute(f"SELECT count(DISTINCT match_id) FROM {t}" if t != "matches"
                           else "SELECT count(*) FROM matches").fetchone()[0] == 3, t
    # 2 teams x 3 halves x 3 phases x 11 roles, each with a full heatmap.
    assert con.execute("SELECT count(*) FROM roles").fetchone()[0] == 3 * 2 * 3 * 3 * 11
    cells = json.loads(con.execute("SELECT heatmap FROM roles LIMIT 1").fetchone()[0])
    assert len(cells) == HEAT_SHAPE[0] * HEAT_SHAPE[1]


def test_devdb_fluid_teams_have_both_layouts(con):
    fluid = con.execute("SELECT match_id, team FROM lineups WHERE fluid = 1").fetchall()
    assert fluid and con.execute("SELECT count(*) FROM lineups WHERE fluid = 0").fetchone()[0]
    for mid, team in fluid:
        assert con.execute("SELECT layout, count(*) FROM lineup_layouts WHERE match_id = ? AND team = ? "
                           "GROUP BY layout ORDER BY layout", (mid, team)).fetchall() == [
            ("attack", 11), ("defence", 11)]
    assert con.execute("SELECT count(*) FROM lineup_layouts l JOIN lineups USING (match_id, team) "
                       "WHERE fluid = 0").fetchone()[0] == 0


def test_devdb_same_seed_same_matches(tmp_path):
    rows = []
    for name in ("a.sqlite", "b.sqlite"):
        devdb.generate(tmp_path / name, matches=5, seed=7)
        con = sqlite3.connect(tmp_path / name)
        rows.append(con.execute("SELECT t.match_id, t.code, g.home_goals, g.away_goals FROM teams t "
                                "LEFT JOIN game_screens g ON g.match_id = t.match_id AND g.moment = 'full' "
                                "ORDER BY 1, 2").fetchall()
                    + [con.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3").fetchall()
                       for t in ("clock", "sequences", "events", "team_metrics", "frames", "shots",
                                 "state_metrics", "substitutions", "incidents", "player_ratings",
                                 "goal_scorers")])
    assert rows[0] == rows[1]


def test_devdb_frames_only_for_the_newest_matches(con):
    newest = [r[0] for r in con.execute("SELECT id FROM matches ORDER BY id DESC LIMIT 3")]
    assert sorted(r[0] for r in con.execute("SELECT DISTINCT match_id FROM frames")) == sorted(newest)
    mid = newest[0]
    duration, half2 = con.execute("SELECT duration_s, half2_start_s FROM matches WHERE id = ?", (mid,)).fetchone()
    ts = [r[0] for r in con.execute("SELECT t_s FROM frames WHERE match_id = ? ORDER BY t_s", (mid,))]
    assert len(ts) > 0.7 * duration * 10          # 10 Hz, minus the radar gaps (goal replays)
    assert all(0.099 < b - a < 0.101 for a, b in pairwise(ts) if b - a < 1)
    assert con.execute("SELECT count(*) FROM frames WHERE length(players) != 88").fetchone()[0] == 0
    halves = {t: h for t, h in con.execute("SELECT t_s, half FROM frames WHERE match_id = ?", (mid,))}
    assert all(h == (1 if t < half2 else 2) for t, h in halves.items())
    dead, poss = zip(*con.execute("SELECT dead, possession FROM frames WHERE match_id = ?", (mid,)))
    assert 0.02 < sum(dead) / len(dead) < 0.4
    assert {"a", "b"} <= set(poss) and all(p == "" for d, p in zip(dead, poss) if d)


def test_devdb_frames_players_move_smoothly_with_the_ball(con):
    mid = con.execute("SELECT id FROM matches ORDER BY id DESC LIMIT 1").fetchone()[0]
    rows = con.execute("SELECT t_s, ball_x, ball_y, players FROM frames WHERE match_id = ? AND t_s < 200 "
                       "ORDER BY t_s", (mid,)).fetchall()
    pl = np.stack([np.frombuffer(r[3], "<i2").reshape(22, 2) for r in rows]) / 10   # metres
    assert pl.min() >= 0 and pl[..., 0].max() <= 105 and pl[..., 1].max() <= 68
    step = np.abs(np.diff(pl, axis=0)).max(axis=(1, 2))
    contiguous = np.diff([r[0] for r in rows]) < 0.11    # not across a radar gap
    assert step[contiguous].max() < 1.0                 # under 10 m/s
    # The ball is with a player of the team in possession while a sequence runs.
    seqs = con.execute("SELECT team, t_start, t_end FROM sequences WHERE match_id = ? AND t_end < 200 "
                       "AND t_end - t_start > 4", (mid,)).fetchall()
    near = []
    for r in rows:
        if any(s[1] + 1 < r[0] < s[2] - 1 for s in seqs):
            p = np.frombuffer(r[3], "<i2").reshape(22, 2) / 10
            near.append(np.hypot(p[:, 0] - r[1], p[:, 1] - r[2]).min())
    assert near and np.median(near) < 1.5


def test_devdb_goals_match_the_score(con):
    sides = dict(con.execute("SELECT match_id || team, side FROM teams"))
    for mid, in con.execute("SELECT id FROM matches"):
        goals = {"home": [0, 0], "away": [0, 0]}
        for team, half in con.execute("SELECT team, half FROM events WHERE match_id = ? AND type = 'goal'", (mid,)):
            goals[sides[mid + team]][half - 1] += 1
        for moment, home, away in con.execute(
                "SELECT moment, home_goals, away_goals FROM game_screens WHERE match_id = ?", (mid,)):
            got = ([goals["home"][0], goals["away"][0]] if moment == "half"
                   else [sum(goals["home"]), sum(goals["away"])])
            assert got == [home, away], (mid, moment)
        last = con.execute("SELECT home_goals, away_goals FROM clock WHERE match_id = ? ORDER BY t_s DESC LIMIT 1",
                           (mid,)).fetchone()
        assert list(last) == [sum(goals["home"]), sum(goals["away"])]
        assert con.execute("SELECT count(*) FROM events WHERE match_id = ? AND type = 'goal' AND "
                           "(x IS NOT NULL OR y IS NOT NULL)", (mid,)).fetchone()[0] == 0


def test_devdb_clock_runs_a_game_faster_and_the_score_steps_at_goals(con):
    for mid, duration, half2 in con.execute("SELECT id, duration_s, half2_start_s FROM matches"):
        rows = con.execute("SELECT t_s, game_s, home_goals, away_goals FROM clock WHERE match_id = ? ORDER BY t_s",
                           (mid,)).fetchall()
        assert len(rows) > 0.7 * duration
        h1 = [r for r in rows if r[0] < half2]
        h2 = [r for r in rows if r[0] >= half2]
        for half in (h1, h2):
            assert all(b[1] > a[1] and b[2] >= a[2] and b[3] >= a[3] for a, b in pairwise(half))
        # stoppage time: each half runs past its end, and half 2 restarts at 45:00
        assert 2700 < h1[-1][1] < 3060 and 5400 < h2[-1][1] < 5760
        assert abs(h2[0][1] - 2700) < 60
        # the HUD is off for the goal replay: the new score shows at the first read after the gap
        goals = sorted(t for t, in con.execute("SELECT t_s FROM events WHERE match_id = ? AND type = 'goal'",
                                               (mid,)))
        steps = [(a[0], b[0]) for a, b in pairwise(rows) if b[2] + b[3] > a[2] + a[3]]
        assert len(steps) == len(goals)
        for g, (before, after) in zip(goals, steps):
            assert before <= g and 19 < after - g < 37


def test_devdb_radar_is_off_during_goal_replays(con):
    mid, = con.execute("SELECT match_id FROM frames GROUP BY 1 ORDER BY 1 DESC LIMIT 1").fetchone()
    ts = [t for t, in con.execute("SELECT t_s FROM frames WHERE match_id = ? ORDER BY t_s", (mid,))]
    holes = [(a, b) for a, b in pairwise(ts) if b - a > 15]
    goals = [t for t, in con.execute("SELECT t_s FROM events WHERE match_id = ? AND type = 'goal'", (mid,))]
    assert goals and len(holes) == len(goals)
    assert all(abs(a - g) < 0.2 and 20 <= b - a <= 36 for (a, b), g in zip(holes, sorted(goals)))


def test_devdb_every_loss_has_a_recovery_of_the_other_team(con):
    for mid, in con.execute("SELECT id FROM matches"):
        lost = con.execute("SELECT t_s, team FROM events WHERE match_id = ? AND type IN ('pass_lost', 'loss') "
                           "ORDER BY t_s", (mid,)).fetchall()
        won = con.execute("SELECT t_s, team FROM events WHERE match_id = ? AND type = 'recovery' ORDER BY t_s",
                          (mid,)).fetchall()
        assert [(t, "b" if team == "a" else "a") for t, team in lost] == won


def test_devdb_events_and_sequences_agree(con):
    for mid, in con.execute("SELECT id FROM matches"):
        seqs = {r[0]: r for r in con.execute(
            "SELECT seq, team, half, t_start, t_end, start_how, end_how, start_x, start_y, end_x, end_y, max_x, "
            "passes FROM sequences WHERE match_id = ?", (mid,))}
        assert sorted(seqs) == list(range(len(seqs)))
        assert all(a[3] <= a[4] <= b[3] for a, b in pairwise(seqs.values()) if a[2] == b[2])
        evs = con.execute("SELECT idx, t_s, half, seq, team, type, role, to_role, x, y, end_x, end_y FROM events "
                          "WHERE match_id = ? ORDER BY idx", (mid,)).fetchall()
        assert [e[0] for e in evs] == list(range(len(evs)))
        assert all(a[1] <= b[1] for a, b in pairwise(evs))
        passes = dict.fromkeys(seqs, 0)
        for idx, t, half, seq, team, kind, role, to_role, x, y, ex, ey in evs:
            s = seqs[seq]
            assert (s[1], s[2]) == (team, half) and s[3] <= t <= s[4]
            assert kind in (*events.TYPES, "goal")
            if kind == "goal":
                assert (x, y, role) == (None, None, None)
                continue
            assert role is not None and 0 <= x <= 105 and 0 <= y <= 68
            if kind == "pass":
                passes[seq] += 1
                assert to_role is not None and role != to_role and ex is not None and ey is not None
            elif kind == "pass_lost":
                assert to_role is None and ex is not None
            elif kind == "recovery":
                assert t == s[3] and s[5] == "recovery"
        for seq, s in seqs.items():
            assert s[12] == passes[seq]
            assert s[11] >= max(s[7], s[9])
            assert (s[6] == "loss") == (seq + 1 in seqs and seqs[seq + 1][5] == "recovery" and
                                        seqs[seq + 1][1] != s[1] and seqs[seq + 1][3] == s[4])


def test_devdb_pass_volume_is_plausible(con):
    for mid, in con.execute("SELECT id FROM matches"):
        for team in "ab":
            att, done = con.execute(
                "SELECT count(*), sum(type = 'pass') FROM events WHERE match_id = ? AND team = ? "
                "AND type IN ('pass', 'pass_lost')", (mid, team)).fetchone()
            assert 70 <= att <= 260 and 0.70 <= done / att <= 0.95, (mid, team, att, done)


def test_devdb_team_metrics_cover_every_name_and_phase(con):
    expected = {(name, "all") for name in events.METRICS}
    expected |= {(name, phase) for name, (phases, _) in tactics.METRICS.items() for phase in phases}
    for mid, in con.execute("SELECT id FROM matches"):
        for team in "ab":
            for half in (0, 1, 2):
                got = set(con.execute("SELECT metric, phase FROM team_metrics WHERE match_id = ? AND team = ? "
                                      "AND half = ?", (mid, team, half)))
                assert got == expected, (mid, team, half)
    values = dict(con.execute("SELECT metric || '/' || phase, avg(value) FROM team_metrics GROUP BY 1"))
    assert 0.75 < values["pass_accuracy/all"] < 0.95
    assert 0 < values["counterpress/all"] < 1 and 40 < values["recovery_x/all"] < 70
    assert 0.3 < values["space_share/all"] < 0.7 and 2 < values["gap_def_mid/all"] < 30
    for name in ("block_high", "block_mid", "block_low", "lane_left", "lane_centre", "field_tilt"):
        assert 0 <= values[f"{name}/{'out' if name.startswith('block') else 'in'}"] <= 1
    assert con.execute("SELECT count(*) FROM team_metrics WHERE value != value").fetchone()[0] == 0
    lanes = con.execute("SELECT sum(value) FROM team_metrics WHERE metric LIKE 'lane_%' GROUP BY match_id, team, half"
                        ).fetchall()
    assert all(abs(s[0] - 1) < 0.01 for s in lanes)


def test_devdb_shots_agree_with_goals_and_sequences(con):
    for mid, in con.execute("SELECT id FROM matches"):
        shots = con.execute("SELECT idx, t_s, half, seq, team, role, x, y, end_x, end_y, outcome, xg FROM shots "
                            "WHERE match_id = ? ORDER BY idx", (mid,)).fetchall()
        assert [s[0] for s in shots] == list(range(len(shots))) and shots
        assert all(a[1] <= b[1] for a, b in pairwise(shots))
        seqs = {r[0]: r[1:] for r in con.execute("SELECT seq, team, half, t_start, t_end FROM sequences "
                                                 "WHERE match_id = ?", (mid,))}
        for _, t, half, seq, team, role, x, y, ex, ey, outcome, xg in shots:
            assert outcome in shots_mod.OUTCOMES and 0.02 <= xg <= 0.6 and 2 <= role <= 11
            assert x >= events.SHOT_FROM_X and 0 <= y <= 68 and ex is not None and ey is not None
            if seq is not None:
                assert seqs[seq][:2] == (team, half) and seqs[seq][2] <= t <= seqs[seq][3]
        for team in "ab":
            goals = con.execute("SELECT count(*) FROM events WHERE match_id = ? AND team = ? AND type = 'goal'",
                                (mid, team)).fetchone()[0]
            assert sum(1 for s in shots if s[4] == team and s[10] == "goal") == goals
            assert sum(1 for s in shots if s[4] == team) >= goals + 2


def test_devdb_state_metrics_follow_the_goals(con):
    expected = {(name, "all") for name in events.METRICS} | {(gamestate.OPEN_PLAY_S, "all")}
    expected |= {(name, phase) for name, (phases, _) in tactics.METRICS.items() for phase in phases}
    expected |= {(name, phase) for name in metrics.METRICS for phase in ("all", "in", "out")}
    for mid, duration in con.execute("SELECT id, duration_s FROM matches"):
        goals = con.execute("SELECT t_s, team FROM events WHERE match_id = ? AND type = 'goal' ORDER BY t_s",
                            (mid,)).fetchall()
        totals = []
        for team in "ab":
            secs = dict(con.execute("SELECT state, value FROM state_metrics WHERE match_id = ? AND team = ? "
                                    "AND metric = ?", (mid, team, gamestate.OPEN_PLAY_S)))
            final = gamestate.state_of(duration, goals, team)
            assert secs.keys() <= {"ahead", "level", "behind"} and "level" in secs and final in secs, (mid, team)
            if not goals:
                assert secs.keys() == {"level"}
            totals.append(sum(secs.values()))
            for state in secs:
                got = set(con.execute("SELECT metric, phase FROM state_metrics WHERE match_id = ? "
                                      "AND team = ? AND state = ?", (mid, team, state)))
                assert got == expected, (mid, team, state)
        assert abs(totals[0] - totals[1]) < 1e-6 and 0.6 * duration < totals[0] < duration
    assert con.execute("SELECT count(*) FROM state_metrics WHERE value != value").fetchone()[0] == 0
    # Shares stay shares, and a team that is ahead sits deeper than when level.
    assert con.execute("SELECT count(*) FROM state_metrics WHERE value NOT BETWEEN 0 AND 1 AND "
                       "(metric LIKE 'block_%' OR metric LIKE 'lane_%' OR metric IN ('pass_accuracy', "
                       "'space_share', 'field_tilt'))").fetchone()[0] == 0
    deeper = con.execute("SELECT avg(a.value - l.value) FROM state_metrics a JOIN state_metrics l USING "
                         "(match_id, team, phase, metric) WHERE a.state = 'ahead' AND l.state = 'level' "
                         "AND metric = 'line_height' AND phase = 'out'").fetchone()[0]
    assert deeper is not None and deeper < 0


def _game_s(minute: str) -> tuple[int, int]:
    """The game-seconds range a minute mark covers: "29'" -> [1680, 1740), "45+2'" -> [2760, 2820)."""
    m = re.fullmatch(r"(\d+)(?:\+(\d+))?'", minute)
    assert m, minute
    lo = (int(m[1]) - 1) * 60 if m[2] is None else int(m[1]) * 60 + (int(m[2]) - 1) * 60
    return lo, lo + 60


def test_devdb_screens_follow_the_match(con):
    scorers_seen = ratings_seen = 0
    for mid, in con.execute("SELECT id FROM matches"):
        names = {t: {n: r for n, r in con.execute("SELECT name, role FROM lineup_players WHERE match_id = ? AND "
                                                    "team = ?", (mid, t))} for t in "ab"}
        on = {t: set(names[t]) for t in "ab"}
        subs = con.execute("SELECT idx, t_s, game_s, team, player_out, player_in, role FROM substitutions "
                           "WHERE match_id = ? ORDER BY idx", (mid,)).fetchall()
        assert [s[0] for s in subs] == list(range(len(subs))) and all(a[1] <= b[1] for a, b in pairwise(subs))
        for _, _, _, team, out, new, role in subs:
            assert out in on[team] and new not in names[team] and role == names[team][out], (mid, out)
            on[team] = on[team] - {out} | {new}
            names[team][new] = role
        for kind, team, player in con.execute("SELECT kind, team, player FROM incidents WHERE match_id = ?", (mid,)):
            assert player in names[team], (mid, kind, player)
        clock = np.array(con.execute("SELECT t_s, game_s FROM clock WHERE match_id = ? ORDER BY t_s", (mid,)).fetchall())
        goals = set(con.execute("SELECT t_s, team FROM events WHERE match_id = ? AND type = 'goal'", (mid,)))
        scorers = con.execute("SELECT idx, team, t_s, minute, scorer FROM goal_scorers WHERE match_id = ? "
                              "ORDER BY idx", (mid,)).fetchall()
        assert [s[0] for s in scorers] == list(range(len(scorers))) and len(scorers) <= len(goals)
        assert all(a[2] <= b[2] for a, b in pairwise(scorers))
        for _, team, t, minute, scorer in scorers:
            lo, hi = _game_s(minute)
            assert (t, team) in goals and scorer in names[team]
            assert lo <= np.interp(t, clock[:, 0], clock[:, 1]) < hi, (mid, t, minute)
        scorers_seen += len(scorers)
        ratings = con.execute("SELECT team, idx, number, name, rating, motm FROM player_ratings WHERE match_id = ? "
                              "ORDER BY team, idx", (mid,)).fetchall()
        full = con.execute("SELECT 1 FROM game_screens WHERE match_id = ? AND moment = 'full'", (mid,)).fetchone()
        if not full:
            assert ratings == []
            continue
        ratings_seen += 1
        for team in "ab":
            rows = [r for r in ratings if r[0] == team]
            assert [r[1] for r in rows] == list(range(1, len(rows) + 1)) and 11 <= len(rows) <= 13
            assert all(r[3] in names[team] and 4.5 <= r[4] <= 9 and r[4] * 2 == int(r[4] * 2) for r in rows)
        stars = [r for r in ratings if r[5]]
        assert len(stars) == 1 and stars[0][4] == max(r[4] for r in ratings)
    assert scorers_seen and ratings_seen
