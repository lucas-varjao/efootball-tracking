package api_test

import (
	"fmt"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// baselineMatch adds a match whose team "a" was played by who, with whole-match values
// (half 0) for ppda ("a"), behind_ball ("b", out) and the block width ("a", in), plus a
// first-half ppda that no baseline may use.
func baselineMatch(id, who string, ppda, behind, width float64) []string {
	return []string{
		fmt.Sprintf(`INSERT INTO matches VALUES ('%s', 60, 900, 450, 5, '2026-12-0%s', NULL)`, id, id[1:]),
		fmt.Sprintf(`INSERT INTO teams VALUES ('%s', 'a', 'home', 'AAA', 'A', 'red', '%s', NULL, NULL)`, id, who),
		fmt.Sprintf(`INSERT INTO teams VALUES ('%s', 'b', 'away', 'BBB', 'B', 'white', 'CPU', NULL, NULL)`, id),
		fmt.Sprintf(`INSERT INTO team_metrics VALUES ('%s', 'a', 0, 'all', 'ppda', %g)`, id, ppda),
		fmt.Sprintf(`INSERT INTO team_metrics VALUES ('%s', 'a', 1, 'all', 'ppda', 999)`, id),
		fmt.Sprintf(`INSERT INTO team_metrics VALUES ('%s', 'b', 0, 'out', 'behind_ball', %g)`, id, behind),
		fmt.Sprintf(`INSERT INTO phases VALUES ('%s', 'a', 0, 'in', '4-3-3', 100, 40, 30, %g, 800, 50)`, id, width),
	}
}

func baselineServer(t *testing.T) (url string) {
	t.Helper()
	var extra []string
	// m1 (the seeded match, played_by CPU) is the one asked about; its own values:
	extra = append(extra,
		`INSERT INTO team_metrics VALUES ('m1', 'a', 0, 'all', 'ppda', 5)`,
		`INSERT INTO team_metrics VALUES ('m1', 'a', 0, 'all', 'fast_breaks', 3)`,
		`INSERT INTO team_metrics VALUES ('m1', 'b', 0, 'out', 'behind_ball', 6.8)`,
		`INSERT INTO phases VALUES ('m1', 'a', 0, 'in', '4-3-3', 100, 40, 30, 20, 800, 50)`,
	)
	extra = append(extra, baselineMatch("m2", "CPU", 4, 5, 25)...)
	extra = append(extra, baselineMatch("m3", "CPU", 6, 5.5, 26)...)
	extra = append(extra, baselineMatch("m4", "CPU", 8, 6.5, 27)...)
	// Played by someone else: out of every range.
	extra = append(extra, baselineMatch("m5", "Lucas", 100, 100, 100)...)
	// fast_breaks only in m2: one other match, below the minimum.
	extra = append(extra, `INSERT INTO team_metrics VALUES ('m2', 'a', 0, 'all', 'fast_breaks', 1)`)
	return server(t, extra...).URL
}

func TestBaseline(t *testing.T) {
	url := baselineServer(t)
	var got store.Baseline
	get(t, url+"/api/matches/m1/baseline", 200, &got)
	rows := map[string]store.BaselineRow{}
	for _, r := range got.Rows {
		rows[r.Team+"|"+r.Source+"|"+r.Phase+"|"+r.Metric] = r
	}
	// ppda, fast_breaks, behind_ball, and the 5 block metrics of "out" (seeded) and of "in".
	if len(got.Rows) != 13 {
		t.Fatalf("%d rows, want 13: %+v", len(got.Rows), got.Rows)
	}
	third := 1.0 / 3

	// The other CPU-played matches only: m5 and the first-half values stay out.
	ppda := rows["a|team_metrics|all|ppda"]
	if ppda.Value != 5 || ppda.All == nil || *ppda.All != (store.Range{N: 3, Mean: 6, Min: 4, Max: 8, Rank: third}) {
		t.Fatalf("ppda = %+v / %+v", ppda, ppda.All)
	}
	if ppda.SameOpponent != nil {
		t.Fatalf("ppda same opponent = %+v, want nil (no opponent identified)", ppda.SameOpponent)
	}
	behind := rows["b|team_metrics|out|behind_ball"]
	if behind.All == nil || *behind.All != (store.Range{N: 3, Mean: 17.0 / 3, Min: 5, Max: 6.5, Rank: 1}) {
		t.Fatalf("behind_ball = %+v / %+v", behind, behind.All)
	}
	width := rows["a|phases|in|width"]
	if width.Value != 20 || width.All == nil || *width.All != (store.Range{N: 3, Mean: 26, Min: 25, Max: 27, Rank: 0}) {
		t.Fatalf("width = %+v / %+v", width, width.All)
	}
	if _, ok := rows["a|phases|in|centroid_x"]; !ok {
		t.Fatal("block metric centroid_x missing")
	}
	if fb := rows["a|team_metrics|all|fast_breaks"]; fb.Value != 3 || fb.All != nil {
		t.Fatalf("fast_breaks = %+v, want no range with a single other match", fb)
	}
}

func TestBaselineOnlyThePlayersOwnMatches(t *testing.T) {
	url := baselineServer(t)
	var got store.Baseline
	// m5 was played by Lucas: the CPU matches are not its peers, and it has no range.
	get(t, url+"/api/matches/m5/baseline", 200, &got)
	for _, r := range got.Rows {
		if r.All != nil {
			t.Fatalf("m5 row %+v has a range, want none (the only match of its player)", r)
		}
	}
	if len(got.Rows) == 0 {
		t.Fatal("m5 has no rows")
	}
}

func TestBaselineNoMetrics(t *testing.T) {
	var got struct {
		Rows []any `json:"rows"`
	}
	get(t, server(t).URL+"/api/matches/m1/baseline", 200, &got)
	if got.Rows == nil || len(got.Rows) != 5 { // the seeded block metrics, no team_metrics
		t.Fatalf("rows = %#v", got.Rows)
	}
}

func TestBaselineUnknownMatch(t *testing.T) {
	get(t, server(t).URL+"/api/matches/nope/baseline", 404, nil)
}
