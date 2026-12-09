// Package store reads the match reports that the Python pipeline writes to
// data/efb.sqlite (schema in src/efootball_tracking/schema.sql). The
// dashboard never writes: the database is opened read-only.
package store

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"

	_ "modernc.org/sqlite"
)

// SchemaVersion is the PRAGMA user_version this code reads (store.SCHEMA_VERSION in Python).
const SchemaVersion = 8

// ErrNotFound is returned for an unknown match id.
var ErrNotFound = errors.New("match not found")

type Store struct{ db *sql.DB }

// Open opens the database read-only and checks its schema version.
func Open(ctx context.Context, path string) (*Store, error) {
	q := url.Values{}
	q.Set("mode", "ro")
	q.Add("_pragma", "busy_timeout(5000)")
	q.Add("_pragma", "foreign_keys(1)")
	q.Set("_dqs", "0")
	db, err := sql.Open("sqlite", "file:"+(&url.URL{Path: path}).EscapedPath()+"?"+q.Encode())
	if err != nil {
		return nil, fmt.Errorf("open %s: %w", path, err)
	}
	var v int
	if err := db.QueryRowContext(ctx, "PRAGMA user_version").Scan(&v); err != nil {
		db.Close()
		return nil, fmt.Errorf("read schema version of %s: %w", path, err)
	}
	if v != SchemaVersion {
		db.Close()
		return nil, fmt.Errorf("%s has schema version %d, want %d (run efb-match build)", path, v, SchemaVersion)
	}
	return &Store{db: db}, nil
}

func (s *Store) Close() error { return s.db.Close() }

type Team struct {
	Team          string  `json:"team"`
	Side          string  `json:"side"`
	Code          string  `json:"code"`
	Name          string  `json:"name"`
	RadarColour   string  `json:"radar_colour"`
	PlayedBy      string  `json:"played_by"`
	LineupDefence *string `json:"lineup_defence"`
	LineupAttack  *string `json:"lineup_attack"`
}

type MatchSummary struct {
	ID          string  `json:"id"`
	DurationS   float64 `json:"duration_s"`
	ProcessedAt string  `json:"processed_at"`
	Teams       []Team  `json:"teams"`
	PossessionA float64 `json:"possession_a_s"`
	PossessionB float64 `json:"possession_b_s"`
	HomeGoals   *int    `json:"home_goals"` // from the full-time screen, else the HUD (ScoreSource)
	AwayGoals   *int    `json:"away_goals"`
	// "game" (full-time screen), "hud" (last HUD read: no full-time screen, as when the
	// opponent quits; the official score of a forfeit can differ) or "" (no score).
	ScoreSource string  `json:"score_source"`
	ExtraTime   bool    `json:"extra_time"` // the match went to extra time
	Result      *string `json:"result"`     // "win", "draw" or "loss" for team "a" (Lucas's); nil without a score
	// By team ("a", "b"): formation and team style from the lineup screens.
	Setup map[string]TeamSetup `json:"setup"`
	// By team: shots on target from the full-time stats screen; nil without it.
	ShotsOnTarget map[string]int `json:"shots_on_target"`
	// Who team "b" (the opponent of team "a", Lucas's) was across matches; nil when not identified.
	Opponent *Opponent `json:"opponent"`
}

// HUDScoreFrom is the game clock (s) the last HUD read must have reached to stand in
// for a missing full-time screen: the second half. A short clip gets no score.
const HUDScoreFrom = 45 * 60

// result is the outcome for team "a", whose side says which goals are its own.
func result(teams []Team, home, away *int) *string {
	if home == nil || away == nil {
		return nil
	}
	own, other := *home, *away
	for _, t := range teams {
		if t.Team == "a" && t.Side == "away" {
			own, other = other, own
		}
	}
	r := "draw"
	switch {
	case own > other:
		r = "win"
	case own < other:
		r = "loss"
	}
	return &r
}

// GameScreen is one of the game's own stats screens, read by OCR (gamestats.py).
type GameScreen struct {
	Moment    string     `json:"moment"` // "half" or "full"
	TS        float64    `json:"t_s"`
	HomeGoals *int       `json:"home_goals"`
	AwayGoals *int       `json:"away_goals"`
	Stats     []GameStat `json:"stats"`
}

