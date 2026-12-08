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
	// A fluid formation needs both; a defensive one without it is not kept.
	fluid := Sheet{
		MatchID: "fluid",
		Own: TeamSheet{Style: "posse_de_bola", Fluid: true, Formation: "4-2-1-3", Players: []Player{
			{Name: "Alfa", Position: "ca", Style: "oportunista", DefStyle: "pressao", Starter: true},
		}},
		Opp: TeamSheet{Formation: "5-2-3", DefFormation: "5-2-3"},
	}
	for _, s := range []Sheet{complete, partial, fluid, {MatchID: "empty"}} {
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
			Status: SheetStatus{Missing: []string{}},
			Own:    SetupTyped{Style: "posse_de_bola", Formation: "4-2-1-3"},
			Opp:    SetupTyped{Formation: "4-4-2"},
		},
		"partial": {
			Status: SheetStatus{Missing: []string{
				"estilo de jogo do time",
				"posição de 2 jogadores",
				"estilo ofensivo de 1 jogador",
				"estilo defensivo de 2 jogadores",
			}},
			Own: SetupTyped{Formation: "4-2-1-3"},
			Opp: SetupTyped{Style: "contra_ataque_rapido"},
		},
		"fluid": {
			Status: SheetStatus{Missing: []string{"formação defensiva"}},
			Own:    SetupTyped{Style: "posse_de_bola", Fluid: true, Formation: "4-2-1-3"},
			Opp:    SetupTyped{Formation: "5-2-3"},
		},
		"empty": {Status: SheetStatus{Missing: []string{"estilo de jogo do time", "formação", "jogadores"}}},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("SheetSummaries:\n got %#v\nwant %#v", got, want)
	}
}
