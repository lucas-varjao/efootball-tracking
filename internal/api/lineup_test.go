package api_test

import (
	"encoding/json"
	"io"
	"net/http"
	"reflect"
	"strings"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// What efb-match stores after reading the lineup and instructions screens.
var lineupRows = []string{
	// Own fluid formation (cards from its attack layout), the opponent without one.
	`INSERT INTO lineups VALUES ('m1', 'a', NULL, 'm1/coach-a.png', 'Posse de bola', 'attack', '4-2-1-3', '4-2-1-3', '4-3-3', 1)`,
	`INSERT INTO lineups VALUES ('m1', 'b', 'Antonio Conte', NULL, 'Contra-ataque rápido', '', '4-1-3-2', NULL, NULL, 0)`,
	`INSERT INTO lineup_players VALUES ('m1', 'a', 1, 'GO', 'Joan García', 1, 94, 0.5, 0.14, 1, 'm1/card-a-01.png')`,
	`INSERT INTO lineup_players VALUES ('m1', 'a', 2, 'ZC', 'Pau Cubarsí', 22, 102, 0.6, 0.29, 3, 'm1/card-a-02.png')`,
	`INSERT INTO lineup_players VALUES ('m1', 'b', 1, 'MLE', 'Raphinha', NULL, 102, 0.18, 0.67, NULL, NULL)`,
	`INSERT INTO lineup_layouts VALUES ('m1', 'a', 1, 'attack', 0.5, 0.14), ('m1', 'a', 1, 'defence', 0.5, 0.13),
		('m1', 'a', 2, 'attack', 0.6, 0.29)`,
	`INSERT INTO cards VALUES (1, 'Joan García', 'm1/card-a-01.png'), (2, 'Pau Cubarsí', 'm1/card-a-02.png'), (3, 'Raphinha', NULL)`,
	`INSERT INTO lineup_cards VALUES ('m1', 'a', 1, 1, NULL), ('m1', 'a', 2, 2, NULL), ('m1', 'b', 1, 3, NULL)`,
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
	if p.Name != "Pau Cubarsí" || *p.Number != 22 || *p.Role != 3 || *p.Image != "m1/card-a-02.png" || *p.Card != 2 {
		t.Fatalf("card = %+v", p)
	}
	if a, b := l.Teams[0], l.Teams[1]; a.Fluid == nil || !*a.Fluid || b.Fluid == nil || *b.Fluid {
		t.Fatalf("fluid = %v, %v", a.Fluid, b.Fluid)
	}
	wantAt := map[string]store.PitchPoint{"attack": {X: 0.5, Y: 0.14}, "defence": {X: 0.5, Y: 0.13}}
	if at := l.Teams[0].Players[0].At; !reflect.DeepEqual(at, wantAt) {
		t.Fatalf("goalkeeper at = %v, want %v", at, wantAt)
	}
	if at := l.Teams[1].Players[0].At; at == nil || len(at) != 0 {
		t.Fatalf("no fluid formation, at = %#v, want empty", at)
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
	var got sheetReply
	send(t, "GET", srv.URL+"/api/matches/m1/sheet", "", 200, &got)
	own, opp := got.Sheet.Own, got.Sheet.Opp
	if got.Saved || own.Style != "possession_game" || len(own.Players) != 2 {
		t.Fatalf("own = %+v", own)
	}
	if !own.Fluid || own.Formation != "4-2-1-3" || own.DefFormation != "4-3-3" {
		t.Fatalf("own formations = fluid %v, %q / %q", own.Fluid, own.Formation, own.DefFormation)
	}
	if opp.Fluid || opp.Formation != "4-1-3-2" || opp.DefFormation != "" {
		t.Fatalf("opp formations = fluid %v, %q / %q", opp.Fluid, opp.Formation, opp.DefFormation)
	}
	if own.Players[0].Position != "gk" || own.Players[1].Position != "cb" || *own.Players[1].Number != 22 {
		t.Fatalf("own players = %+v", own.Players)
	}
	if opp.Style != "quick_counter" || opp.Coach != "Antonio Conte" || opp.Players[0].Position != "lmf" {
		t.Fatalf("opp = %+v", opp)
	}
	if *own.Players[0].Card != 1 || *own.Players[1].Card != 2 || *opp.Players[0].Card != 3 {
		t.Fatalf("cards = %v %v %v", own.Players[0].Card, own.Players[1].Card, opp.Players[0].Card)
	}
	if want := map[int64]string{1: "m1/card-a-01.png", 2: "m1/card-a-02.png"}; !reflect.DeepEqual(got.Cards, want) {
		t.Fatalf("card images = %v, want %v", got.Cards, want)
	}
	want := []app.Instruction{
		{Slot: "attack1", Instruction: "defensive"},
		{Slot: "defence1", Instruction: "tight_marking", OppPlayer: "Raphinha"},
	}
	if len(got.Sheet.Instructions) != 2 || got.Sheet.Instructions[0] != want[0] || got.Sheet.Instructions[1] != want[1] {
		t.Fatalf("instructions = %+v, want %+v (Desligado dropped)", got.Sheet.Instructions, want)
	}
}

type sheetReply struct {
	Saved bool             `json:"saved"`
	Sheet app.Sheet        `json:"sheet"`
	Cards map[int64]string `json:"cards"`
}

// m2: Cubarsí's card 2 again, its name read differently, and another
// Cubarsí card (4) under the same name as card 2 in m1.
var secondMatch = []string{
	`INSERT INTO matches VALUES ('m2', 60, 900, 450, 5, '2026-12-06T20:00:00Z', NULL)`,
	`INSERT INTO teams VALUES ('m2', 'a', 'home', 'BAR', 'Barcelona', 'cyan', 'Lucas', NULL, NULL)`,
	`INSERT INTO teams VALUES ('m2', 'b', 'away', 'MUN', 'Manchester United', 'white', 'CPU', NULL, NULL)`,
	`INSERT INTO lineups VALUES ('m2', 'a', NULL, NULL, NULL, 'defence', '4-3-3', NULL, NULL, 0)`,
	`INSERT INTO lineup_players VALUES ('m2', 'a', 1, 'ZC', 'nou Cubarsí', 2, 102, 0.4, 0.3, NULL, 'm2/card-a-01.png')`,
	`INSERT INTO lineup_players VALUES ('m2', 'a', 2, 'ZC', 'Pau Cubarsí', 5, 98, 0.6, 0.3, NULL, 'm2/card-a-02.png')`,
	`INSERT INTO cards VALUES (4, 'Pau Cubarsí', 'm2/card-a-02.png')`,
	`INSERT INTO lineup_cards VALUES ('m2', 'a', 1, 2, 0.4), ('m2', 'a', 2, 4, NULL)`,
}

// Playing styles follow the card, not the name.
func TestSheetStylesFollowCards(t *testing.T) {
	srv := server(t, append(lineupRows, secondMatch...)...)
	var m1 sheetReply
	send(t, "GET", srv.URL+"/api/matches/m1/sheet", "", 200, &m1)
	m1.Sheet.Own.Players[1].Style, m1.Sheet.Own.Players[1].DefStyle = "build_up", "destroyer"
	body, _ := json.Marshal(m1.Sheet)
	send(t, "PUT", srv.URL+"/api/matches/m1/sheet", string(body), 200, nil)

	var m2 sheetReply
	send(t, "GET", srv.URL+"/api/matches/m2/sheet", "", 200, &m2)
	ps := m2.Sheet.Own.Players
	if ps[0].Name != "nou Cubarsí" || ps[0].Style != "build_up" || ps[0].DefStyle != "destroyer" {
		t.Fatalf("same card, other name = %+v", ps[0])
	}
	if ps[1].Name != "Pau Cubarsí" || ps[1].Style != "" || ps[1].DefStyle != "" {
		t.Fatalf("other card, same name = %+v", ps[1])
	}
}

// A sheet saved before cards existed gets them by name once its match has
// card ids, so its styles are not lost.
func TestSheetSavedWithoutCards(t *testing.T) {
	srv := server(t, append(lineupRows, secondMatch...)...)
	send(t, "PUT", srv.URL+"/api/matches/m1/sheet", `{"own":{"style":"","formation":"","coach":"","players":[
		{"name":"Pau Cubarsí","number":22,"position":"cb","style":"build_up","def_style":"","starter":true}]},
		"opp":{"style":"","formation":"","coach":"","players":[]},"instructions":[],"notes":""}`, 200, nil)
	var m2 sheetReply
	send(t, "GET", srv.URL+"/api/matches/m2/sheet", "", 200, &m2)
	if ps := m2.Sheet.Own.Players; ps[0].Style != "build_up" || ps[1].Style != "" {
		t.Fatalf("players = %+v", ps)
	}
	var m1 sheetReply
	send(t, "GET", srv.URL+"/api/matches/m1/sheet", "", 200, &m1)
	if c := m1.Sheet.Own.Players[0].Card; c == nil || *c != 2 {
		t.Fatalf("m1 player card = %v, want 2", c)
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
