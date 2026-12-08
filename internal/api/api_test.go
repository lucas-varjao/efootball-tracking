package api_test

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"testing/fstest"

	"github.com/lucas-varjao/efootball-tracking/internal/api"
	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// seed builds a database with the real schema and one small match, plus any extra statements.
func seed(t *testing.T, extra ...string) string {
	t.Helper()
	schema, err := os.ReadFile("../../src/efootball_tracking/schema.sql")
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "efb.sqlite")
	db, err := sql.Open("sqlite", "file:"+path+"?_pragma=foreign_keys(1)")
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	stmts := []string{
		string(schema),
		fmt.Sprintf("PRAGMA user_version = %d", store.SchemaVersion),
		`INSERT INTO matches VALUES ('m1', 60, 900, 450, 5, '2026-12-05T20:00:00Z', NULL)`,
		`INSERT INTO teams VALUES ('m1', 'a', 'home', 'AVI', 'Avispa Fukuoka', 'dark navy', 'CPU', '4-3-3', '4-2-1-3')`,
		`INSERT INTO teams VALUES ('m1', 'b', 'away', 'UDI', 'Udinese', 'white', 'CPU', NULL, NULL)`,
		`INSERT INTO phases VALUES ('m1', 'a', 0, 'out', '4-3-3', 120, 40, 30, 35, 800, 50)`,
		`INSERT INTO roles VALUES ('m1', 'a', 0, 'out', 1, 0, 10, 34, '[0,1.5]')`,
		`INSERT INTO windows VALUES ('m1', 'a', 0, 1, NULL, 40, 30, 35, 800, 50)`,
		`INSERT INTO windows VALUES ('m1', 'a', 5, 1, 0.75, 41, 31, 36, 810, 51)`,
		`INSERT INTO possession VALUES ('m1', 0, 400, 200, 50)`,
		`INSERT INTO quality VALUES ('m1', 'full_frames_share', 1.0)`,
		`INSERT INTO game_screens VALUES ('m1', 'half', 546, 2, 0)`,
		`INSERT INTO game_screens VALUES ('m1', 'full', 971, 4, 0)`,
		`INSERT INTO game_stats VALUES ('m1', 'full', 0, 'Posse de bola', 53, 47)`,
		`INSERT INTO game_stats VALUES ('m1', 'full', 1, 'Chutes', 11, 0)`,
	}
	for _, s := range append(stmts, extra...) {
		if _, err := db.Exec(s); err != nil {
			t.Fatalf("%s: %v", s, err)
		}
	}
	return path
}

func server(t *testing.T, extra ...string) *httptest.Server {
	t.Helper()
	st, err := store.Open(t.Context(), seed(t, extra...))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.Close() })
	ap, err := app.Open(t.Context(), filepath.Join(t.TempDir(), "efb-app.sqlite"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { ap.Close() })
	web := fstest.MapFS{
		"index.html":          {Data: []byte("<html>app</html>")},
		"assets/index-ab1.js": {Data: []byte("app()")},
	}
	media := fstest.MapFS{"m1/card-a-01.png": {Data: []byte("png")}}
	srv := httptest.NewServer(api.New(st, ap, web, media, recordings{ap}).Handler())
	t.Cleanup(srv.Close)
	return srv
}

func get(t *testing.T, url string, want int, v any) {
	t.Helper()
	res, err := http.Get(url)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	if res.StatusCode != want {
		t.Fatalf("GET %s: status %d, want %d", url, res.StatusCode, want)
	}
	if v != nil {
		if err := json.NewDecoder(res.Body).Decode(v); err != nil {
			t.Fatalf("GET %s: %v", url, err)
		}
	}
}

