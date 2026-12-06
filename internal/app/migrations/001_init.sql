CREATE TABLE catalog (
    kind        TEXT NOT NULL CHECK (kind IN ('team_style', 'player_style', 'position', 'instruction')),
    key         TEXT NOT NULL,
    name        TEXT NOT NULL,
    abbr        TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    grp         TEXT NOT NULL DEFAULT '',
    positions   TEXT NOT NULL DEFAULT '[]',
    target      TEXT NOT NULL DEFAULT '',
    active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    sort        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (kind, key)
) STRICT;

CREATE TABLE sheets (
    match_id      TEXT PRIMARY KEY NOT NULL,
    own_style     TEXT NOT NULL DEFAULT '',
    own_formation TEXT NOT NULL DEFAULT '',
    own_coach     TEXT NOT NULL DEFAULT '',
    opp_style     TEXT NOT NULL DEFAULT '',
    opp_formation TEXT NOT NULL DEFAULT '',
    opp_coach     TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    updated_at    TEXT NOT NULL
) STRICT;

CREATE TABLE sheet_players (
    match_id TEXT NOT NULL REFERENCES sheets (match_id) ON DELETE CASCADE,
    side     TEXT NOT NULL CHECK (side IN ('own', 'opp')),
    idx      INTEGER NOT NULL,
    name     TEXT NOT NULL DEFAULT '',
    number   INTEGER CHECK (number BETWEEN 1 AND 99),
    position TEXT NOT NULL DEFAULT '',
    style    TEXT NOT NULL DEFAULT '',
    starter  INTEGER NOT NULL DEFAULT 1 CHECK (starter IN (0, 1)),
    PRIMARY KEY (match_id, side, idx)
) STRICT;

CREATE TABLE sheet_instructions (
    match_id    TEXT NOT NULL REFERENCES sheets (match_id) ON DELETE CASCADE,
    slot        TEXT NOT NULL CHECK (slot IN ('attack1', 'attack2', 'defence1', 'defence2')),
    instruction TEXT NOT NULL,
    own_player  TEXT NOT NULL DEFAULT '',
    opp_player  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (match_id, slot)
) STRICT;
