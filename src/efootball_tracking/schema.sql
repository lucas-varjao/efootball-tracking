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

-- Version 3: the lineup screens and individual instructions (lineup.py), read by OCR.
-- Text is as the game shows it (pt-BR); images are paths under data/media.
CREATE TABLE IF NOT EXISTS lineups (
    match_id          TEXT NOT NULL,
    team              TEXT NOT NULL,
    coach             TEXT,
    coach_image       TEXT,
    style             TEXT,              -- team playing style ("Posse de bola")
    layout            TEXT NOT NULL CHECK (layout IN ('attack', 'defence', '')),  -- of the cards
    formation         TEXT,              -- of that layout
    formation_attack  TEXT,              -- labelled layouts, when seen (own team only)
    formation_defence TEXT,
    PRIMARY KEY (match_id, team),
    FOREIGN KEY (match_id, team) REFERENCES teams (match_id, team) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS lineup_players (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    idx      INTEGER NOT NULL,           -- goalkeeper first, then up the pitch
    position TEXT NOT NULL,              -- in-game abbreviation ("ZC"), '' when not read
    name     TEXT NOT NULL,
    number   INTEGER,                    -- from the "Titulares" list
    rating   INTEGER,
    x        REAL NOT NULL,              -- card on the lineup pitch: 0 left .. 1 right touchline
    y        REAL NOT NULL,              -- 0 own goal line .. 1 opponent's
    role     INTEGER CHECK (role BETWEEN 1 AND 11),   -- report role matched to the card
    image    TEXT,
    PRIMARY KEY (match_id, team, idx),
    FOREIGN KEY (match_id, team) REFERENCES lineups (match_id, team) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS lineup_instructions (
    match_id    TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    slot        TEXT NOT NULL CHECK (slot IN ('attack1', 'attack2', 'defence1', 'defence2')),
    instruction TEXT NOT NULL,           -- "Defensivo", "Marcação pressão", "Desligado"
    player      TEXT,                    -- chosen player, when its detail page was seen
    PRIMARY KEY (match_id, slot)
) STRICT;

-- Settings seen changed after kickoff (half-time, pauses), in time order.
CREATE TABLE IF NOT EXISTS lineup_changes (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    t_s      REAL NOT NULL,
    team     TEXT NOT NULL CHECK (team IN ('a', 'b')),
    what     TEXT NOT NULL,              -- style, formation[_attack|_defence], attack1..defence2,
                                         -- target:<instruction> (a new player for it)
    value    TEXT NOT NULL,
    PRIMARY KEY (match_id, t_s, team, what)
) STRICT;
