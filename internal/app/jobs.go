package app

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"time"
)

// JobState is where a recording is in the processing queue.
type JobState string

const (
	Queued  JobState = "queued"
	Running JobState = "running"
	Done    JobState = "done"
	Failed  JobState = "failed"
	NoMatch JobState = "no_match" // the recording has no match (menus, a clip)
)

// Job is the processing of one recording (efb-match process).
type Job struct {
	MatchID    string   `json:"match_id"`
	Source     string   `json:"source"` // inbox file it came from ("" for a reprocess)
	State      JobState `json:"state"`
	Stage      string   `json:"stage"`   // last "@stage" of a running job
	Refresh    bool     `json:"refresh"` // extract and read everything again
	Notes      []string `json:"notes"`   // what the pipeline assumed; never null in JSON
	Log        string   `json:"log"`     // tail of the output
	QueuedAt   string   `json:"queued_at"`
	StartedAt  string   `json:"started_at"`  // "" before the start
	FinishedAt string   `json:"finished_at"` // "" until it ends
}

const jobColumns = `match_id, source, state, stage, refresh, notes, log, queued_at, started_at, finished_at`

func scanJob(r interface{ Scan(...any) error }) (Job, error) {
	var j Job
	var refresh int
	var notes string
	err := r.Scan(&j.MatchID, &j.Source, &j.State, &j.Stage, &refresh, &notes, &j.Log, &j.QueuedAt, &j.StartedAt, &j.FinishedAt)
	if err != nil {
		return Job{}, err
	}
	j.Refresh = refresh == 1
	if err := json.Unmarshal([]byte(notes), &j.Notes); err != nil || j.Notes == nil {
		j.Notes = []string{}
	}
	return j, nil
}

// Enqueue puts a recording in the queue, or back in it. A recording being
// processed cannot be queued again until it ends.
func (a *App) Enqueue(ctx context.Context, matchID, source string, refresh bool) error {
	if matchID == "" {
		return invalid("gravação sem id")
	}
	res, err := a.db.ExecContext(ctx, `
INSERT INTO jobs (match_id, source, state, refresh, queued_at) VALUES (?, ?, 'queued', ?, ?)
ON CONFLICT (match_id) DO UPDATE SET
    source = excluded.source, state = 'queued', stage = '', refresh = excluded.refresh, notes = '[]',
    log = '', queued_at = excluded.queued_at, started_at = '', finished_at = ''
WHERE jobs.state <> 'running'`, matchID, source, boolInt(refresh), formatTime(time.Now()))
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return invalid("a gravação %s já está sendo processada", matchID)
	}
	return nil
}

// Jobs lists the queue, the most recently queued first.
func (a *App) Jobs(ctx context.Context) ([]Job, error) {
	rows, err := a.db.QueryContext(ctx, `SELECT `+jobColumns+` FROM jobs ORDER BY queued_at DESC, match_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Job{}
	for rows.Next() {
		j, err := scanJob(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, j)
	}
	return out, rows.Err()
}

// Job returns one recording's job, or ErrNotFound.
func (a *App) Job(ctx context.Context, matchID string) (Job, error) {
	j, err := scanJob(a.db.QueryRowContext(ctx, `SELECT `+jobColumns+` FROM jobs WHERE match_id = ?`, matchID))
	if err == sql.ErrNoRows {
		return Job{}, fmt.Errorf("%w: processamento de %s", ErrNotFound, matchID)
	}
	return j, err
}

// StartNext marks the oldest queued job running and returns it; ok is false
// when the queue is empty.
func (a *App) StartNext(ctx context.Context) (j Job, ok bool, err error) {
	j, err = scanJob(a.db.QueryRowContext(ctx, `
UPDATE jobs SET state = 'running', stage = '', started_at = ?
WHERE match_id = (SELECT match_id FROM jobs WHERE state = 'queued' ORDER BY queued_at, match_id LIMIT 1)
RETURNING `+jobColumns, formatTime(time.Now())))
	if err == sql.ErrNoRows {
		return Job{}, false, nil
	}
	return j, err == nil, err
}

// SetStage records the stage a running job reached.
func (a *App) SetStage(ctx context.Context, matchID, stage string) error {
	_, err := a.db.ExecContext(ctx, `UPDATE jobs SET stage = ? WHERE match_id = ? AND state = 'running'`, stage, matchID)
	return err
}

// Finish ends a running job.
func (a *App) Finish(ctx context.Context, matchID string, state JobState, notes []string, log string) error {
	if state != Done && state != Failed && state != NoMatch {
		return fmt.Errorf("finish %s as %q", matchID, state)
	}
	if notes == nil {
		notes = []string{}
	}
	b, err := json.Marshal(notes)
	if err != nil {
		return err
	}
	_, err = a.db.ExecContext(ctx, `
UPDATE jobs SET state = ?, notes = ?, log = ?, finished_at = ? WHERE match_id = ? AND state = 'running'`,
		state, string(b), log, formatTime(time.Now()), matchID)
	return err
}

// RequeueRunning puts back in the queue the jobs a stopped dashboard left
// running (the pipeline is idempotent: running it again converges).
func (a *App) RequeueRunning(ctx context.Context) (int64, error) {
	res, err := a.db.ExecContext(ctx, `UPDATE jobs SET state = 'queued', stage = '' WHERE state = 'running'`)
	if err != nil {
		return 0, err
	}
	return res.RowsAffected()
}

// TeamFix corrects one side's team; "" keeps what was read.
type TeamFix struct {
	Code string `json:"code"`
	Name string `json:"name"`
}

// Corrections of what the pipeline read about a match (efb-match --meta).
type Corrections struct {
	OwnSide  string  `json:"own_side"` // "", "home" or "away": the side the user played
	Home     TeamFix `json:"home"`
	Away     TeamFix `json:"away"`
	Opponent string  `json:"opponent"` // who played the other side
}

// Empty reports whether nothing is corrected.
func (c Corrections) Empty() bool { return c == Corrections{} }

// Corrections returns a match's corrections (the zero value when none).
func (a *App) Corrections(ctx context.Context, matchID string) (Corrections, error) {
	var c Corrections
	err := a.db.QueryRowContext(ctx, `
SELECT own_side, home_code, home_name, away_code, away_name, opponent FROM corrections WHERE match_id = ?`,
		matchID).Scan(&c.OwnSide, &c.Home.Code, &c.Home.Name, &c.Away.Code, &c.Away.Name, &c.Opponent)
	if err == sql.ErrNoRows {
		return Corrections{}, nil
	}
	return c, err
}

// PutCorrections stores a match's corrections, replacing earlier ones.
func (a *App) PutCorrections(ctx context.Context, matchID string, c Corrections) error {
	if c.OwnSide != "" && c.OwnSide != "home" && c.OwnSide != "away" {
		return invalid("lado %q: use home ou away", c.OwnSide)
	}
	_, err := a.db.ExecContext(ctx, `
INSERT INTO corrections (match_id, own_side, home_code, home_name, away_code, away_name, opponent)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (match_id) DO UPDATE SET
    own_side = excluded.own_side, home_code = excluded.home_code, home_name = excluded.home_name,
    away_code = excluded.away_code, away_name = excluded.away_name, opponent = excluded.opponent`,
		matchID, c.OwnSide, c.Home.Code, c.Home.Name, c.Away.Code, c.Away.Name, c.Opponent)
	return err
}
