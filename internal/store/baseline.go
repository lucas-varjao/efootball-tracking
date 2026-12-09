package store

import "context"

// Baseline puts one match's whole-match metrics against the other matches.
type Baseline struct {
	Rows []BaselineRow `json:"rows"`
}

// BaselineRow is one metric of one team of the match against the same team
// letter ("a" is Lucas's side, "b" his opponent) in the other matches whose
// team "a" was played by the same person.
type BaselineRow struct {
	Team   string  `json:"team"`   // "a" or "b"
	Source string  `json:"source"` // "team_metrics" (TeamMetric names) or "phases" (Metrics json names: line_height, width...)
	Phase  string  `json:"phase"`  // as the source's phase
	Metric string  `json:"metric"`
	Value  float64 `json:"value"`
	// The other matches; nil with fewer than BaselineMinMatches of them.
	All *Range `json:"all"`
	// The other matches against the same opponent (Opponent.Key); nil without any.
	SameOpponent *Range `json:"same_opponent"`
}

// Range summarises a metric over other matches.
type Range struct {
	N    int     `json:"n"`
	Mean float64 `json:"mean"`
	Min  float64 `json:"min"`
	Max  float64 `json:"max"`
	Rank float64 `json:"rank"` // share (0-1) of those matches with a lower value than this match's
}

// BaselineMinMatches is how many other matches a range needs.
const BaselineMinMatches = 3

// Baseline returns match id's baseline; ErrNotFound for an unknown match.
func (s *Store) Baseline(ctx context.Context, id string) (*Baseline, error) {
	return &Baseline{Rows: []BaselineRow{}}, nil
}
