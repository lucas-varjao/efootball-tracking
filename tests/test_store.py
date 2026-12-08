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
