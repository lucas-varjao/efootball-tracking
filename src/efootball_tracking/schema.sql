-- Match reports, written by store.py (Python) and read by the Go dashboard.
-- PRAGMA user_version = store.SCHEMA_VERSION. Changes are additive (CREATE ... IF NOT
-- EXISTS), so an older file is upgraded in place; anything else needs a rebuild.

CREATE TABLE IF NOT EXISTS matches (
    id            TEXT PRIMARY KEY,
    fps           REAL NOT NULL,
    duration_s    REAL NOT NULL,       -- recording time covered by radar frames
    half2_start_s REAL,                -- NULL when no side switch was found
    heat_cell_m   REAL NOT NULL,       -- heatmap cell side; the grid covers 105 x 68 m
    processed_at  TEXT NOT NULL        -- ISO 8601, UTC
) STRICT;

CREATE TABLE IF NOT EXISTS teams (
    match_id       TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    team           TEXT NOT NULL CHECK (team IN ('a', 'b')),
    side           TEXT NOT NULL CHECK (side IN ('home', 'away')),
    code           TEXT NOT NULL,
    name           TEXT NOT NULL,
    radar_colour   TEXT NOT NULL,
    played_by      TEXT NOT NULL,
    lineup_defence TEXT,
    lineup_attack  TEXT,
    PRIMARY KEY (match_id, team)
) STRICT;

CREATE TABLE IF NOT EXISTS phases (
    match_id    TEXT NOT NULL,
    team        TEXT NOT NULL,
    half        INTEGER NOT NULL CHECK (half IN (0, 1, 2)),
    phase       TEXT NOT NULL CHECK (phase IN ('all', 'in', 'out')),
    formation   TEXT NOT NULL,
    seconds     REAL NOT NULL,
    line_height REAL NOT NULL,
    length      REAL NOT NULL,
    width       REAL NOT NULL,
    area        REAL NOT NULL,
    centroid_x  REAL NOT NULL,
    PRIMARY KEY (match_id, team, half, phase),
    FOREIGN KEY (match_id, team) REFERENCES teams (match_id, team) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS roles (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    half     INTEGER NOT NULL,
    phase    TEXT NOT NULL,
    role     INTEGER NOT NULL CHECK (role BETWEEN 1 AND 11),   -- 1 = goalkeeper
    line     INTEGER NOT NULL,                                 -- 0 = goalkeeper, then back to front
    x        REAL NOT NULL,                                    -- normalized: attacks toward x = 105
    y        REAL NOT NULL,
    heatmap  TEXT NOT NULL,                                    -- JSON seconds per 5 m cell, rows from y = 0
    PRIMARY KEY (match_id, team, half, phase, role),
    FOREIGN KEY (match_id, team, half, phase)
        REFERENCES phases (match_id, team, half, phase) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS windows (
    match_id    TEXT NOT NULL,
    team        TEXT NOT NULL,
    t_start     REAL NOT NULL,
    half        INTEGER NOT NULL,
    possession  REAL,                  -- share of the window's known possession, NULL if none
    line_height REAL NOT NULL,
    length      REAL NOT NULL,
    width       REAL NOT NULL,
    area        REAL NOT NULL,
    centroid_x  REAL NOT NULL,
    PRIMARY KEY (match_id, team, t_start),
    FOREIGN KEY (match_id, team) REFERENCES teams (match_id, team) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS possession (
    match_id  TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    half      INTEGER NOT NULL CHECK (half IN (0, 1, 2)),
    a_s       REAL NOT NULL,
    b_s       REAL NOT NULL,
    unknown_s REAL NOT NULL,
    PRIMARY KEY (match_id, half)
) STRICT;

CREATE TABLE IF NOT EXISTS quality (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    key      TEXT NOT NULL,
    value    REAL NOT NULL,
    PRIMARY KEY (match_id, key)
) STRICT;

-- Version 2: the game's own stats screens (gamestats.py), read by OCR.
CREATE TABLE IF NOT EXISTS game_screens (
    match_id   TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    moment     TEXT NOT NULL CHECK (moment IN ('half', 'full')),
    t_s        REAL NOT NULL,            -- where the screen is in the recording
    home_goals INTEGER,
    away_goals INTEGER,
    PRIMARY KEY (match_id, moment)
) STRICT;

CREATE TABLE IF NOT EXISTS game_stats (
    match_id TEXT NOT NULL,
    moment   TEXT NOT NULL,
    position INTEGER NOT NULL,           -- row order on the screen
    stat     TEXT NOT NULL,              -- as the game shows it ("Posse de bola")
    home     REAL NOT NULL,
    away     REAL NOT NULL,
    PRIMARY KEY (match_id, moment, position),
    FOREIGN KEY (match_id, moment) REFERENCES game_screens (match_id, moment) ON DELETE CASCADE
) STRICT;
