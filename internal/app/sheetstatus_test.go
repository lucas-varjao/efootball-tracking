package app

import (
	"reflect"
	"testing"
)

func TestSheetSummaries(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	complete := Sheet{
		MatchID: "done",
		Own: TeamSheet{Style: "posse_de_bola", Formation: "4-2-1-3", Players: []Player{
			{Name: "Alfa", Position: "ca", Style: "oportunista", DefStyle: "pressao", Starter: true},
			{Name: "Beta", Position: "zc", Style: "construtor", DefStyle: "pressao"}, // a substitute counts too
		}},
		// The opponent's side may stay incomplete.
		Opp: TeamSheet{Formation: "4-4-2", Players: []Player{{Name: "Rival", Starter: true}}},
	}
	partial := Sheet{
		MatchID: "partial",
		Own: TeamSheet{Formation: "4-2-1-3", Players: []Player{
			{Name: "Alfa", Position: "ca", Style: "oportunista", Starter: true},
			{Name: "Beta", Style: "construtor", DefStyle: "pressao", Starter: true},
			{Name: "Gama", Starter: true},
		}},
		Opp: TeamSheet{Style: "contra_ataque_rapido"},
	}
	for _, s := range []Sheet{complete, partial, {MatchID: "empty"}} {
		if err := a.PutSheet(ctx, s); err != nil {
			t.Fatal(err)
		}
	}
	got, err := a.SheetSummaries(ctx)
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]SheetSummary{
		"done": {
			Status:   SheetStatus{Missing: []string{}},
			OwnStyle: "posse_de_bola", OwnFormation: "4-2-1-3", OppFormation: "4-4-2",
		},
		"partial": {
			Status: SheetStatus{Missing: []string{
				"estilo de jogo do time",
				"posição de 2 jogadores",
				"estilo ofensivo de 1 jogador",
				"estilo defensivo de 2 jogadores",
			}},
			OwnFormation: "4-2-1-3", OppStyle: "contra_ataque_rapido",
		},
		"empty": {Status: SheetStatus{Missing: []string{"estilo de jogo do time", "formação", "jogadores"}}},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("SheetSummaries:\n got %#v\nwant %#v", got, want)
	}
}
