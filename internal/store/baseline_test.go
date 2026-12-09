package store

import (
	"encoding/json"
	"reflect"
	"testing"
)

func TestBaselineRows(t *testing.T) {
	ppda := baselineKey{"a", "team_metrics", "all", "ppda"}
	few := baselineKey{"a", "team_metrics", "all", "fast_breaks"}
	width := baselineKey{"b", "phases", "in", "width"}
	onlyOthers := baselineKey{"a", "team_metrics", "all", "box_entries"}
	samples := baselineSamples{
		ppda:       {"m1": 5, "m2": 4, "m3": 6, "m4": 8, "m5": 2},
		few:        {"m1": 3, "m2": 1, "m3": 2},
		width:      {"m1": 30, "m2": 30, "m3": 31, "m4": 29},
		onlyOthers: {"m2": 1, "m3": 2, "m4": 3},
	}
	opp := map[string]Opponent{
		"m1": {Key: "x"}, "m2": {Key: "x"}, "m3": {Key: "y"}, "m4": {Key: "x"}, "m5": {Key: ""},
	}
	got := baselineRows("m1", samples, opp)
	want := []BaselineRow{
		{Team: "a", Source: "team_metrics", Phase: "all", Metric: "fast_breaks", Value: 3,
			SameOpponent: &Range{N: 1, Mean: 1, Min: 1, Max: 1, Rank: 1}},
		{Team: "a", Source: "team_metrics", Phase: "all", Metric: "ppda", Value: 5,
			All:          &Range{N: 4, Mean: 5, Min: 2, Max: 8, Rank: 0.5},
			SameOpponent: &Range{N: 2, Mean: 6, Min: 4, Max: 8, Rank: 0.5}},
		{Team: "b", Source: "phases", Phase: "in", Metric: "width", Value: 30,
			All:          &Range{N: 3, Mean: 30, Min: 29, Max: 31, Rank: 1.0 / 3},
			SameOpponent: &Range{N: 2, Mean: 29.5, Min: 29, Max: 30, Rank: 0.5}},
	}
	if !reflect.DeepEqual(got, want) {
		g, _ := json.Marshal(got)
		w, _ := json.Marshal(want)
		t.Fatalf("rows:\n got %s\nwant %s", g, w)
	}
}

func TestBaselineRowsEmpty(t *testing.T) {
	got := baselineRows("m1", baselineSamples{}, nil)
	if got == nil || len(got) != 0 {
		t.Fatalf("rows = %#v, want an empty, non-nil slice", got)
	}
}

func TestBaselineRowsUnknownOpponent(t *testing.T) {
	k := baselineKey{"a", "team_metrics", "all", "ppda"}
	got := baselineRows("m1", baselineSamples{k: {"m1": 1, "m2": 2}}, nil)
	if len(got) != 1 || got[0].All != nil || got[0].SameOpponent != nil {
		t.Fatalf("rows = %+v, want no ranges (one other match, no opponent key)", got)
	}
}
