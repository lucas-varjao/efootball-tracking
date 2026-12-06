-- Processing queue: one row per recording (a reprocess reuses it).
-- state: queued -> running -> done | failed | no_match; running goes back to
-- queued when the dashboard restarts mid-run.
CREATE TABLE jobs (
    match_id    TEXT PRIMARY KEY NOT NULL,
    source      TEXT NOT NULL DEFAULT '',
    state       TEXT NOT NULL CHECK (state IN ('queued', 'running', 'done', 'failed', 'no_match')),
    stage       TEXT NOT NULL DEFAULT '',
    refresh     INTEGER NOT NULL DEFAULT 0 CHECK (refresh IN (0, 1)),
    notes       TEXT NOT NULL DEFAULT '[]',
    log         TEXT NOT NULL DEFAULT '',
    queued_at   TEXT NOT NULL,
    started_at  TEXT NOT NULL DEFAULT '',
    finished_at TEXT NOT NULL DEFAULT ''
) STRICT;

CREATE INDEX jobs_queue ON jobs (state, queued_at);

-- Corrections of what the pipeline read about a match's teams; '' = keep it.
CREATE TABLE corrections (
    match_id  TEXT PRIMARY KEY NOT NULL,
    own_side  TEXT NOT NULL DEFAULT '' CHECK (own_side IN ('', 'home', 'away')),
    home_code TEXT NOT NULL DEFAULT '',
    home_name TEXT NOT NULL DEFAULT '',
    away_code TEXT NOT NULL DEFAULT '',
    away_name TEXT NOT NULL DEFAULT '',
    opponent  TEXT NOT NULL DEFAULT ''
) STRICT;
