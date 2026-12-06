package store

import (
	"context"
	"database/sql"
)

// ClockRead is one HUD read: game clock and score at a recording time (hud.py).
type ClockRead struct {
	TS        float64 `json:"t_s"`
	GameS     float64 `json:"game_s"`
	HomeGoals int     `json:"home_goals"`
	AwayGoals int     `json:"away_goals"`
}

// TeamMetric is one extra team metric (tactics.py, events.py); half 0 is the match.
type TeamMetric struct {
	Team   string  `json:"team"`
	Half   int     `json:"half"`
	Phase  string  `json:"phase"` // all, in, out, trans_in, trans_out
	Metric string  `json:"metric"`
	Value  float64 `json:"value"`
}

// Sequence is a possession sequence; positions are normalized for Team.
type Sequence struct {
	Seq      int     `json:"seq"`
	Team     string  `json:"team"`
	Half     int     `json:"half"`
	TStart   float64 `json:"t_start"`
	TEnd     float64 `json:"t_end"`
	StartHow string  `json:"start_how"`
	EndHow   string  `json:"end_how"`
	StartX   float64 `json:"start_x"`
	StartY   float64 `json:"start_y"`
	EndX     float64 `json:"end_x"`
	EndY     float64 `json:"end_y"`
	MaxX     float64 `json:"max_x"`
	Passes   int     `json:"passes"`
}

// MatchEvent is a ball event; positions are normalized for Team and nil when unknown.
type MatchEvent struct {
	Idx    int      `json:"idx"`
	TS     float64  `json:"t_s"`
	Half   int      `json:"half"`
	Seq    *int     `json:"seq"`
	Team   string   `json:"team"`
	Type   string   `json:"type"`
	Role   *int     `json:"role"`
	ToRole *int     `json:"to_role"`
	X      *float64 `json:"x"`
	Y      *float64 `json:"y"`
	EndX   *float64 `json:"end_x"`
	EndY   *float64 `json:"end_y"`
}

func clockReads(ctx context.Context, tx *sql.Tx, id string) ([]ClockRead, error) {
	out := []ClockRead{} // "[]", not null, when there is none
	err := each(ctx, tx, `SELECT t_s, game_s, home_goals, away_goals FROM clock
		WHERE match_id = ? ORDER BY t_s`, id, func(rows *sql.Rows) error {
		var c ClockRead
		err := rows.Scan(&c.TS, &c.GameS, &c.HomeGoals, &c.AwayGoals)
		out = append(out, c)
		return err
	})
	return out, err
}

func sequences(ctx context.Context, tx *sql.Tx, id string) ([]Sequence, error) {
	out := []Sequence{}
	err := each(ctx, tx, `SELECT seq, team, half, t_start, t_end, start_how, end_how,
		start_x, start_y, end_x, end_y, max_x, passes FROM sequences
		WHERE match_id = ? ORDER BY seq`, id, func(rows *sql.Rows) error {
		var q Sequence
		err := rows.Scan(&q.Seq, &q.Team, &q.Half, &q.TStart, &q.TEnd, &q.StartHow, &q.EndHow,
			&q.StartX, &q.StartY, &q.EndX, &q.EndY, &q.MaxX, &q.Passes)
		out = append(out, q)
		return err
	})
	return out, err
}

func events(ctx context.Context, tx *sql.Tx, id string) ([]MatchEvent, error) {
	out := []MatchEvent{}
	err := each(ctx, tx, `SELECT idx, t_s, half, seq, team, type, role, to_role, x, y, end_x, end_y
		FROM events WHERE match_id = ? ORDER BY idx`, id, func(rows *sql.Rows) error {
		var e MatchEvent
		err := rows.Scan(&e.Idx, &e.TS, &e.Half, &e.Seq, &e.Team, &e.Type, &e.Role, &e.ToRole,
			&e.X, &e.Y, &e.EndX, &e.EndY)
		out = append(out, e)
		return err
	})
	return out, err
}

func teamMetrics(ctx context.Context, tx *sql.Tx, id string) ([]TeamMetric, error) {
	out := []TeamMetric{}
	err := each(ctx, tx, `SELECT team, half, phase, metric, value FROM team_metrics
		WHERE match_id = ? ORDER BY team, half, phase, metric`, id, func(rows *sql.Rows) error {
		var m TeamMetric
		err := rows.Scan(&m.Team, &m.Half, &m.Phase, &m.Metric, &m.Value)
		out = append(out, m)
		return err
	})
	return out, err
}
