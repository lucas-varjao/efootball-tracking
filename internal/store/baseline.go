package store

import (
	"cmp"
	"context"
	"database/sql"
	"errors"
	"fmt"
	"slices"
)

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

// baselineKey names one metric of one team; samples hold its value per match.
type baselineKey struct{ team, source, phase, metric string }

type baselineSamples map[baselineKey]map[string]float64

// Baseline returns match id's baseline; ErrNotFound for an unknown match.
func (s *Store) Baseline(ctx context.Context, id string) (*Baseline, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	var playedBy sql.NullString // NULL when the match has no team "a"
	err = tx.QueryRowContext(ctx, `SELECT t.played_by FROM matches m
		LEFT JOIN teams t ON t.match_id = m.id AND t.team = 'a' WHERE m.id = ?`, id).Scan(&playedBy)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, fmt.Errorf("query match %s: %w", id, err)
	}
	samples, err := baselineSampled(ctx, tx, id, playedBy.String)
	if err != nil {
		return nil, err
	}
	opp, err := opponents(ctx, tx)
	if err != nil {
		return nil, err
	}
	return &Baseline{Rows: baselineRows(id, samples, opp)}, nil
}

// baselineSampled reads the whole-match (half 0) value of every metric of every
// match whose team "a" was played by playedBy, and of match id itself.
func baselineSampled(ctx context.Context, tx *sql.Tx, id, playedBy string) (baselineSamples, error) {
	out := baselineSamples{}
	add := func(match, team, source, phase, metric string, v float64) {
		k := baselineKey{team, source, phase, metric}
		if out[k] == nil {
			out[k] = map[string]float64{}
		}
		out[k][match] = v
	}
	const scope = `LEFT JOIN teams a ON a.match_id = x.match_id AND a.team = 'a'
		WHERE x.half = 0 AND (a.played_by = ? OR x.match_id = ?)`
	err := each(ctx, tx, `SELECT x.match_id, x.team, x.phase, x.metric, x.value FROM team_metrics x `+scope,
		[]any{playedBy, id}, func(rows *sql.Rows) error {
			var match, team, phase, metric string
			var v float64
			if err := rows.Scan(&match, &team, &phase, &metric, &v); err != nil {
				return err
			}
			add(match, team, "team_metrics", phase, metric, v)
			return nil
		})
	if err != nil {
		return nil, err
	}
	err = each(ctx, tx, `SELECT x.match_id, x.team, x.phase, x.line_height, x.length, x.width, x.area, x.centroid_x
		FROM phases x `+scope, []any{playedBy, id}, func(rows *sql.Rows) error {
		var match, team, phase string
		var m Metrics
		if err := rows.Scan(&match, &team, &phase, &m.LineHeight, &m.Length, &m.Width, &m.Area, &m.CentroidX); err != nil {
			return err
		}
		add(match, team, "phases", phase, "line_height", m.LineHeight)
		add(match, team, "phases", phase, "length", m.Length)
		add(match, team, "phases", phase, "width", m.Width)
		add(match, team, "phases", phase, "area", m.Area)
		add(match, team, "phases", phase, "centroid_x", m.CentroidX)
		return nil
	})
	return out, err
}

// baselineRows puts each metric match id has against the same metric of the
// other matches in samples, in a stable order (team, source, phase, metric).
func baselineRows(id string, samples baselineSamples, opp map[string]Opponent) []BaselineRow {
	rows := []BaselineRow{} // "[]", not null, when there is none
	oppKey := opp[id].Key
	for k, byMatch := range samples {
		v, ok := byMatch[id]
		if !ok {
			continue
		}
		var all, same []float64
		for match, other := range byMatch {
			if match == id {
				continue
			}
			all = append(all, other)
			if oppKey != "" && opp[match].Key == oppKey {
				same = append(same, other)
			}
		}
		r := BaselineRow{Team: k.team, Source: k.source, Phase: k.phase, Metric: k.metric, Value: v}
		if len(all) >= BaselineMinMatches {
			r.All = rangeOf(v, all)
		}
		if len(same) > 0 {
			r.SameOpponent = rangeOf(v, same)
		}
		rows = append(rows, r)
	}
	slices.SortFunc(rows, func(a, b BaselineRow) int {
		return cmp.Or(cmp.Compare(a.Team, b.Team), cmp.Compare(a.Source, b.Source),
			cmp.Compare(a.Phase, b.Phase), cmp.Compare(a.Metric, b.Metric))
	})
	return rows
}

// rangeOf summarises others (not empty) and ranks v among them.
func rangeOf(v float64, others []float64) *Range {
	r := &Range{N: len(others), Min: others[0], Max: others[0]}
	var sum float64
	lower := 0
	for _, o := range others {
		sum += o
		r.Min, r.Max = min(r.Min, o), max(r.Max, o)
		if o < v {
			lower++
		}
	}
	r.Mean = sum / float64(len(others))
	r.Rank = float64(lower) / float64(len(others))
	return r
}
