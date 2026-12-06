"""SQLite store of match reports (data/efb.sqlite), read by the Go dashboard.

The Python pipeline is the only writer: a match is replaced as a whole (its
row is deleted, cascading to everything else, and written again) in one
write transaction. Times are seconds of the recording; half 0 = whole match.
"""

import json
import math
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from .gamestats import Screen
from .lineup import Detected, pitch_xy
from .metrics import HEAT_CELL
from .recordings import Recording
from .report import Report

DB = Path("data/efb.sqlite")
SCHEMA_VERSION = 4

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()

def connect(path: Path = DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, autocommit=True, timeout=5.0)
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 5000")
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA synchronous = NORMAL")
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError(f"{path} has schema version {version}, newer than {SCHEMA_VERSION}")
    # Older versions only lack tables: the CREATE ... IF NOT EXISTS below adds them.
    con.executescript(SCHEMA)
    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return con


def _none(v):
    return None if v is None or math.isnan(v) else v      # NaN -> NULL


def save(con: sqlite3.Connection, rec: Recording, rep: Report, duration_s: float,
         screens: Sequence[Screen] = (), lineups: Detected | None = None) -> None:
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("DELETE FROM matches WHERE id = ?", (rec.id,))
        con.execute("INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?)",
                    (rec.id, rep.fps, duration_s, rep.half2_start_s, HEAT_CELL,
                     datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")))
        con.executemany("INSERT INTO teams VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (rec.id, k, tm.side, tm.code, tm.name, tm.radar_colour, tm.played_by,
             tm.lineup_defence, tm.lineup_attack) for k, tm in rec.teams.items()])
        con.executemany("INSERT INTO phases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (rec.id, r.team, r.half, r.phase, r.label, r.seconds, r.line_height, r.length,
             r.width, r.area, r.centroid_x) for r in rep.phases.itertuples()])
        heat = {(h.team, h.half, h.phase, h.role): json.dumps(h.counts, separators=(",", ":"))
                for h in rep.heatmaps.itertuples()}
        con.executemany("INSERT INTO roles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (rec.id, r.team, r.half, r.phase, r.role, r.line, r.x, r.y,
             heat[(r.team, r.half, r.phase, r.role)]) for r in rep.roles.itertuples()])
        con.executemany("INSERT INTO windows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (rec.id, r.team, r.t_start, r.half, _none(r.possession), r.line_height, r.length,
             r.width, r.area, r.centroid_x) for r in rep.windows.itertuples()])
        con.executemany("INSERT INTO possession VALUES (?, ?, ?, ?, ?)", [
            (rec.id, r.half, r.a_s, r.b_s, r.unknown_s) for r in rep.possession.itertuples()])
        con.executemany("INSERT INTO quality VALUES (?, ?, ?)",
                        [(rec.id, k, float(v)) for k, v in rep.quality.items()])
        for s in screens:
            con.execute("INSERT INTO game_screens VALUES (?, ?, ?, ?, ?)",
                        (rec.id, s.moment, s.t, s.home_goals, s.away_goals))
            con.executemany("INSERT INTO game_stats VALUES (?, ?, ?, ?, ?, ?)", [
                (rec.id, s.moment, i, name, h, a) for i, (name, h, a) in enumerate(s.stats)])
        if lineups is not None:
            _save_lineups(con, rec.id, lineups)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def _save_lineups(con: sqlite3.Connection, match_id: str, det: Detected) -> None:
    for t in det.teams.values():
        con.execute("INSERT INTO lineups VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (match_id, t.team, t.coach, t.coach_image or None, t.style, t.tab,
                     t.formations.get(t.tab) or None, t.formations.get("attack") or None,
                     t.formations.get("defence") or None))
        con.executemany("INSERT INTO lineup_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (match_id, t.team, i + 1, c.position, c.name, c.number, c.rating, *pitch_xy(c), c.role,
             c.image or None) for i, c in enumerate(t.cards)])
    con.executemany("INSERT INTO lineup_instructions VALUES (?, ?, ?, ?)",
                    [(match_id, s.slot, s.instruction, s.player) for s in det.slots])
    con.executemany("INSERT OR IGNORE INTO lineup_changes VALUES (?, ?, ?, ?, ?)",
                    [(match_id, c.t, c.team, c.what, c.value) for c in det.changes])
