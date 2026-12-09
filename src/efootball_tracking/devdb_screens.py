"""Made-up rows for devdb of the screens read during and after a match:
substitutions and incidents (banners), player ratings and goal scorers (postmatch).

They follow what devdb already wrote for the match: the names come from its
lineup_players (substitutes get new names), the game minutes from its clock,
the scorers from its goal events, and the ratings exist only when the match has
a full-time screen, as on the recordings (the ratings screen follows it).
"""

import random
import sqlite3
from collections.abc import Sequence

import numpy as np

SUB_NAMES = ["Ribeiro", "Barbosa", "Teixeira", "Moreira", "Cardoso", "Mendes", "Freitas", "Vieira"]
SUBS = (1, 5)                   # substitutions per team
YELLOWS = (0, 3)                # per team
RED_SHARE, INJURY_SHARE = 0.06, 0.12     # matches with one
NO_SCORER_SHARE = 0.08          # goals whose scorer band was not read
NO_CLOCK_SHARE = 0.05           # banners read while the HUD was hidden
MAX_RATINGS = 13                # rows per team on the ratings screen's first page
HALF_S, FULL_S = 2700.0, 5400.0


class Squad:
    """Who is on the pitch for one team: (name, number, role) of each player."""

    def __init__(self, starters: Sequence[tuple[str, int | None, int | None]]) -> None:
        self.on = list(starters)
        self.all = list(starters)

    def swap(self, out: tuple, new: tuple) -> None:
        self.on[self.on.index(out)] = new
        self.all.append(new)


def _minute(game_s: float, half: int) -> str:
    """The game's minute mark: "29'", stoppage time as "45+1'" / "90+2'"."""
    end = HALF_S if half == 1 else FULL_S
    if game_s >= end:
        return f"{int(end // 60)}+{int((game_s - end) // 60) + 1}'"
    return f"{int(game_s // 60) + 1}'"


def _free_time(rnd: random.Random, lo: float, hi: float, gaps: Sequence[tuple[float, float]]) -> float:
    for _ in range(50):
        t = rnd.uniform(lo, hi)
        if not any(a - 2 <= t <= b for a, b in gaps):
            return round(t, 1)
    return round(lo, 1)


def _story(rnd: random.Random, squads: dict[str, Squad], duration: float, half2: float,
           gaps: Sequence[tuple[float, float]]) -> tuple[list[tuple], list[tuple]]:
    """(t, team, out, in) substitutions and (t, kind, team, player) incidents, in time order."""
    plan: list[tuple[float, str, str]] = []
    for team in "ab":
        for _ in range(rnd.randint(*SUBS)):
            at_break = rnd.random() < 0.2
            t = half2 + rnd.uniform(1, 8) if at_break else _free_time(rnd, half2 + 60, duration - 30, gaps)
            plan.append((t, team, "sub"))
        plan += [(_free_time(rnd, 60, duration - 20, gaps), team, "yellow") for _ in range(rnd.randint(*YELLOWS))]
    if rnd.random() < RED_SHARE:
        plan.append((_free_time(rnd, 300, duration - 60, gaps), rnd.choice("ab"), "red"))
    if rnd.random() < INJURY_SHARE:
        plan.append((_free_time(rnd, 120, duration - 120, gaps), rnd.choice("ab"), "injury"))
    subs, incidents = [], []
    sent_off: set[str] = set()
    n_in = {"a": 0, "b": 0}
    for t, team, what in sorted(plan):
        sq = squads[team]
        field = [p for p in sq.on if p[0] not in sent_off]
        if what == "sub":
            out = rnd.choice([p for p in field if p[2] != 1] or field)
            n_in[team] += 1
            new = (f"{rnd.choice(SUB_NAMES)} {11 + n_in[team]}", 11 + n_in[team], out[2])
            sq.swap(out, new)
            subs.append((t, team, out, new))
        elif what == "injury":
            p = rnd.choice(field)
            incidents.append((t, "injury", team, p[0]))
            incidents.append((min(duration - 5, t + rnd.uniform(15, 60)), "injury_back", team, p[0]))
        else:
            p = rnd.choice([p for p in field if p[2] != 1] or field)
            incidents.append((t, what, team, p[0]))
            if what == "red":
                sent_off.add(p[0])
    return subs, sorted(incidents)