func TestMatches(t *testing.T) {
	srv := server(t)
	var got []store.MatchSummary
	get(t, srv.URL+"/api/matches", 200, &got)
	if len(got) != 1 || got[0].ID != "m1" || len(got[0].Teams) != 2 || got[0].PossessionA != 400 {
		t.Fatalf("matches = %+v", got)
	}
	if got[0].Teams[0].Name != "Avispa Fukuoka" || got[0].Teams[1].LineupDefence != nil {
		t.Fatalf("teams = %+v", got[0].Teams)
	}
	if got[0].HomeGoals == nil || *got[0].HomeGoals != 4 || *got[0].AwayGoals != 0 {
		t.Fatalf("score = %v-%v, want the full-time 4-0", got[0].HomeGoals, got[0].AwayGoals)
	}
}

func TestMatchesResult(t *testing.T) {
	srv := server(t,
		// m2: Lucas ("a") away, 1-2 on the scoreboard after extra time, so a win.
		`INSERT INTO matches VALUES ('m2', 60, 900, 450, 5, '2026-12-06T20:00:00Z', 700)`,
		`INSERT INTO teams VALUES ('m2', 'a', 'away', 'BAR', 'Barcelona', 'cyan', 'Lucas', NULL, NULL)`,
		`INSERT INTO teams VALUES ('m2', 'b', 'home', 'MUN', 'Manchester United', 'magenta', 'CPU', NULL, NULL)`,
		`INSERT INTO game_screens VALUES ('m2', 'full', 971, 1, 2)`,
		// m3: no full-time screen and the HUD only in the first half (a clip): no result.
		`INSERT INTO matches VALUES ('m3', 60, 900, 450, 5, '2026-12-06T21:00:00Z', NULL)`,
		`INSERT INTO teams VALUES ('m3', 'a', 'home', 'BAR', 'Barcelona', 'cyan', 'Lucas', NULL, NULL)`,
		`INSERT INTO teams VALUES ('m3', 'b', 'away', 'BAR', 'Barcelona', 'white', 'jogador', NULL, NULL)`,
		`INSERT INTO clock VALUES ('m3', 70, 600, 1, 0)`,
		// m4: no full-time screen (the opponent quit at 88'), Lucas away: the last HUD read, 0-2.
		`INSERT INTO matches VALUES ('m4', 60, 900, 450, 5, '2026-12-06T22:00:00Z', NULL)`,
		`INSERT INTO teams VALUES ('m4', 'a', 'away', 'FSO', 'f Society', 'cyan', 'Lucas', NULL, NULL)`,
		`INSERT INTO teams VALUES ('m4', 'b', 'home', 'NEY', 'Faz Neymar', 'white', 'adversário', NULL, NULL)`,
		`INSERT INTO game_screens VALUES ('m4', 'half', 528, 0, 1)`,
		`INSERT INTO clock VALUES ('m4', 900, 5265, 0, 1)`,
		`INSERT INTO clock VALUES ('m4', 926, 5309, 0, 2)`,
	)
	var got []store.MatchSummary
	get(t, srv.URL+"/api/matches", 200, &got)
	res := map[string]string{}
	var ids []string
	for _, m := range got {
		ids = append(ids, m.ID)
		if len(m.Teams) != 2 || m.Teams[0].Team != "a" || m.Teams[1].Team != "b" {
			t.Fatalf("%s teams = %+v", m.ID, m.Teams)
		}
		res[m.ID] = "nil"
		if m.Result != nil {
			res[m.ID] = *m.Result
		}
		res[m.ID] += "/" + m.ScoreSource
		if m.ExtraTime {
			res[m.ID] += "+et"
		}
		if m.HomeGoals != nil {
			res[m.ID] += fmt.Sprintf(" %d-%d", *m.HomeGoals, *m.AwayGoals)
		}
	}
	want := map[string]string{"m4": "win/hud 0-2", "m3": "nil/", "m2": "win/game+et 1-2", "m1": "win/game 4-0"}
	if fmt.Sprint(ids) != "[m4 m3 m2 m1]" || fmt.Sprint(res) != fmt.Sprint(want) {
		t.Fatalf("order %v, results %v, want [m4 m3 m2 m1] and %v", ids, res, want)
	}
}