type GameStat struct {
	Stat string  `json:"stat"`
	Home float64 `json:"home"`
	Away float64 `json:"away"`
}

type Match struct {
	ID          string   `json:"id"`
	FPS         float64  `json:"fps"`
	DurationS   float64  `json:"duration_s"`
	Half2StartS *float64 `json:"half2_start_s"`
	ExtraStartS *float64 `json:"extra_start_s"` // extra time's start; nil without it
	HeatCellM   float64  `json:"heat_cell_m"`
	ProcessedAt string   `json:"processed_at"`
}

// Metrics are the team block metrics (see metrics.py), in metres and m².
type Metrics struct {
	LineHeight float64 `json:"line_height"`
	Length     float64 `json:"length"`
	Width      float64 `json:"width"`
	Area       float64 `json:"area"`
	CentroidX  float64 `json:"centroid_x"`
}

type Phase struct {
	Team      string  `json:"team"`
	Half      int     `json:"half"`
	Phase     string  `json:"phase"`
	Formation string  `json:"formation"`
	Seconds   float64 `json:"seconds"`
	Metrics
}

type Role struct {
	Team  string  `json:"team"`
	Half  int     `json:"half"`
	Phase string  `json:"phase"`
	Role  int     `json:"role"`
	Line  int     `json:"line"`
	X     float64 `json:"x"`
	Y     float64 `json:"y"`
}

type Window struct {
	Team       string   `json:"team"`
	TStart     float64  `json:"t_start"`
	Half       int      `json:"half"`
	Possession *float64 `json:"possession"`
	Metrics
}

type Possession struct {
	Half     int     `json:"half"`
	AS       float64 `json:"a_s"`
	BS       float64 `json:"b_s"`
	UnknownS float64 `json:"unknown_s"`
}

type Report struct {
	Match        Match              `json:"match"`
	Teams        []Team             `json:"teams"`
	Phases       []Phase            `json:"phases"`
	Roles        []Role             `json:"roles"`
	Windows      []Window           `json:"windows"`
	Possession   []Possession       `json:"possession"`
	Quality      map[string]float64 `json:"quality"`
	Game         []GameScreen       `json:"game"`
	Lineups      Lineups            `json:"lineups"`
	Clock        []ClockRead        `json:"clock"`
	Sequences    []Sequence         `json:"sequences"`
	Events       []MatchEvent       `json:"events"`
	TeamMetrics  []TeamMetric       `json:"team_metrics"`
	Shots        []Shot             `json:"shots"`
	StateMetrics []StateMetric      `json:"state_metrics"`
	// In-play banners and post-match screens (screens.go).
	Substitutions []Substitution `json:"substitutions"`
	Incidents     []Incident     `json:"incidents"`
	Ratings       []PlayerRating `json:"ratings"`
	Scorers       []GoalScorer   `json:"scorers"`
}

type Heatmap struct {
	Role   int             `json:"role"`
	Counts json.RawMessage `json:"counts"` // seconds per cell, rows from y = 0, row-major
}

func (s *Store) teams(ctx context.Context, tx *sql.Tx, id string) ([]Team, error) {
	rows, err := tx.QueryContext(ctx, `SELECT team, side, code, name, radar_colour, played_by,
		lineup_defence, lineup_attack FROM teams WHERE match_id = ? ORDER BY team`, id)
	if err != nil {
		return nil, fmt.Errorf("query teams: %w", err)
	}
	defer rows.Close()
	var out []Team
	for rows.Next() {
		var t Team
		if err := rows.Scan(&t.Team, &t.Side, &t.Code, &t.Name, &t.RadarColour, &t.PlayedBy,
			&t.LineupDefence, &t.LineupAttack); err != nil {
			return nil, fmt.Errorf("scan team: %w", err)
		}
		out = append(out, t)
	}
	return out, rows.Err()
}

func (s *Store) readTx(ctx context.Context) (*sql.Tx, error) {
	tx, err := s.db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return nil, fmt.Errorf("begin: %w", err)
	}
	return tx, nil
}

