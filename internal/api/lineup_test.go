package api_test

import (
	"io"
	"net/http"
	"strings"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// What efb-match stores after reading the lineup and instructions screens.
var lineupRows = []string{
	`INSERT INTO lineups VALUES ('m1', 'a', NULL, 'm1/coach-a.png', 'Posse de bola', 'defence', '4-2-1-3', '4-2-1-3', '4-2-1-3')`,
	`INSERT INTO lineups VALUES ('m1', 'b', 'Antonio Conte', NULL, 'Contra-ataque rápido', '', '4-1-3-2', NULL, NULL)`,
	`INSERT INTO lineup_players VALUES ('m1', 'a', 1, 'GO', 'Joan García', 1, 94, 0.5, 0.14, 1, 'm1/card-a-01.png')`,
	`INSERT INTO lineup_players VALUES ('m1', 'a', 2, 'ZC', 'Pau Cubarsí', 22, 102, 0.6, 0.29, 3, 'm1/card-a-02.png')`,
	`INSERT INTO lineup_players VALUES ('m1', 'b', 1, 'MLE', 'Raphinha', NULL, 102, 0.18, 0.67, NULL, NULL)`,
	`INSERT INTO lineup_instructions VALUES ('m1', 'attack1', 'Defensivo', NULL)`,
	`INSERT INTO lineup_instructions VALUES ('m1', 'defence1', 'Marcação pressão', 'Raphinha')`,
	`INSERT INTO lineup_instructions VALUES ('m1', 'defence2', 'Desligado', NULL)`,
	`INSERT INTO lineup_changes VALUES ('m1', 556, 'a', 'style', 'Contra-ataque rápido')`,
}

func TestReportLineups(t *testing.T) {
	srv := server(t, lineupRows...)
	var got store.Report
	get(t, srv.URL+"/api/matches/m1", 200, &got)
	l := got.Lineups
	if len(l.Teams) != 2 || len(l.Teams[0].Players) != 2 || *l.Teams[1].Coach != "Antonio Conte" {
		t.Fatalf("lineups = %+v", l)
	}
	p := l.Teams[0].Players[1]
	if p.Name != "Pau Cubarsí" || *p.Number != 22 || *p.Role != 3 || *p.Image != "m1/card-a-02.png" {
		t.Fatalf("card = %+v", p)
	}
	if len(l.Instructions) != 3 || *l.Instructions[1].Player != "Raphinha" {
		t.Fatalf("instructions = %+v", l.Instructions)
	}
	if len(l.Changes) != 1 || l.Changes[0] != (store.LineupChange{TS: 556, Team: "a", What: "style", Value: "Contra-ataque rápido"}) {
		t.Fatalf("changes = %+v", l.Changes)
	}

	// Without lineups the lists are empty, not null.
	plain := server(t)
	raw := send(t, "GET", plain.URL+"/api/matches/m1", "", 200, nil)
	if want := `"lineups":{"teams":[],"instructions":[],"changes":[]}`; !strings.Contains(raw, want) {
		t.Fatalf("reply lacks %s", want)
	}
}

func TestSheetSuggestedFromLineups(t *testing.T) {
	srv := server(t, lineupRows...)
	var got struct {
		Saved bool      `json:"saved"`
		Sheet app.Sheet `json:"sheet"`
	}
	send(t, "GET", srv.URL+"/api/matches/m1/sheet", "", 200, &got)
	own, opp := got.Sheet.Own, got.Sheet.Opp
	if got.Saved || own.Style != "possession_game" || own.Formation != "4-2-1-3" || len(own.Players) != 2 {
		t.Fatalf("own = %+v", own)
	}
	if own.Players[0].Position != "gk" || own.Players[1].Position != "cb" || *own.Players[1].Number != 22 {
		t.Fatalf("own players = %+v", own.Players)
	}
	if opp.Style != "quick_counter" || opp.Coach != "Antonio Conte" || opp.Players[0].Position != "lmf" {
		t.Fatalf("opp = %+v", opp)
	}
	want := []app.Instruction{
		{Slot: "attack1", Instruction: "defensive"},
		{Slot: "defence1", Instruction: "tight_marking", OppPlayer: "Raphinha"},
	}
	if len(got.Sheet.Instructions) != 2 || got.Sheet.Instructions[0] != want[0] || got.Sheet.Instructions[1] != want[1] {
		t.Fatalf("instructions = %+v, want %+v (Desligado dropped)", got.Sheet.Instructions, want)
	}
}

func TestMedia(t *testing.T) {
	srv := server(t)
	for path, want := range map[string]int{
		"/media/m1/card-a-01.png": 200,
		"/media/m1/":              404,
		"/media/m1/nope.png":      404,
	} {
		res, err := http.Get(srv.URL + path)
		if err != nil {
			t.Fatal(err)
		}
		body, _ := io.ReadAll(res.Body)
		res.Body.Close()
		if res.StatusCode != want {
			t.Fatalf("GET %s: %d, want %d", path, res.StatusCode, want)
		}
		if want == 200 && string(body) != "png" {
			t.Fatalf("GET %s: body %q", path, body)
		}
	}
}
