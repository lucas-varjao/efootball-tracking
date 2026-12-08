"""A report database of made-up matches, to work on the dashboard without recordings.

Every table the pipeline writes gets plausible rows (roles and heatmaps for each
half and phase, 5 s windows, the game's stats screens, lineups, instructions),
so every page of the dashboard has something to show. About one match in ten
has no full-time screen, the "no score" case. The version 4 tables (clock,
sequences, events, team metrics, and the 10 Hz tracks for the newest few matches)
come from devdb_tactics. The same seed gives the same database.
"""

import json
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from . import devdb_tactics, store
from .metrics import HEAT_CELL, HEAT_SHAPE, PITCH_M

FRAMES_MATCHES = 3

CLUBS = [("BAR", "Barcelona"), ("MUN", "Manchester United"), ("AVI", "Avispa Fukuoka"),
         ("UDI", "Udinese"), ("RMA", "Real Madrid"), ("FLA", "Flamengo"), ("PAL", "Palmeiras"),
         ("SAO", "São Paulo"), ("BAY", "Bayern de Munique"), ("JUV", "Juventus"),
         ("ARS", "Arsenal"), ("INT", "Inter de Milão")]
OPPONENTS = ["CPU", "CPU", "CPU", "Ana", "Pedro", "jogador"]
FORMATIONS = ["4-3-3", "4-2-3-1", "4-4-2", "3-5-2", "4-1-2-3", "4-2-1-3", "5-3-2"]
STYLES = ["Posse de bola", "Contra-ataque rápido", "Contra-ataque", "Por fora", "Passe longo"]
INSTRUCTIONS = ["Defensivo", "Marcação pressão", "Marcação individual", "Contra-ataque", "Desligado"]
STATS = ["Posse de bola", "Finalizações", "Chutes a gol", "Faltas", "Impedimentos", "Escanteios",
         "Cobranças de falta", "Passes", "Passes certos", "Cruzamentos", "Interceptações",
         "Desarmes", "Defesas"]
NAMES = ["Silva", "Santos", "Oliveira", "Souza", "Pereira", "Costa", "Rodrigues", "Almeida",
         "Nascimento", "Lima", "Araújo", "Fernandes", "Carvalho", "Gomes", "Martins", "Rocha"]
PHASE_SHIFT = {"all": 0.0, "in": 8.0, "out": -8.0}   # in possession the block sits higher

_cells_x = (np.arange(HEAT_SHAPE[1]) + 0.5) * HEAT_CELL
_cells_y = (np.arange(HEAT_SHAPE[0]) + 0.5) * HEAT_CELL


def shape(formation: str, phase: str) -> list[tuple[int, float, float]]:
    """(line, x, y) of roles 1..11, goalkeeper first, attacking toward x = 105."""
    lines = [int(n) for n in formation.split("-")]
    out = [(0, 5.0, PITCH_M[1] / 2)]
    for i, n in enumerate(lines):
        x = 28 + 44 * i / max(1, len(lines) - 1) + PHASE_SHIFT[phase]
        out += [(i + 1, x, PITCH_M[1] * (j + 1) / (n + 1)) for j in range(n)]
    return out


def heatmap(x: float, y: float, seconds: float) -> list[float]:
    """Seconds per cell, row-major from y = 0, as metrics.heatmap stores them."""
    g = np.exp(-((_cells_x[None, :] - x) ** 2 / 200 + (_cells_y[:, None] - y) ** 2 / 120))
    return [v or 0 for v in (g / g.sum() * seconds).round(1).ravel().tolist()]


