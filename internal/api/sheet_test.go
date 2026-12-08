package api_test

import (
	"encoding/json"
	"io"
	"maps"
	"net/http"
	"slices"
	"strings"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// send issues a request with a JSON body and decodes the reply into v (when not nil).
func send(t *testing.T, method, url, body string, want int, v any) string {
	t.Helper()
	req, err := http.NewRequest(method, url, strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	raw, err := io.ReadAll(res.Body)
	if err != nil {
		t.Fatal(err)
	}
	if res.StatusCode != want {
		t.Fatalf("%s %s: status %d, want %d: %s", method, url, res.StatusCode, want, raw)
	}
	if v != nil {
		if err := json.Unmarshal(raw, v); err != nil {
			t.Fatalf("%s %s: %v", method, url, err)
		}
	}
	return string(raw)
}

func TestCatalogEndpoints(t *testing.T) {
	srv := server(t)
	var items []app.Item
	get(t, srv.URL+"/api/catalog", 200, &items)
	if len(items) == 0 {
		t.Fatal("catalogue is empty: seed missing")
	}

	url := srv.URL + "/api/catalog/player_style/rapido"
	var stored app.Item
	// The path wins over kind/key in the body.
	send(t, "PUT", url, `{"kind":"position","key":"outro","name":"Rápido","group":"attack","positions":["pte","ptd"],"active":true,"sort":5}`, 200, &stored)
	if stored.Kind != "player_style" || stored.Key != "rapido" || stored.Name != "Rápido" || len(stored.Positions) != 2 || !stored.Active {
		t.Fatalf("stored = %+v", stored)
	}
	send(t, "PUT", url, `{"name":"Rápido 2","active":false}`, 200, &stored)
	if stored.Name != "Rápido 2" || stored.Active || stored.Positions == nil {
		t.Fatalf("updated = %+v", stored)
	}
	var after []app.Item
	get(t, srv.URL+"/api/catalog", 200, &after)
	if len(after) != len(items)+1 {
		t.Fatalf("catalogue has %d items, want %d", len(after), len(items)+1)
	}

	send(t, "PUT", srv.URL+"/api/catalog/nope/x", `{"name":"X"}`, 400, nil)
	send(t, "PUT", srv.URL+"/api/catalog/position/Bad-Key", `{"name":"X"}`, 400, nil)
	send(t, "PUT", srv.URL+"/api/catalog/position/x", `{"name":""}`, 400, nil)
	send(t, "PUT", srv.URL+"/api/catalog/position/x", `{"name":"X","surprise":1}`, 400, nil)
	send(t, "PUT", srv.URL+"/api/catalog/position/x", `not json`, 400, nil)

	send(t, "DELETE", url, "", 204, nil)
	send(t, "DELETE", url, "", 404, nil)
}

func TestSheetEndpoints(t *testing.T) {
	srv := server(t)
	url := srv.URL + "/api/matches/m1/sheet"

	var got sheetReply
	raw := send(t, "GET", url, "", 200, &got)
	if got.Saved || got.Sheet.MatchID != "m1" {
		t.Fatalf("unsaved sheet = %+v", got)
	}
	for _, want := range []string{`"players":[]`, `"instructions":[]`, `"cards":{}`} {
		if !strings.Contains(raw, want) {
			t.Fatalf("reply lacks %s: %s", want, raw)
		}
	}

	body := `{"own":{"style":"posse_de_bola","formation":"4-2-1-3","coach":"Eu","players":[
		{"name":"Alfa","number":9,"position":"ca","style":"oportunista","def_style":"pressao","starter":true}]},
		"opp":{"formation":"4-4-2","players":[{"name":"Rival","number":null,"position":"mat","style":"","starter":true}]},
		"instructions":[{"slot":"defence1","instruction":"marcacao_individual","own_player":"","opp_player":"Rival"}],
		"notes":"ok"}`
	var put app.Sheet
	send(t, "PUT", url, body, 200, &put)
	if put.MatchID != "m1" || put.UpdatedAt == "" || len(put.Own.Players) != 1 || put.Opp.Players[0].Number != nil || put.Notes != "ok" {
		t.Fatalf("PUT reply = %+v", put)
	}

	send(t, "GET", url, "", 200, &got)
	if !got.Saved || got.Sheet.Own.Formation != "4-2-1-3" || len(got.Sheet.Instructions) != 1 || got.Sheet.Instructions[0].OppPlayer != "Rival" {
		t.Fatalf("saved sheet = %+v", got)
	}
}

// The match list carries the sheet's status (null until one is saved, then what
// the own side lacks), each team's formation and style (the sheet's win over the
// lineup screens') and the shots on target of the full-time screen.
func TestMatchesSheetAndSetup(t *testing.T) {
	srv := server(t,
		// m1: AVI (a) at home, processed before fluid formations were read (NULL);
		// UDI (b) away, with a fluid formation.
		`INSERT INTO lineups VALUES ('m1', 'a', NULL, NULL, 'Posse de bola', 'defence', '4-3-3', NULL, '4-2-1-3', NULL)`,
		`INSERT INTO lineups VALUES ('m1', 'b', NULL, NULL, 'Por fora', 'defence', '5-2-1-2', '3-2-3-2', '5-2-1-2', 1)`,
		`INSERT INTO game_stats VALUES ('m1', 'full', 2, 'Chutes a gol', 7, 1)`,
	)
	type item struct {
		ID            string                     `json:"id"`
		Sheet         *app.SheetStatus           `json:"sheet"`
		Setup         map[string]store.TeamSetup `json:"setup"`
		ShotsOnTarget map[string]int             `json:"shots_on_target"`
	}
	var got []item
	raw := send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if len(got) != 1 || got[0].Sheet != nil || !strings.Contains(raw, `"sheet":null`) {
		t.Fatalf("before save: %s", raw)
	}
	wantSetup := map[string]store.TeamSetup{
		"a": {Formation: "4-2-1-3", Style: "Posse de bola"}, // the defence layout wins
		"b": {Formation: "3-2-3-2", DefFormation: "5-2-1-2", Style: "Por fora"},
	}
	if !maps.Equal(got[0].Setup, wantSetup) || !maps.Equal(got[0].ShotsOnTarget, map[string]int{"a": 7, "b": 1}) {
		t.Fatalf("from the screens: setup %v, shots %v", got[0].Setup, got[0].ShotsOnTarget)
	}

	// The opponent's side may stay empty; the own side lacks one defensive style.
	url := srv.URL + "/api/matches/m1/sheet"
	send(t, "PUT", url, `{"own":{"style":"quick_counter","formation":"4-1-2-3","players":[
		{"name":"Alfa","position":"ca","style":"oportunista","def_style":"","starter":true}]}}`, 200, nil)
	send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if got[0].Sheet == nil || !slices.Equal(got[0].Sheet.Missing, []string{"estilo defensivo de 1 jogador"}) {
		t.Fatalf("incomplete sheet: %+v", got[0].Sheet)
	}
	wantSetup["a"] = store.TeamSetup{Formation: "4-1-2-3", Style: "Contra-ataque rápido"} // catalogue name
	if !maps.Equal(got[0].Setup, wantSetup) {
		t.Fatalf("with the sheet: setup %v", got[0].Setup)
	}

	// A fluid formation without its defensive one is incomplete.
	send(t, "PUT", url, `{"own":{"style":"quick_counter","fluid":true,"formation":"4-2-1-3","players":[
		{"name":"Alfa","position":"ca","style":"oportunista","def_style":"pressao","starter":true}]}}`, 200, nil)
	send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if got[0].Sheet == nil || !slices.Equal(got[0].Sheet.Missing, []string{"formação defensiva"}) {
		t.Fatalf("fluid without its defensive formation: %+v", got[0].Sheet)
	}

	send(t, "PUT", url, `{"own":{"style":"quick_counter","fluid":true,"formation":"4-2-1-3","def_formation":"4-3-3",
		"players":[{"name":"Alfa","position":"ca","style":"oportunista","def_style":"pressao","starter":true}]}}`, 200, nil)
	raw = send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if !strings.Contains(raw, `"sheet":{"missing":[]}`) {
		t.Fatalf("complete sheet: %s", raw)
	}
	wantSetup["a"] = store.TeamSetup{Formation: "4-2-1-3", DefFormation: "4-3-3", Style: "Contra-ataque rápido"}
	if !maps.Equal(got[0].Setup, wantSetup) {
		t.Fatalf("with a fluid formation: setup %v", got[0].Setup)
	}
}

// Without lineups or the full-time screen: empty setups and null shots.
func TestMatchesWithoutScreens(t *testing.T) {
	srv := server(t, `DELETE FROM game_screens WHERE moment = 'full'`)
	raw := send(t, "GET", srv.URL+"/api/matches", "", 200, nil)
	for _, want := range []string{`"shots_on_target":null`, `"a":{"formation":"4-3-3","def_formation":"","style":""}`,
		`"b":{"formation":"","def_formation":"","style":""}`} {
		if !strings.Contains(raw, want) {
			t.Fatalf("reply lacks %s: %s", want, raw)
		}
	}
}

func TestSheetErrors(t *testing.T) {
	srv := server(t)
	send(t, "GET", srv.URL+"/api/matches/nope/sheet", "", 404, nil)
	send(t, "PUT", srv.URL+"/api/matches/nope/sheet", `{}`, 404, nil)

	url := srv.URL + "/api/matches/m1/sheet"
	send(t, "PUT", url, `{"instructions":[{"slot":"attack9","instruction":"x"}]}`, 400, nil)
	send(t, "PUT", url, `{"instructions":[{"slot":"attack1"},{"slot":"attack1"}]}`, 400, nil)
	send(t, "PUT", url, `{"own":{"players":[{"number":100}]}}`, 400, nil)
	send(t, "PUT", url, `{"colour":"red"}`, 400, nil)
	send(t, "PUT", url, `{}{}`, 400, nil)
	send(t, "PUT", url, `{"notes":"`+strings.Repeat("x", 2<<20)+`"}`, 400, nil)
	var got struct{ Saved bool }
	get(t, url, 200, &got)
	if got.Saved {
		t.Fatal("an invalid PUT saved a sheet")
	}
}