// Matches lists the processed matches, newest recording first.
func (s *Store) Matches(ctx context.Context) ([]MatchSummary, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	// One row per team: a match comes as consecutive rows, its teams in order.
	// k: the last HUD read of each match (SQLite takes the bare columns from the max row).
	rows, err := tx.QueryContext(ctx, `SELECT m.id, m.duration_s, m.processed_at, m.extra_start_s IS NOT NULL,
		coalesce(p.a_s, 0), coalesce(p.b_s, 0), g.home_goals, g.away_goals,
		k.game_s, k.home_goals, k.away_goals,
		t.team, t.side, t.code, t.name, t.radar_colour, t.played_by, t.lineup_defence, t.lineup_attack
		FROM matches m
		JOIN teams t ON t.match_id = m.id
		LEFT JOIN possession p ON p.match_id = m.id AND p.half = 0
		LEFT JOIN game_screens g ON g.match_id = m.id AND g.moment = 'full'
		LEFT JOIN (SELECT match_id, max(t_s), game_s, home_goals, away_goals FROM clock GROUP BY match_id) k
			ON k.match_id = m.id
		ORDER BY m.id DESC, t.team`)
	if err != nil {
		return nil, fmt.Errorf("query matches: %w", err)
	}
	defer rows.Close()
	out := []MatchSummary{} // "[]", not null, when there is none
	for rows.Next() {
		var m MatchSummary
		var t Team
		var hudGameS *float64
		var hudHome, hudAway *int
		if err := rows.Scan(&m.ID, &m.DurationS, &m.ProcessedAt, &m.ExtraTime, &m.PossessionA, &m.PossessionB,
			&m.HomeGoals, &m.AwayGoals, &hudGameS, &hudHome, &hudAway,
			&t.Team, &t.Side, &t.Code, &t.Name, &t.RadarColour, &t.PlayedBy,
			&t.LineupDefence, &t.LineupAttack); err != nil {
			return nil, fmt.Errorf("scan match: %w", err)
		}
		switch {
		case m.HomeGoals != nil && m.AwayGoals != nil:
			m.ScoreSource = "game"
		case hudGameS != nil && *hudGameS >= HUDScoreFrom:
			m.HomeGoals, m.AwayGoals, m.ScoreSource = hudHome, hudAway, "hud"
		default:
			m.HomeGoals, m.AwayGoals = nil, nil
		}
		if n := len(out); n == 0 || out[n-1].ID != m.ID {
			out = append(out, m)
		}
		last := &out[len(out)-1]
		last.Teams = append(last.Teams, t)
	}
	if err := rows.Err(); err != nil {
		return nil, fmt.Errorf("read matches: %w", err)
	}
	for i := range out {
		out[i].Result = result(out[i].Teams, out[i].HomeGoals, out[i].AwayGoals)
	}
	if err := setups(ctx, tx, out); err != nil {
		return nil, err
	}
	if err := shotsOnTarget(ctx, tx, out); err != nil {
		return nil, err
	}
	opp, err := opponents(ctx, tx)
	if err != nil {
		return nil, err
	}
	for i := range out {
		if o, ok := opp[out[i].ID]; ok {
			out[i].Opponent = &o
		}
	}
	return out, nil
}