def _match(con: sqlite3.Connection, rnd: random.Random, when: datetime, frames: bool) -> None:
    mid = when.strftime("%Y-%m-%d_%H-%M-%S")
    duration = rnd.uniform(880, 1000)
    half2 = duration / 2 + rnd.uniform(-20, 20)
    (ac, an), (bc, bn) = rnd.sample(CLUBS, 2)
    a_side = rnd.choice(["home", "away"])
    sides = {"a": a_side, "b": "away" if a_side == "home" else "home"}
    forms = {t: rnd.choice(FORMATIONS) for t in "ab"}
    con.execute("INSERT INTO matches VALUES (?, 60, ?, ?, ?, ?, NULL)",
                (mid, duration, half2, HEAT_CELL, (when + timedelta(minutes=20)).isoformat() + "Z"))
    con.executemany("INSERT INTO teams VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        (mid, "a", sides["a"], ac, an, "cyan", "Lucas", forms["a"], rnd.choice(FORMATIONS)),
        (mid, "b", sides["b"], bc, bn, "magenta", rnd.choice(OPPONENTS), None, None)])

    share = rnd.uniform(0.35, 0.65)    # team a's possession
    for team in "ab":
        own = share if team == "a" else 1 - share
        for half, secs in ((0, duration), (1, half2), (2, duration - half2)):
            for phase, part in (("all", 1.0), ("in", own), ("out", 1 - own)):
                pos = shape(forms[team], phase)
                xs, ys = [p[1] for p in pos[1:]], [p[2] for p in pos[1:]]
                con.execute("INSERT INTO phases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                    mid, team, half, phase, forms[team], secs * part, min(xs), max(xs) - min(xs),
                    max(ys) - min(ys), (max(xs) - min(xs)) * (max(ys) - min(ys)) * 0.7,
                    sum(xs) / len(xs)))
                con.executemany("INSERT INTO roles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                    (mid, team, half, phase, role, line, x, y,
                     json.dumps(heatmap(x, y, secs * part), separators=(",", ":")))
                    for role, (line, x, y) in enumerate(pos, start=1)])
        base = shape(forms[team], "all")[1:]
        line_h = min(p[1] for p in base)
        windows = []
        for t in np.arange(0, duration, 5.0):
            drift = rnd.uniform(-4, 4)
            poss = None if rnd.random() < 0.05 else min(1.0, max(0.0, rnd.gauss(own, 0.2)))
            windows.append((mid, team, float(t), 1 if t < half2 else 2, poss, line_h + drift,
                            44 + rnd.uniform(-5, 5), 40 + rnd.uniform(-6, 6),
                            1200 + rnd.uniform(-200, 200), 52 + drift))
        con.executemany("INSERT INTO windows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", windows)

    unknown = 0.04
    con.executemany("INSERT INTO possession VALUES (?, ?, ?, ?, ?)", [
        (mid, half, secs * share * (1 - unknown), secs * (1 - share) * (1 - unknown), secs * unknown)
        for half, secs in ((0, duration), (1, half2), (2, duration - half2))])

    goals = {s: rnd.choice([0, 0, 1, 1, 1, 2, 2, 3, 4]) for s in ("home", "away")}
    half_goals = {s: rnd.randint(0, g) for s, g in goals.items()}
    home_poss = round(100 * (share if sides["a"] == "home" else 1 - share))
    screens = [("half", half2 - 30, half_goals)]
    if rnd.random() > 0.1:
        screens.append(("full", duration + 20, goals))
    for moment, t, g in screens:
        con.execute("INSERT INTO game_screens VALUES (?, ?, ?, ?, ?)",
                    (mid, moment, t, g["home"], g["away"]))
        con.executemany("INSERT INTO game_stats VALUES (?, ?, ?, ?, ?, ?)", [
            (mid, moment, i, name, *((home_poss, 100 - home_poss) if i == 0
                                     else (rnd.randint(0, 12), rnd.randint(0, 12))))
            for i, name in enumerate(STATS)])

    error = rnd.uniform(-5, 5)
    con.executemany("INSERT INTO quality VALUES (?, ?, ?)", [(mid, k, v) for k, v in {
        "radar_frames": duration * 60 * 0.8, "analysed_s": duration * 0.8, "full_frames_share": 0.97,
        "observed_share": 0.9, "ball_share": 0.85, "possession_known_share": 1 - unknown,
        "segments": rnd.randint(8, 30), "tracking_s": rnd.uniform(20, 40),
        "analysis_s": rnd.uniform(5, 10), "possession_error_half": error,
        "possession_error_full": error / 2}.items()])

    fluid_rnd = random.Random(mid)      # its own draws: the rest of the data stays as before
    for team in "ab":
        # Fluid formation: mostly the own team; its cards are on the defence layout.
        fluid = fluid_rnd.random() < (0.8 if team == "a" else 0.3)
        attack = fluid_rnd.choice(FORMATIONS)
        con.execute("""INSERT INTO lineups (match_id, team, coach, style, layout, formation,
                       formation_attack, formation_defence, fluid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            mid, team, f"Técnico {rnd.choice(NAMES)}", rnd.choice(STYLES),
            "defence" if fluid else "", forms[team], attack if fluid else None,
            forms[team] if fluid else None, int(fluid)))
        players = []
        for i, (line, x, y) in enumerate(shape(forms[team], "all")):
            players.append((mid, team, i + 1, "GO" if line == 0 else rnd.choice(["ZC", "VOL", "MAT", "CA"]),
                            f"{rnd.choice(NAMES)} {i + 1}", i + 1, rnd.randint(70, 95),
                            y / PITCH_M[1], x / PITCH_M[0], i + 1, None))
        con.executemany("INSERT INTO lineup_players VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", players)
        if fluid:
            con.executemany("INSERT INTO lineup_layouts VALUES (?, ?, ?, ?, ?, ?)", [
                (mid, team, i + 1, layout, y / PITCH_M[1], x / PITCH_M[0])
                for layout, f, phase in (("defence", forms[team], "all"), ("attack", attack, "in"))
                for i, (_, x, y) in enumerate(shape(f, phase))])
        for p in players:       # one card per made-up name, so names repeat their card across matches
            row = con.execute("SELECT id FROM cards WHERE name = ?", (p[4],)).fetchone()
            card = row[0] if row else con.execute(
                "INSERT INTO cards (name) VALUES (?) RETURNING id", (p[4],)).fetchone()[0]
            con.execute("INSERT INTO lineup_cards VALUES (?, ?, ?, ?, ?)",
                        (mid, team, p[2], card, 0.5 if row else None))
    con.executemany("INSERT INTO lineup_instructions VALUES (?, ?, ?, ?)", [
        (mid, slot, rnd.choice(INSTRUCTIONS), None)
        for slot in ("attack1", "attack2", "defence1", "defence2")])

    team_of = {s: t for t, s in sides.items()}
    scored = [(half, team_of[s]) for s in ("home", "away")
              for half, n in ((1, half_goals[s]), (2, goals[s] - half_goals[s])) for _ in range(n)]
    spots = {t: np.array([p[1:] for p in shape(forms[t], "all")]) for t in "ab"}
    devdb_tactics.fill(con, random.Random(rnd.random()), mid, duration, half2, spots, share, scored,
                       sides, frames)


def generate(path: Path, matches: int = 300, seed: int = 1,
             last: datetime = datetime(2026, 12, 5, 22, 0), frames: int = FRAMES_MATCHES) -> None:
    """Writes path from scratch: matches made-up matches, newest at last, going back in time.
    Only the `frames` newest get the 10 Hz tracks (about 10 rows a second): they dominate the size."""
    path.unlink(missing_ok=True)
    for suffix in ("-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    rnd = random.Random(seed)
    con = store.connect(path)
    try:
        con.execute("BEGIN")
        when = last
        for i in range(matches):
            _match(con, rnd, when, i < frames)
            when -= timedelta(hours=rnd.randint(4, 40), minutes=rnd.randint(0, 59))
        con.execute("COMMIT")
    finally:
        con.close()
