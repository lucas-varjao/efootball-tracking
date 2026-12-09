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

import pandas as pd

from . import banners, cards, hud, postmatch
from .gamestats import Screen
from .lineup import Detected
from .lineup_roles import pitch_xy
from .metrics import HEAT_CELL
from .recordings import Recording
from .report import Report

DB = Path("data/efb.sqlite")
SCHEMA_VERSION = 8

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()
# Columns schema.sql has that a file from before their version lacks: (table, column, declaration).
ADDED_COLUMNS = [("lineups", "fluid", "INTEGER CHECK (fluid IN (0, 1))"),
                 ("matches", "extra_start_s", "REAL")]
# Tables whose CHECK on half lacked extra time (3) before version 7.
HALF_TABLES = ("phases", "possession", "sequences", "events", "team_metrics", "frames")


def _rebuild_changed(con: sqlite3.Connection, tables: Sequence[str]) -> None:
    """Rebuild the `tables` whose definition differs from schema.sql's, keeping
    their rows: SQLite cannot alter a CHECK, so each is created anew, filled,
    dropped and renamed, with foreign keys off (the rows stay as they were)."""
    mem = sqlite3.connect(":memory:")
    mem.executescript(SCHEMA)
    want = dict(mem.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall())
    mem.close()
    have = dict(con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall())
    stale = [t for t in tables if have.get(t) != want[t]]
    if not stale:
        return
    con.execute("PRAGMA foreign_keys = OFF")
    con.execute("BEGIN IMMEDIATE")
    try:
        for t in stale:
            con.execute(want[t].replace(f"CREATE TABLE {t} (", f"CREATE TABLE {t}_new (", 1))
            con.execute(f"INSERT INTO {t}_new SELECT * FROM {t}")
            con.execute(f"DROP TABLE {t}")
            con.execute(f"ALTER TABLE {t}_new RENAME TO {t}")
        if broken := con.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError(f"foreign keys broken by the rebuild: {broken[:5]}")
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        con.execute("PRAGMA foreign_keys = ON")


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
    # Older versions lack tables, which the CREATE ... IF NOT EXISTS below adds, and
    # the columns of ADDED_COLUMNS.
    con.executescript(SCHEMA)
    for table, column, decl in ADDED_COLUMNS:
        if column not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    if version < 7:
        _rebuild_changed(con, HALF_TABLES)
    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return con


def _none(v):
    return None if v is None or math.isnan(v) else v      # NaN -> NULL


def save(con: sqlite3.Connection, rec: Recording, rep: Report, duration_s: float,
         screens: Sequence[Screen] = (), lineups: Detected | None = None,
         clock: Sequence[hud.Read] = (), seen: dict[tuple[str, int], cards.Seen] | None = None,
         on_screen: banners.Found | None = None, after: postmatch.Found | None = None) -> None:
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("DELETE FROM matches WHERE id = ?", (rec.id,))
        con.execute("INSERT INTO matches (id, fps, duration_s, half2_start_s, heat_cell_m, processed_at, "
                    "extra_start_s) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (rec.id, rep.fps, duration_s, rep.half2_start_s, HEAT_CELL,
                     datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"), rep.extra_start_s))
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
            _save_lineups(con, rec.id, lineups, seen or {})
        _save_v4(con, rec.id, rep, clock)
        _save_screens(con, rec.id, on_screen or banners.Found(), after or postmatch.Found())
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def _opt(v):
    """NaN / pandas NA -> NULL, numpy scalars -> Python."""
    if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def _save_v4(con: sqlite3.Connection, match_id: str, rep: Report, clock: Sequence[hud.Read]) -> None:
    con.executemany("INSERT INTO clock VALUES (?, ?, ?, ?, ?)",
                    [(match_id, r.t, r.game_s, r.home, r.away) for r in clock])
    con.executemany("INSERT INTO sequences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (match_id, int(s.seq), s.team, int(s.half), float(s.t_start), float(s.t_end), s.start_how,
         s.end_how, float(s.start_x), float(s.start_y), float(s.end_x), float(s.end_y), float(s.max_x),
         int(s.passes)) for s in rep.sequences.itertuples()])
    ev = rep.events.sort_values("t_s", kind="stable")
    con.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (match_id, i, float(e.t_s), int(e.half), _opt(e.seq), e.team, e.type, _opt(e.role), _opt(e.to_role),
         _opt(e.x), _opt(e.y), _opt(e.end_x), _opt(e.end_y)) for i, e in enumerate(ev.itertuples())])
    con.executemany("INSERT INTO team_metrics VALUES (?, ?, ?, ?, ?, ?)", [
        (match_id, m.team, int(m.half), m.phase, m.metric, float(m.value))
        for m in rep.team_metrics.itertuples() if not math.isnan(m.value)])
    sh = rep.shots.sort_values("t_s", kind="stable")
    con.executemany("INSERT INTO shots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (match_id, i, float(s.t_s), int(s.half), _opt(s.seq), s.team, _opt(s.role), float(s.x), float(s.y),
         _opt(s.end_x), _opt(s.end_y), s.outcome, float(s.xg)) for i, s in enumerate(sh.itertuples())])
    con.executemany("INSERT INTO state_metrics VALUES (?, ?, ?, ?, ?, ?)", [
        (match_id, m.team, m.state, m.phase, m.metric, float(m.value))
        for m in rep.state_metrics.itertuples() if not math.isnan(m.value)])
    con.executemany("INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        (match_id, float(f.t_s), int(f.half), f.possession, int(f.dead), _opt(f.ball_x), _opt(f.ball_y),
         f.players) for f in rep.frames.itertuples()])