// Report returns everything stored for one match except the heatmaps.
func (s *Store) Report(ctx context.Context, id string) (*Report, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	r := &Report{Quality: map[string]float64{}}
	m := &r.Match
	err = tx.QueryRowContext(ctx, `SELECT id, fps, duration_s, half2_start_s, heat_cell_m, processed_at, extra_start_s
		FROM matches WHERE id = ?`, id).Scan(&m.ID, &m.FPS, &m.DurationS, &m.Half2StartS, &m.HeatCellM, &m.ProcessedAt,
		&m.ExtraStartS)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, fmt.Errorf("query match %s: %w", id, err)
	}
	if r.Teams, err = s.teams(ctx, tx, id); err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT team, half, phase, formation, seconds, line_height, length, width, area, centroid_x
		FROM phases WHERE match_id = ? ORDER BY team, half, phase`, id, func(rows *sql.Rows) error {
		var p Phase
		err := rows.Scan(&p.Team, &p.Half, &p.Phase, &p.Formation, &p.Seconds,
			&p.LineHeight, &p.Length, &p.Width, &p.Area, &p.CentroidX)
		r.Phases = append(r.Phases, p)
		return err
	})
	if err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT team, half, phase, role, line, x, y FROM roles
		WHERE match_id = ? ORDER BY team, half, phase, role`, id, func(rows *sql.Rows) error {
		var o Role
		err := rows.Scan(&o.Team, &o.Half, &o.Phase, &o.Role, &o.Line, &o.X, &o.Y)
		r.Roles = append(r.Roles, o)
		return err
	})
	if err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT team, t_start, half, possession, line_height, length, width, area, centroid_x
		FROM windows WHERE match_id = ? ORDER BY team, t_start`, id, func(rows *sql.Rows) error {
		var w Window
		err := rows.Scan(&w.Team, &w.TStart, &w.Half, &w.Possession,
			&w.LineHeight, &w.Length, &w.Width, &w.Area, &w.CentroidX)
		r.Windows = append(r.Windows, w)
		return err
	})
	if err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT half, a_s, b_s, unknown_s FROM possession WHERE match_id = ? ORDER BY half`,
		id, func(rows *sql.Rows) error {
			var p Possession
			err := rows.Scan(&p.Half, &p.AS, &p.BS, &p.UnknownS)
			r.Possession = append(r.Possession, p)
			return err
		})
	if err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT key, value FROM quality WHERE match_id = ?`, id, func(rows *sql.Rows) error {
		var k string
		var v float64
		err := rows.Scan(&k, &v)
		r.Quality[k] = v
		return err
	})
	if err != nil {
		return nil, err
	}
	if r.Game, err = s.game(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.Lineups, err = s.lineups(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.Clock, err = clockReads(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.Sequences, err = sequences(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.Events, err = events(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.TeamMetrics, err = teamMetrics(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.Shots, err = shots(ctx, tx, id); err != nil {
		return nil, err
	}
	if r.StateMetrics, err = stateMetrics(ctx, tx, id); err != nil {
		return nil, err
	}
	if err := readScreens(ctx, tx, id, r); err != nil {
		return nil, err
	}
	return r, nil
}

func (s *Store) game(ctx context.Context, tx *sql.Tx, id string) ([]GameScreen, error) {
	out := []GameScreen{}
	err := each(ctx, tx, `SELECT moment, t_s, home_goals, away_goals FROM game_screens
		WHERE match_id = ? ORDER BY t_s`, id, func(rows *sql.Rows) error {
		g := GameScreen{Stats: []GameStat{}}
		err := rows.Scan(&g.Moment, &g.TS, &g.HomeGoals, &g.AwayGoals)
		out = append(out, g)
		return err
	})
	if err != nil {
		return nil, err
	}
	for i := range out {
		err = each(ctx, tx, `SELECT stat, home, away FROM game_stats
			WHERE match_id = ? AND moment = ? ORDER BY position`, []any{id, out[i].Moment},
			func(rows *sql.Rows) error {
				var st GameStat
				err := rows.Scan(&st.Stat, &st.Home, &st.Away)
				out[i].Stats = append(out[i].Stats, st)
				return err
			})
		if err != nil {
			return nil, err
		}
	}
	return out, nil
}

// Heatmaps returns the per-role heatmaps of one team, half (0 = match) and phase.
func (s *Store) Heatmaps(ctx context.Context, id, team string, half int, phase string) ([]Heatmap, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	var out []Heatmap
	err = each(ctx, tx, `SELECT role, heatmap FROM roles
		WHERE match_id = ? AND team = ? AND half = ? AND phase = ? ORDER BY role`,
		[]any{id, team, half, phase}, func(rows *sql.Rows) error {
			var h Heatmap
			var raw string
			err := rows.Scan(&h.Role, &raw)
			h.Counts = json.RawMessage(raw)
			out = append(out, h)
			return err
		})
	return out, err
}

// each runs a query and calls fn for every row. args is one argument or a []any.
func each(ctx context.Context, tx *sql.Tx, query string, args any, fn func(*sql.Rows) error) error {
	list, ok := args.([]any)
	if !ok {
		list = []any{args}
	}
	rows, err := tx.QueryContext(ctx, query, list...)
	if err != nil {
		return fmt.Errorf("query: %w", err)
	}
	defer rows.Close()
	for rows.Next() {
		if err := fn(rows); err != nil {
			return fmt.Errorf("scan: %w", err)
		}
	}
	return rows.Err()
}
