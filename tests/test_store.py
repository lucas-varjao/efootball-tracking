"""The report store's schema upgrade in place."""

import sqlite3

from efootball_tracking import store

# lineups as version 5 created it, before `fluid`.
V5_LINEUPS = """CREATE TABLE lineups (
    match_id TEXT NOT NULL, team TEXT NOT NULL, coach TEXT, coach_image TEXT, style TEXT,
    layout TEXT NOT NULL CHECK (layout IN ('attack', 'defence', '')), formation TEXT,
    formation_attack TEXT, formation_defence TEXT, PRIMARY KEY (match_id, team)) STRICT"""


def test_connect_adds_the_columns_of_newer_versions(tmp_path):
    path = tmp_path / "efb.sqlite"
    con = sqlite3.connect(path)
    con.execute(V5_LINEUPS)
    con.execute("INSERT INTO lineups VALUES ('m', 'a', NULL, NULL, NULL, '', '4-3-3', NULL, NULL)")
    con.execute("PRAGMA user_version = 5")
    con.commit()
    con.close()

    con = store.connect(path)
    assert con.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION
    assert con.execute("SELECT formation, fluid FROM lineups").fetchall() == [("4-3-3", None)]
    con.close()
    store.connect(path).close()          # again: nothing left to add


def _v6(path):
    """A version 6 file: today's schema with the CHECKs on half of before extra
    time, without matches.extra_start_s, and one match in it."""
    old = (store.SCHEMA.replace("CHECK (half IN (0, 1, 2, 3))", "CHECK (half IN (0, 1, 2))")
           .replace("CHECK (half IN (1, 2, 3))", "CHECK (half IN (1, 2))")
           .replace("processed_at  TEXT NOT NULL,", "processed_at  TEXT NOT NULL")
           .replace("    extra_start_s REAL                 -- version 7: extra time's start, NULL without it\n", ""))
    assert old != store.SCHEMA
    con = sqlite3.connect(path)
    con.executescript(old)
    con.executescript("""
        INSERT INTO matches VALUES ('m', 60, 900, 450, 5, '2026-12-06T00:00:00Z');
        INSERT INTO teams VALUES ('m', 'a', 'home', 'BAR', 'Barcelona', 'cyan', 'Lucas', NULL, NULL);
        INSERT INTO phases VALUES ('m', 'a', 1, 'all', '4-3-3', 400, 30, 40, 50, 1500, 45);
        INSERT INTO roles VALUES ('m', 'a', 1, 'all', 1, 0, 5, 34, '[]');
        INSERT INTO possession VALUES ('m', 0, 400, 380, 20);
        INSERT INTO frames VALUES ('m', 10, 1, 'a', 0, 50, 30, zeroblob(88));
        PRAGMA user_version = 6;""")
    con.commit()
    con.close()


def test_connect_lets_older_files_hold_extra_time(tmp_path):
    path = tmp_path / "efb.sqlite"
    _v6(path)
    con = store.connect(path)
    assert con.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION
    assert con.execute("SELECT id, extra_start_s FROM matches").fetchall() == [("m", None)]
    assert con.execute("SELECT formation FROM phases").fetchall() == [("4-3-3",)]
    assert con.execute("SELECT count(*) FROM frames").fetchone() == (1,)
    con.execute("INSERT INTO possession VALUES ('m', 3, 100, 90, 5)")
    con.execute("INSERT INTO phases VALUES ('m', 'a', 3, 'all', '4-4-2', 100, 30, 40, 50, 1500, 45)")
    con.execute("INSERT INTO frames VALUES ('m', 950, 3, 'b', 0, 50, 30, zeroblob(88))")
    # Foreign keys still hold: a role needs its phase, and deleting the match cascades.
    try:
        con.execute("INSERT INTO roles VALUES ('m', 'a', 2, 'all', 1, 0, 5, 34, '[]')")
        raise AssertionError("role without a phase accepted")
    except sqlite3.IntegrityError:
        pass
    con.execute("DELETE FROM matches")
    assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("phases", "roles", "possession", "frames")] == [0, 0, 0, 0]
    con.close()
    store.connect(path).close()          # again: nothing left to rebuild
