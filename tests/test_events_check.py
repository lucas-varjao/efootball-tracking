from pathlib import Path

import pytest

from efootball_tracking import events_check, store


def _db(tmp_path: Path):
    con = store.connect(tmp_path / "efb.sqlite")
    con.execute("INSERT INTO matches VALUES ('m', 60, 5400, 2700, 3, '2026-12-06T00:00:00Z', NULL)")
    # Team "a" plays away: the game's right-hand column.
    con.executemany("INSERT INTO teams (match_id, team, side, code, name, radar_colour, played_by) "
                    "VALUES ('m', ?, ?, ?, ?, '#fff', '')",
                    [("a", "away", "AVI", "Avi"), ("b", "home", "UDI", "Udi")])
    con.executemany("INSERT INTO game_screens VALUES ('m', ?, ?, 0, 0)", [("half", 2800.0), ("full", 5600.0)])
    con.executemany("INSERT INTO game_stats VALUES ('m', ?, ?, ?, ?, ?)", [
        ("half", 0, "Posse de bola", 40, 60), ("half", 1, "Passes", 100, 200), ("half", 2, "Passes certos", 80, 150),
        ("full", 0, "Posse de bola", 45, 55), ("full", 1, "Passes", 220, 380), ("full", 2, "Passes certos", 180, 300),
    ])
    con.executemany("INSERT INTO possession VALUES ('m', ?, ?, ?, 0)", [(0, 50.0, 50.0), (1, 66.0, 34.0)])
    events = [(1, "a", "pass")] * 180 + [(1, "a", "pass_lost")] * 30 + [(2, "a", "pass")] * 140 \
        + [(1, "b", "pass")] * 90 + [(1, "b", "loss")] * 5
    con.executemany("INSERT INTO events (match_id, idx, t_s, half, team, type) VALUES ('m', ?, ?, ?, ?, ?)",
                    [(i, float(i), h, t, ty) for i, (h, t, ty) in enumerate(events)])
    con.commit()
    return con


def test_compares_passes_and_possession_per_team_and_half(tmp_path):
    con = _db(tmp_path)
    rows = {(r.half, r.team, r.stat): r for r in events_check.compare(con, "m")}
    a1 = rows[(1, "a", "passes")]
    assert (a1.game, a1.detected) == (200, 210)               # away column; pass + pass_lost
    assert a1.error_pct == pytest.approx(5.0)
    assert rows[(1, "a", "passes certos")].detected == 180
    assert (rows[(2, "a", "passes")].game, rows[(2, "a", "passes")].detected) == (180, 140)   # full - half
    assert rows[(0, "a", "passes certos")].detected == 320
    assert rows[(1, "b", "passes")].detected == 90            # losses are not passes
    p = rows[(1, "a", "posse de bola")]
    assert (p.game, p.detected) == (60, 66) and p.error_pct == pytest.approx(6.0)
    assert (2, "a", "posse de bola") not in rows               # percentages do not subtract


def test_unknown_match_exits(tmp_path):
    with pytest.raises(SystemExit):
        events_check.compare(_db(tmp_path), "nope")
