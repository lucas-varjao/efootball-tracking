package app

import (
	"reflect"
	"testing"
)

func TestSheetStatuses(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	complete := Sheet{
		MatchID: "done",
		Own: TeamSheet{Style: "posse_de_bola", Formation: "4-2-1-3", Players: []Player{
			{Name: "Alfa", Position: "ca", Style: "oportunista", DefStyle: "pressao", Starter: true},
			{Name: "Beta", Position: "zc", Style: "construtor", DefStyle: "pressao"}, // a substitute counts too
		}},
		Opp: TeamSheet{Style: "contra_ataque_rapido", Formation: "4-4-2", Players: []Player{
			{Name: "Rival", Position: "mat", Starter: true}, // opponent styles are not asked for
		}},
	}
	partial := Sheet{
		MatchID: "partial",
		Own: TeamSheet{Formation: "4-2-1-3", Players: []Player{
			{Name: "Alfa", Position: "ca", Style: "oportunista", Starter: true},
			{Name: "Beta", Style: "construtor", DefStyle: "pressao", Starter: true},
			{Name: "Gama", Starter: true},
		}},
		Opp: TeamSheet{Style: "contra_ataque_rapido", Players: []Player{{Name: "Rival", Starter: true}}},
	}
	for _, s := range []Sheet{complete, partial, {MatchID: "empty"}} {
		if err := a.PutSheet(ctx, s); err != nil {
			t.Fatal(err)
		}
	}
	got, err := a.SheetStatuses(ctx)
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]SheetStatus{
		"done": {Missing: []string{}},
		"partial": {Missing: []string{
			"estilo de jogo do time (seu time)",
			"posição de 2 jogadores (seu time)",
			"estilo ofensivo de 1 jogador (seu time)",
			"estilo defensivo de 2 jogadores (seu time)",
			"formação (adversário)",
			"posição de 1 jogador (adversário)",
		}},
		"empty": {Missing: []string{
			"estilo de jogo do time (seu time)", "formação (seu time)", "jogadores (seu time)",
			"estilo de jogo do time (adversário)", "formação (adversário)", "jogadores (adversário)",
		}},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("SheetStatuses:\n got %#v\nwant %#v", got, want)
	}
}