def _scorers(rnd: random.Random, squads: dict[str, Squad], goals: Sequence[tuple[float, int, str]],
             game_at) -> list[tuple]:
    """(team, t, minute, scorer) of each goal whose band was read; forwards score the most."""
    rows = []
    for t, half, team in goals:
        if rnd.random() < NO_SCORER_SHARE:
            continue
        pool = [p for p in squads[team].all if p[2] != 1] or squads[team].all
        weights = [(p[2] or 6) ** 2 for p in pool]
        rows.append((team, t, _minute(game_at(t), half), rnd.choices(pool, weights)[0][0]))
    return rows


def _ratings(rnd: random.Random, squads: dict[str, Squad], scorers: list[tuple],
             score: dict[str, int]) -> list[tuple]:
    """(team, idx, number, name, rating, motm): starters then substitutes, half points from 4.5
    to 9.0, a goal adds a point, the winners a bit more; the star on the best rated player."""
    goals = {}
    for team, _, _, name in scorers:
        goals[team, name] = goals.get((team, name), 0) + 1
    rows = []
    for team in "ab":
        bonus = 0.5 if score[team] > score["b" if team == "a" else "a"] else 0.0
        for i, (name, number, _) in enumerate(squads[team].all[:MAX_RATINGS], start=1):
            r = 6.0 + bonus + goals.get((team, name), 0) + rnd.choice([-1.0, -0.5, -0.5, 0.0, 0.0, 0.0, 0.5, 1.0])
            rows.append([team, i, number, name, min(9.0, max(4.5, r)), 0])
    best = max(range(len(rows)), key=lambda i: (rows[i][4], -i))
    rows[best][5] = 1
    return [tuple(r) for r in rows]


def fill(con: sqlite3.Connection, mid: str, duration: float, half2: float, goals: Sequence[tuple[float, int, str]],
         gaps: Sequence[tuple[float, float]]) -> None:
    """Writes the substitutions, incidents, player_ratings and goal_scorers rows of one match.
    goals: (t, half, team) of its goal events; its lineups, clock and game screens are already in con."""
    rnd = random.Random(f"{mid}-screens")     # its own draws: the rest of the data stays as before
    squads = {t: Squad(con.execute("SELECT name, number, role FROM lineup_players WHERE match_id = ? AND team = ? "
                                   "ORDER BY idx", (mid, t)).fetchall()) for t in "ab"}
    clock = np.array(con.execute("SELECT t_s, game_s FROM clock WHERE match_id = ? ORDER BY t_s", (mid,)).fetchall())

    def game_at(t: float) -> float:
        return float(np.interp(t, clock[:, 0], clock[:, 1]))

    def game_or_none(t: float) -> float | None:
        return None if rnd.random() < NO_CLOCK_SHARE else round(game_at(t), 1)

    subs, incidents = _story(rnd, squads, duration, half2, gaps)
    con.executemany("INSERT INTO substitutions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        (mid, i, t, game_or_none(t), team, out[0], new[0], out[2]) for i, (t, team, out, new) in enumerate(subs)])
    con.executemany("INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?)", [
        (mid, i, t, game_or_none(t), kind, team, player) for i, (t, kind, team, player) in enumerate(incidents)])
    scorers = _scorers(rnd, squads, sorted(goals), game_at)
    con.executemany("INSERT INTO goal_scorers VALUES (?, ?, ?, ?, ?, ?)",
                    [(mid, i, *s) for i, s in enumerate(scorers)])
    if con.execute("SELECT 1 FROM game_screens WHERE match_id = ? AND moment = 'full'", (mid,)).fetchone():
        score = {t: sum(1 for _, _, g in goals if g == t) for t in "ab"}
        con.executemany("INSERT INTO player_ratings VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(mid, *r) for r in _ratings(rnd, squads, scorers, score)])
