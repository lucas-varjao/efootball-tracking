-- Match reports, written by store.py (Python) and read by the Go dashboard.
-- PRAGMA user_version = store.SCHEMA_VERSION. Changes are additive (CREATE ... IF NOT
-- EXISTS), so an older file is upgraded in place; anything else needs a rebuild.
-- Version 7 is the exception: extra time is half 3, and store.connect rebuilds the
-- tables whose CHECK on half predates it (store.HALF_TABLES).

CREATE TABLE IF NOT EXISTS matches (
    id            TEXT PRIMARY KEY,
    fps           REAL NOT NULL,
    duration_s    REAL NOT NULL,       -- recording time covered by radar frames
    half2_start_s REAL,                -- NULL when no side switch was found
    heat_cell_m   REAL NOT NULL,       -- heatmap cell side; the grid covers 105 x 68 m
    processed_at  TEXT NOT NULL,       -- ISO 8601, UTC
    extra_start_s REAL                 -- version 7: extra time's start, NULL without it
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
    half        INTEGER NOT NULL CHECK (half IN (0, 1, 2, 3)),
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
    half      INTEGER NOT NULL CHECK (half IN (0, 1, 2, 3)),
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
    formation_attack  TEXT,              -- labelled layouts (fluid formation), when seen
    formation_defence TEXT,
    fluid             INTEGER CHECK (fluid IN (0, 1)),  -- version 6; NULL in older rows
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

-- Version 4: game clock and score from the HUD (hud.py), dead ball and transitions
-- (states.py), possession sequences and ball events (events.py), extra team
-- metrics (tactics.py, events.py) and the tracks at 10 Hz for the replay.
-- Dead-ball time (from a stoppage to the restart) is left out of every
-- aggregate: phases, roles, windows and team_metrics count open play only.

-- HUD reads kept after cleaning (clock never runs back inside a half, scores
-- never drop). Game time between reads is interpolated by whoever needs it.
CREATE TABLE IF NOT EXISTS clock (
    match_id   TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    t_s        REAL NOT NULL,            -- recording time of the keyframe
    game_s     REAL NOT NULL,            -- game clock on the HUD in seconds ("45:00" = 2700)
    home_goals INTEGER NOT NULL,
    away_goals INTEGER NOT NULL,
    PRIMARY KEY (match_id, t_s)
) STRICT;

-- A possession sequence: one team in control of the ball in open play, from
-- winning it (or a restart) to losing it (or the ball going dead).
-- Positions are normalized for `team` (it attacks toward x = 105).
CREATE TABLE IF NOT EXISTS sequences (
    match_id  TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    seq       INTEGER NOT NULL,          -- 0.. in time order
    team      TEXT NOT NULL CHECK (team IN ('a', 'b')),
    half      INTEGER NOT NULL CHECK (half IN (1, 2, 3)),
    t_start   REAL NOT NULL,
    t_end     REAL NOT NULL,
    start_how TEXT NOT NULL CHECK (start_how IN ('recovery', 'restart', 'unknown')),
    end_how   TEXT NOT NULL CHECK (end_how IN ('loss', 'dead_ball', 'radar_gap')),
    start_x   REAL NOT NULL,
    start_y   REAL NOT NULL,
    end_x     REAL NOT NULL,
    end_y     REAL NOT NULL,
    max_x     REAL NOT NULL,             -- furthest the ball got toward the opponent's goal
    passes    INTEGER NOT NULL,          -- completed passes
    PRIMARY KEY (match_id, seq)
) STRICT;

-- Ball events, in time order. Positions normalized for `team`; role/to_role are
-- report roles (1 = goalkeeper), NULL when unknown. Goals come from the HUD and
-- have no position.
CREATE TABLE IF NOT EXISTS events (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,           -- 0.. in time order
    t_s      REAL NOT NULL,
    half     INTEGER NOT NULL CHECK (half IN (1, 2, 3)),
    seq      INTEGER,                    -- sequences.seq it belongs to
    team     TEXT NOT NULL CHECK (team IN ('a', 'b')),
    type     TEXT NOT NULL CHECK (type IN ('pass', 'pass_lost', 'loss', 'recovery',
                                           'final_third_entry', 'box_entry', 'goal')),
    role     INTEGER CHECK (role BETWEEN 1 AND 11),
    to_role  INTEGER CHECK (to_role BETWEEN 1 AND 11),   -- receiver of a pass
    x        REAL,
    y        REAL,
    end_x    REAL,                       -- where a pass was received / intercepted
    end_y    REAL,
    PRIMARY KEY (match_id, idx)
) STRICT;

-- Extra team metrics (names in tactics.METRICS and events.METRICS). phase:
-- 'all', 'in', 'out', 'trans_in' (just won the ball), 'trans_out' (just lost it).
CREATE TABLE IF NOT EXISTS team_metrics (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    half     INTEGER NOT NULL CHECK (half IN (0, 1, 2, 3)),
    phase    TEXT NOT NULL CHECK (phase IN ('all', 'in', 'out', 'trans_in', 'trans_out')),
    metric   TEXT NOT NULL,
    value    REAL NOT NULL,
    PRIMARY KEY (match_id, team, half, phase, metric),
    FOREIGN KEY (match_id, team) REFERENCES teams (match_id, team) ON DELETE CASCADE
) STRICT;

-- Tracks at 10 Hz, only frames with all 22 players. Coordinates are in team
-- "a"'s frame in both halves ("a" attacks toward x = 105, "b" toward 0).
-- players: 44 little-endian int16, decimetres: team "a" roles 1..11 as (x, y),
-- then team "b" roles 1..11.
CREATE TABLE IF NOT EXISTS frames (
    match_id   TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    t_s        REAL NOT NULL,
    half       INTEGER NOT NULL CHECK (half IN (1, 2, 3)),
    possession TEXT NOT NULL CHECK (possession IN ('a', 'b', '')),
    dead       INTEGER NOT NULL CHECK (dead IN (0, 1)),
    ball_x     REAL,
    ball_y     REAL,
    players    BLOB NOT NULL CHECK (length(players) = 88),
    PRIMARY KEY (match_id, t_s)
) STRICT, WITHOUT ROWID;

-- Version 5: card identity (cards.py). The registry outlives the matches it
-- came from: a match replaced or deleted keeps its cards and signatures, so a
-- card keeps its id (the dashboard's match sheets refer to it).
CREATE TABLE IF NOT EXISTS cards (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL,                 -- name read when it was first seen
    image TEXT                           -- its aligned crop then, under data/media
) STRICT;

-- The art of a card as seen in one match: 8-bit Lab, 60x90x3 (cards.SIG_SHAPE).
CREATE TABLE IF NOT EXISTS card_signatures (
    card_id   INTEGER NOT NULL REFERENCES cards (id),
    match_id  TEXT NOT NULL,             -- no foreign key: kept when the match goes
    signature BLOB NOT NULL,
    PRIMARY KEY (card_id, match_id)
) STRICT;

CREATE TABLE IF NOT EXISTS lineup_cards (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    idx      INTEGER NOT NULL,
    card_id  INTEGER NOT NULL REFERENCES cards (id),
    distance REAL,                       -- % of the art differing from the card; NULL when new here
    PRIMARY KEY (match_id, team, idx),
    FOREIGN KEY (match_id, team, idx) REFERENCES lineup_players (match_id, team, idx) ON DELETE CASCADE
) STRICT;

-- Version 6: fluid formation (lineup.py). A team with it lines up differently
-- with and without the ball; lineups.fluid says so (added to older files by
-- store.connect) and this table places each card on both layouts' pitches.
CREATE TABLE IF NOT EXISTS lineup_layouts (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    idx      INTEGER NOT NULL,
    layout   TEXT NOT NULL CHECK (layout IN ('attack', 'defence')),
    x        REAL NOT NULL,              -- as lineup_players.x / y, on that layout
    y        REAL NOT NULL,
    PRIMARY KEY (match_id, team, idx, layout),
    FOREIGN KEY (match_id, team, idx) REFERENCES lineup_players (match_id, team, idx) ON DELETE CASCADE
) STRICT;

-- Version 8: shots (shots.py), released toward the goal mouth from x >= events.SHOT_FROM_X.
CREATE TABLE IF NOT EXISTS shots (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,           -- 0.. in time order
    t_s      REAL NOT NULL,              -- release
    half     INTEGER NOT NULL CHECK (half IN (1, 2, 3)),
    seq      INTEGER,                    -- sequences.seq of the shooting team
    team     TEXT NOT NULL CHECK (team IN ('a', 'b')),
    role     INTEGER CHECK (role BETWEEN 1 AND 11),   -- shooter
    x        REAL NOT NULL,              -- release point, normalized for team (attacks toward x = 105)
    y        REAL NOT NULL,
    end_x    REAL,                       -- where the ball was stopped or last seen
    end_y    REAL,
    outcome  TEXT NOT NULL CHECK (outcome IN ('goal', 'saved', 'off', 'blocked')),
    xg       REAL NOT NULL CHECK (xg BETWEEN 0 AND 1),   -- chance of a goal from distance and angle
    PRIMARY KEY (match_id, idx)
) STRICT;

-- Version 8: team metrics by score state (gamestate.py), whole match only. The
-- state is this team's (ahead / level / behind) from the HUD goals; metric
-- names are team_metrics', the block metrics of metrics.METRICS (line_height,
-- length, width, area, centroid_x; phases all / in / out) and open_play_s
-- (phase 'all': open-play seconds in that state).
CREATE TABLE IF NOT EXISTS state_metrics (
    match_id TEXT NOT NULL,
    team     TEXT NOT NULL,
    state    TEXT NOT NULL CHECK (state IN ('ahead', 'level', 'behind')),
    phase    TEXT NOT NULL CHECK (phase IN ('all', 'in', 'out', 'trans_in', 'trans_out')),
    metric   TEXT NOT NULL,
    value    REAL NOT NULL,
    PRIMARY KEY (match_id, team, state, phase, metric),
    FOREIGN KEY (match_id, team) REFERENCES teams (match_id, team) ON DELETE CASCADE
) STRICT;

-- Version 8: in-play banners (banners.py), with the HUD clock when it was read.
-- A substitution takes effect at its banner; the player who comes on takes the
-- report role of the one who went off.
CREATE TABLE IF NOT EXISTS substitutions (
    match_id   TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx        INTEGER NOT NULL,           -- 0.. in time order
    t_s        REAL NOT NULL,              -- recording time of the banner
    game_s     REAL,                       -- HUD clock then; NULL when not read
    team       TEXT CHECK (team IN ('a', 'b')),          -- NULL when it could not be told
    player_out TEXT NOT NULL,
    player_in  TEXT NOT NULL,
    role       INTEGER CHECK (role BETWEEN 1 AND 11),    -- report role of player_out; NULL when unknown
    PRIMARY KEY (match_id, idx)
) STRICT;

CREATE TABLE IF NOT EXISTS incidents (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,             -- 0.. in time order
    t_s      REAL NOT NULL,
    game_s   REAL,
    kind     TEXT NOT NULL CHECK (kind IN ('yellow', 'red', 'injury', 'injury_back')),
    team     TEXT CHECK (team IN ('a', 'b')),
    player   TEXT NOT NULL,
    PRIMARY KEY (match_id, idx)
) STRICT;

-- Version 8: post-match screens (postmatch.py): the player ratings screen after
-- the full-time stats, and the goal scorers the game shows after each goal.
CREATE TABLE IF NOT EXISTS player_ratings (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    team     TEXT NOT NULL CHECK (team IN ('a', 'b')),
    idx      INTEGER NOT NULL,             -- row order on the screen
    number   INTEGER,                      -- shirt number
    name     TEXT NOT NULL,
    rating   REAL NOT NULL,
    motm     INTEGER NOT NULL CHECK (motm IN (0, 1)),   -- the star: player of the match
    PRIMARY KEY (match_id, team, idx)
) STRICT;

CREATE TABLE IF NOT EXISTS goal_scorers (
    match_id TEXT NOT NULL REFERENCES matches (id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,             -- 0.. in time order
    team     TEXT NOT NULL CHECK (team IN ('a', 'b')),
    t_s      REAL,                         -- recording time of the goal (its `goal` event); NULL when unknown
    minute   TEXT NOT NULL,                -- as the game shows it: "29'", "45+1'"
    scorer   TEXT NOT NULL,
    PRIMARY KEY (match_id, idx)
) STRICT;