func TestMatchesEmpty(t *testing.T) {
	srv := server(t, `DELETE FROM matches`)
	res, err := http.Get(srv.URL + "/api/matches")
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	var body [8]byte
	n, _ := res.Body.Read(body[:])
	if got := string(body[:n]); got != "[]\n" {
		t.Fatalf("body = %q, want []", got)
	}
}

func TestReportGameScreens(t *testing.T) {
	srv := server(t)
	var got store.Report
	get(t, srv.URL+"/api/matches/m1", 200, &got)
	if len(got.Game) != 2 || got.Game[0].Moment != "half" || len(got.Game[0].Stats) != 0 {
		t.Fatalf("game = %+v", got.Game)
	}
	full := got.Game[1]
	if *full.HomeGoals != 4 || len(full.Stats) != 2 || full.Stats[0] != (store.GameStat{Stat: "Posse de bola", Home: 53, Away: 47}) {
		t.Fatalf("full-time screen = %+v", full)
	}
}

func TestReport(t *testing.T) {
	srv := server(t)
	var got store.Report
	get(t, srv.URL+"/api/matches/m1", 200, &got)
	if got.Match.Half2StartS == nil || *got.Match.Half2StartS != 450 || got.Match.ExtraStartS != nil {
		t.Fatalf("match = %+v", got.Match)
	}
	if len(got.Phases) != 1 || got.Phases[0].Formation != "4-3-3" || got.Phases[0].LineHeight != 40 {
		t.Fatalf("phases = %+v", got.Phases)
	}
	if len(got.Windows) != 2 || got.Windows[0].Possession != nil || *got.Windows[1].Possession != 0.75 {
		t.Fatalf("windows = %+v", got.Windows)
	}
	if got.Quality["full_frames_share"] != 1 || len(got.Roles) != 1 || len(got.Possession) != 1 {
		t.Fatalf("report = %+v", got)
	}
	get(t, srv.URL+"/api/matches/nope", 404, nil)
}

func TestHeatmaps(t *testing.T) {
	srv := server(t)
	var got []store.Heatmap
	get(t, srv.URL+"/api/matches/m1/heatmaps?team=a&half=0&phase=out", 200, &got)
	if len(got) != 1 || got[0].Role != 1 || string(got[0].Counts) != "[0,1.5]" {
		t.Fatalf("heatmaps = %+v", got)
	}
	get(t, srv.URL+"/api/matches/m1/heatmaps?team=c&half=0&phase=out", 400, nil)
	get(t, srv.URL+"/api/matches/m1/heatmaps?team=a&half=4&phase=out", 400, nil)
	get(t, srv.URL+"/api/matches/m1/heatmaps?team=a&half=3&phase=out", 200, &got) // extra time; none stored here
	if len(got) != 0 {
		t.Fatalf("extra time heatmaps = %+v", got)
	}
}

func TestSPAFallback(t *testing.T) {
	srv := server(t)
	// index.html is revalidated (a rebuild changes the asset names it loads);
	// the hashed assets are kept.
	for path, cache := range map[string]string{
		"/":                    "no-cache",
		"/match/m1":            "no-cache",
		"/assets/index-ab1.js": "public, max-age=31536000, immutable",
	} {
		res, err := http.Get(srv.URL + path)
		if err != nil {
			t.Fatal(err)
		}
		res.Body.Close()
		if res.StatusCode != 200 || res.Header.Get("Cache-Control") != cache {
			t.Fatalf("GET %s: %d, Cache-Control %q, want %q", path, res.StatusCode, res.Header.Get("Cache-Control"), cache)
		}
	}
}

func TestOpenRejectsOtherSchemaVersion(t *testing.T) {
	path := filepath.Join(t.TempDir(), "old.sqlite")
	db, err := sql.Open("sqlite", "file:"+path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec("PRAGMA user_version = 6; CREATE TABLE x (a INT)"); err != nil {
		t.Fatal(err)
	}
	db.Close()
	if _, err := store.Open(t.Context(), path); err == nil {
		t.Fatal("Open accepted schema version 6")
	}
}
