package api_test

import (
	"encoding/json"
	"io"
	"net/http"
	"slices"
	"strings"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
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

	var got struct {
		Saved       bool                  `json:"saved"`
		Sheet       app.Sheet             `json:"sheet"`
		KnownStyles map[string]app.Styles `json:"known_styles"`
	}
	raw := send(t, "GET", url, "", 200, &got)
	if got.Saved || got.Sheet.MatchID != "m1" {
		t.Fatalf("unsaved sheet = %+v", got)
	}
	for _, want := range []string{`"players":[]`, `"instructions":[]`, `"known_styles":{}`} {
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

	got.KnownStyles = nil
	send(t, "GET", url, "", 200, &got)
	if !got.Saved || got.Sheet.Own.Formation != "4-2-1-3" || len(got.Sheet.Instructions) != 1 || got.Sheet.Instructions[0].OppPlayer != "Rival" {
		t.Fatalf("saved sheet = %+v", got)
	}
	if got.KnownStyles["Alfa"] != (app.Styles{Style: "oportunista", DefStyle: "pressao"}) {
		t.Fatalf("known_styles = %v", got.KnownStyles)
	}
}

// The match list carries the sheet's status: null until one is saved, then what it lacks.
func TestMatchesSheetStatus(t *testing.T) {
	srv := server(t)
	type item struct {
		ID    string           `json:"id"`
		Sheet *app.SheetStatus `json:"sheet"`
	}
	var got []item
	raw := send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if len(got) != 1 || got[0].Sheet != nil || !strings.Contains(raw, `"sheet":null`) {
		t.Fatalf("before save: %s", raw)
	}

	url := srv.URL + "/api/matches/m1/sheet"
	send(t, "PUT", url, `{"own":{"style":"posse_de_bola","formation":"4-2-1-3","players":[
		{"name":"Alfa","position":"ca","style":"oportunista","def_style":"","starter":true}]},
		"opp":{"style":"contra_ataque_rapido","formation":"4-4-2","players":[{"name":"Rival","position":"mat","starter":true}]}}`, 200, nil)
	send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if got[0].Sheet == nil || !slices.Equal(got[0].Sheet.Missing, []string{"estilo defensivo de 1 jogador (seu time)"}) {
		t.Fatalf("incomplete sheet: %+v", got[0].Sheet)
	}

	send(t, "PUT", url, `{"own":{"style":"posse_de_bola","formation":"4-2-1-3","players":[
		{"name":"Alfa","position":"ca","style":"oportunista","def_style":"pressao","starter":true}]},
		"opp":{"style":"contra_ataque_rapido","formation":"4-4-2","players":[{"name":"Rival","position":"mat","starter":true}]}}`, 200, nil)
	raw = send(t, "GET", srv.URL+"/api/matches", "", 200, &got)
	if !strings.Contains(raw, `"sheet":{"missing":[]}`) {
		t.Fatalf("complete sheet: %s", raw)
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
