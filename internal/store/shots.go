package store

import (
	"context"
	"database/sql"
)

// Shot is one shot (shots.py), positions normalized for its team (attacks toward x = 105).
type Shot struct {
	Idx     int      `json:"idx"`
	TS      float64  `json:"t_s"`
	Half    int      `json:"half"`
	Seq     *int     `json:"seq"`
	Team    string   `json:"team"`
	Role    *int     `json:"role"` // shooter; nil when unknown
	X       float64  `json:"x"`
	Y       float64  `json:"y"`
	EndX    *float64 `json:"end_x"`
	EndY    *float64 `json:"end_y"`
	Outcome string   `json:"outcome"` // "goal", "saved", "off" or "blocked"
	XG      float64  `json:"xg"`
}

// StateMetric is a whole-match team metric restricted to one score state of that
// team ("ahead", "level", "behind"); metric names are TeamMetric's plus
// "open_play_s" (phase "all"), the open-play seconds spent in that state.
type StateMetric struct {
	Team   string  `json:"team"`
	State  string  `json:"state"`
	Phase  string  `json:"phase"`
	Metric string  `json:"metric"`
	Value  float64 `json:"value"`
}

func shots(ctx context.Context, tx *sql.Tx, id string) ([]Shot, error) {
	out := []Shot{} // "[]", not null, when there is none
	err := each(ctx, tx, `SELECT idx, t_s, half, seq, team, role, x, y, end_x, end_y, outcome, xg
		FROM shots WHERE match_id = ? ORDER BY idx`, id, func(rows *sql.Rows) error {
		var s Shot
		err := rows.Scan(&s.Idx, &s.TS, &s.Half, &s.Seq, &s.Team, &s.Role, &s.X, &s.Y,
			&s.EndX, &s.EndY, &s.Outcome, &s.XG)
		out = append(out, s)
		return err
	})
	return out, err
}

func stateMetrics(ctx context.Context, tx *sql.Tx, id string) ([]StateMetric, error) {
	out := []StateMetric{}
	err := each(ctx, tx, `SELECT team, state, phase, metric, value FROM state_metrics
		WHERE match_id = ? ORDER BY team, state, phase, metric`, id, func(rows *sql.Rows) error {
		var m StateMetric
		err := rows.Scan(&m.Team, &m.State, &m.Phase, &m.Metric, &m.Value)
		out = append(out, m)
		return err
	})
	return out, err
}
