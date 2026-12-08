"""efb-match events-check: a stored match's detected passes and possession
against the game's own stats screens, per team and half.

The half-time screen covers half 1 and the full-time screen the match, so half 2
is their difference (when both screens were read): with extra time, the second
half and extra time together. Possession compares the radar's open-play share
with the game's percentages.
"""

import argparse
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .gamestats import POSSESSION, _norm

# Game stat names (normalized) -> event types that count toward them.
PASS_STATS = {"passes": ("pass", "pass_lost"), "passes certos": ("pass",)}
HALVES = {1: "1º tempo", 2: "2º tempo", 0: "jogo"}


@dataclass
class Row:
    half: int            # 1, 2 (with extra time, if any), or 0 for the match
    team: str            # "a" or "b"
    stat: str            # "passes", "passes certos", "posse de bola"
    game: float
    detected: float

    @property
    def error_pct(self) -> float | None:
        """Detected minus game, in percent of the game's (points for possession)."""
        if self.stat in POSSESSION:
            return self.detected - self.game
        return 100 * (self.detected - self.game) / self.game if self.game else None


def _game(con: sqlite3.Connection, match_id: str) -> dict[tuple[int, str], tuple[float, float]]:
    """(half, normalized stat) -> (home, away), half 2 derived from both screens."""
    out: dict[tuple[int, str], tuple[float, float]] = {}
    for moment, stat, home, away in con.execute(
            "SELECT moment, stat, home, away FROM game_stats WHERE match_id = ?", (match_id,)):
        out[(1 if moment == "half" else 0, _norm(stat))] = (home, away)
    for (half, stat), (home, away) in list(out.items()):
        if half == 0 and (h1 := out.get((1, stat))) and stat not in POSSESSION:
            out[(2, stat)] = (home - h1[0], away - h1[1])
    return out


def compare(con: sqlite3.Connection, match_id: str) -> list[Row]:
    sides = dict(con.execute("SELECT team, side FROM teams WHERE match_id = ?", (match_id,)).fetchall())
    if not sides:
        raise SystemExit(f"no match {match_id} in the database")
    game = _game(con, match_id)
    counts: dict[tuple[int, str, str], int] = {}
    for half, team, typ, n in con.execute(
            "SELECT half, team, type, count(*) FROM events WHERE match_id = ? GROUP BY 1, 2, 3", (match_id,)):
        for h in (min(half, 2), 0):           # extra time (3) counts with half 2, as the screens do
            counts[(h, team, typ)] = counts.get((h, team, typ), 0) + n
    poss = {h: (a, b) for h, a, b in con.execute(
        "SELECT half, a_s, b_s FROM possession WHERE match_id = ?", (match_id,))}
    rows = []
    for half in (1, 2, 0):
        for team, side in sorted(sides.items()):
            pick = 0 if side == "home" else 1
            for stat, types in PASS_STATS.items():
                if (g := game.get((half, stat))) is not None:
                    rows.append(Row(half, team, stat, g[pick], sum(counts.get((half, team, t), 0) for t in types)))
            g = next((game[(half, s)] for s in POSSESSION if (half, s) in game), None)
            if g is not None and sum(g) and half in poss and (known := sum(poss[half])):
                share = poss[half][0 if team == "a" else 1] / known
                rows.append(Row(half, team, POSSESSION[0], 100 * g[pick] / sum(g), 100 * share))
    return rows


def run(args: argparse.Namespace) -> None:
    with closing(sqlite3.connect(f"file:{Path(args.db)}?mode=ro", uri=True)) as con:
        codes = dict(con.execute("SELECT team, code FROM teams WHERE match_id = ?", (args.id,)).fetchall())
        rows = compare(con, args.id)
        extra = con.execute("SELECT 1 FROM events WHERE match_id = ? AND half = 3", (args.id,)).fetchone()
    halves = {**HALVES, 2: "2º+prorr."} if extra else HALVES
    if not rows:
        print(f"{args.id}: no stats screen with passes or possession to compare")
        return
    print(f"{'':10} {'time':10} {'estatística':15} {'jogo':>6} {'radar':>6} {'erro':>8}")
    for r in rows:
        err = r.error_pct
        unit = " pp" if r.stat in POSSESSION else " %"
        err_s = "—" if err is None else f"{err:+.1f}{unit}"
        print(f"{halves[r.half]:10} {codes.get(r.team, r.team):10} {r.stat:15} {r.game:6.0f} {r.detected:6.0f} "
              f"{err_s:>8}")