def _save_lineups(con: sqlite3.Connection, match_id: str, det: Detected,
                  seen: dict[tuple[str, int], cards.Seen]) -> None:
    for t in det.teams.values():
        con.execute("""INSERT INTO lineups (match_id, team, coach, coach_image, style, layout, formation,
                       formation_attack, formation_defence, fluid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (match_id, t.team, t.coach, t.coach_image or None, t.style, t.tab,
                     t.formations.get(t.tab) or None, t.formations.get("attack") or None,
                     t.formations.get("defence") or None, int(t.fluid)))
        con.executemany("INSERT INTO lineup_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (match_id, t.team, i + 1, c.position, c.name, c.number, c.rating, *pitch_xy(c), c.role,
             c.image or None) for i, c in enumerate(t.cards)])
        con.executemany("INSERT INTO lineup_layouts VALUES (?, ?, ?, ?, ?, ?)", [
            (match_id, t.team, i + 1, layout, *pitch_xy(c, layout))
            for i, c in enumerate(t.cards) for layout in sorted(c.at)])
    images = {(t.team, i + 1): c.image for t in det.teams.values() for i, c in enumerate(t.cards) if c.image}
    ids = cards.assign(con, match_id, seen, images)
    con.executemany("INSERT INTO lineup_cards VALUES (?, ?, ?, ?, ?)",
                    [(match_id, team, idx, cid, d) for (team, idx), (cid, d) in ids.items()])
    for (team, idx), (cid, d) in ids.items():
        det.teams[team].cards[idx - 1].card_id, det.teams[team].cards[idx - 1].card_distance = cid, d
    con.executemany("INSERT INTO lineup_instructions VALUES (?, ?, ?, ?)",
                    [(match_id, s.slot, s.instruction, s.player) for s in det.slots])
    con.executemany("INSERT OR IGNORE INTO lineup_changes VALUES (?, ?, ?, ?, ?)",
                    [(match_id, c.t, c.team, c.what, c.value) for c in det.changes])


def _save_screens(con: sqlite3.Connection, match_id: str, on_screen: banners.Found,
                  after: postmatch.Found) -> None:
    con.executemany("INSERT INTO substitutions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        (match_id, i, s.t, s.game_s, s.team, s.player_out, s.player_in, s.role)
        for i, s in enumerate(sorted(on_screen.substitutions, key=lambda s: s.t))])
    con.executemany("INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?)", [
        (match_id, i, n.t, n.game_s, n.kind, n.team, n.player)
        for i, n in enumerate(sorted(on_screen.incidents, key=lambda n: n.t))])
    idx: dict[str, int] = {}
    rows = []
    for r in after.ratings:
        idx[r.team] = idx.get(r.team, 0) + 1
        rows.append((match_id, r.team, idx[r.team], r.number, r.name, r.rating, int(r.motm)))
    con.executemany("INSERT INTO player_ratings VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    con.executemany("INSERT INTO goal_scorers VALUES (?, ?, ?, ?, ?, ?)", [
        (match_id, i, g.team, g.t, g.minute, g.scorer) for i, g in enumerate(after.scorers)])
