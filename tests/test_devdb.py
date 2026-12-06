import json
import sqlite3

from efootball_tracking import devdb, store
from efootball_tracking.metrics import HEAT_SHAPE

TABLES = ["matches", "teams", "phases", "roles", "windows", "possession", "quality", "game_screens",
          "game_stats", "lineups", "lineup_players", "lineup_instructions"]


def test_devdb_fills_every_table(tmp_path):
    db = tmp_path / "efb.sqlite"
    devdb.generate(db, matches=3)
    con = sqlite3.connect(db)
    assert con.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    for t in TABLES:
        assert con.execute(f"SELECT count(DISTINCT match_id) FROM {t}" if t != "matches"
                           else "SELECT count(*) FROM matches").fetchone()[0] == 3, t
    # 2 teams x 3 halves x 3 phases x 11 roles, each with a full heatmap.
    assert con.execute("SELECT count(*) FROM roles").fetchone()[0] == 3 * 2 * 3 * 3 * 11
    cells = json.loads(con.execute("SELECT heatmap FROM roles LIMIT 1").fetchone()[0])
    assert len(cells) == HEAT_SHAPE[0] * HEAT_SHAPE[1]


def test_devdb_same_seed_same_matches(tmp_path):
    rows = []
    for name in ("a.sqlite", "b.sqlite"):
        devdb.generate(tmp_path / name, matches=5, seed=7)
        con = sqlite3.connect(tmp_path / name)
        rows.append(con.execute("SELECT t.match_id, t.code, g.home_goals, g.away_goals FROM teams t "
                                "LEFT JOIN game_screens g ON g.match_id = t.match_id AND g.moment = 'full' "
                                "ORDER BY 1, 2").fetchall())
    assert rows[0] == rows[1]
