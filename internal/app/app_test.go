package app

import (
	"database/sql"
	"errors"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func open(t *testing.T) (*App, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "sub", "app.sqlite")
	a, err := Open(t.Context(), path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { a.Close() })
	return a, path
}

func intp(n int) *int { return &n }

func TestOpenMigratesAndSeeds(t *testing.T) {
	a, _ := open(t)
	items, err := a.Catalog(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	perKind := map[string]int{}
	for _, it := range items {
		perKind[it.Kind]++
		if it.Positions == nil {
			t.Fatalf("%s/%s: positions is nil", it.Kind, it.Key)
		}
	}
	for k := range kinds {
		if perKind[k] < 2 {
			t.Fatalf("seed has %d items of kind %s: %v", perKind[k], k, perKind)
		}
	}
	// Styles the game offers in both the attacking and the defensive list.
	for _, key := range []string{"basic", "box_to_box", "anchor_man", "destroyer"} {
		it, err := a.GetItem(t.Context(), "player_style", key)
		if err != nil || it.Group != "both" || !it.Active {
			t.Fatalf("player_style %s: %+v, %v (want an active style in both lists)", key, it, err)
		}
	}
	// The DSN settings reach the connection.
	var fk, busy int
	var journal string
	for q, dst := range map[string]any{"PRAGMA foreign_keys": &fk, "PRAGMA busy_timeout": &busy, "PRAGMA journal_mode": &journal} {
		if err := a.db.QueryRowContext(t.Context(), q).Scan(dst); err != nil {
			t.Fatal(err)
		}
	}
	if fk != 1 || busy != 5000 || journal != "wal" {
		t.Fatalf("foreign_keys=%d busy_timeout=%d journal_mode=%s", fk, busy, journal)
	}
}

func TestReopenKeepsData(t *testing.T) {
	a, path := open(t)
	before, _ := a.Catalog(t.Context())
	if err := a.DeleteItem(t.Context(), before[0].Kind, before[0].Key); err != nil {
		t.Fatal(err)
	}
	if err := a.Close(); err != nil {
		t.Fatal(err)
	}
	b, err := Open(t.Context(), path)
	if err != nil {
		t.Fatalf("reopen: %v", err)
	}
	defer b.Close()
	after, _ := b.Catalog(t.Context())
	if len(after) != len(before)-1 {
		t.Fatalf("catalogue has %d items after reopen, want %d (no reseed)", len(after), len(before)-1)
	}
}

// A catalogue seeded before migration 6 had the Anchor Man only in the
// attacking list: the migration moves it to both, unless changed in the app.
func TestMigrationAnchorManBoth(t *testing.T) {
	for _, tc := range []struct{ before, want string }{{"attack", "both"}, {"defence", "defence"}} {
		a, path := open(t)
		ctx := t.Context()
		if _, err := a.db.ExecContext(ctx, "UPDATE catalog SET grp = ? WHERE kind = 'player_style' AND key = 'anchor_man'", tc.before); err != nil {
			t.Fatal(err)
		}
		if _, err := a.db.ExecContext(ctx, "PRAGMA user_version = 5"); err != nil {
			t.Fatal(err)
		}
		a.Close()
		b, err := Open(ctx, path)
		if err != nil {
			t.Fatal(err)
		}
		got, err := b.GetItem(ctx, "player_style", "anchor_man")
		b.Close()
		if err != nil || got.Group != tc.want {
			t.Fatalf("anchor_man was %q: group %q, %v; want %q", tc.before, got.Group, err, tc.want)
		}
	}
}

func TestOpenRefusesNewerVersion(t *testing.T) {
	path := filepath.Join(t.TempDir(), "new.sqlite")
	db, err := sql.Open("sqlite", "file:"+path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec("PRAGMA user_version = 99"); err != nil {
		t.Fatal(err)
	}
	db.Close()
	if _, err := Open(t.Context(), path); err == nil || !strings.Contains(err.Error(), "99") {
		t.Fatalf("Open accepted schema version 99: %v", err)
	}
}

func TestItemPutUpdateDelete(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	it := Item{Kind: "player_style", Key: "novo", Name: "Novo", Group: "attack", Positions: []string{"ca"}, Active: true, Sort: 9}
	if err := a.PutItem(ctx, it); err != nil {
		t.Fatal(err)
	}
	got, err := a.GetItem(ctx, "player_style", "novo")
	if err != nil || !reflect.DeepEqual(got, it) {
		t.Fatalf("GetItem = %+v, %v; want %+v", got, err, it)
	}
	it.Name, it.Active, it.Positions = "Renomeado", false, nil
	if err := a.PutItem(ctx, it); err != nil {
		t.Fatal(err)
	}
	got, _ = a.GetItem(ctx, "player_style", "novo")
	if got.Name != "Renomeado" || got.Active || got.Positions == nil || len(got.Positions) != 0 {
		t.Fatalf("after update = %+v", got)
	}
	items, _ := a.Catalog(ctx)
	n := 0
	for _, x := range items {
		if x.Key == "novo" {
			n++
		}
	}
	if n != 1 {
		t.Fatalf("%d items with key novo, want 1", n)
	}
	if err := a.DeleteItem(ctx, "player_style", "novo"); err != nil {
		t.Fatal(err)
	}
	if err := a.DeleteItem(ctx, "player_style", "novo"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("second delete = %v, want ErrNotFound", err)
	}
	if _, err := a.GetItem(ctx, "player_style", "novo"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("GetItem after delete = %v", err)
	}
}

func TestCatalogOrder(t *testing.T) {
	a, _ := open(t)
	items, _ := a.Catalog(t.Context())
	for i := 1; i < len(items); i++ {
		p, c := items[i-1], items[i]
		if p.Kind > c.Kind || (p.Kind == c.Kind && p.Sort > c.Sort) {
			t.Fatalf("out of order: %+v before %+v", p, c)
		}
	}
}

func TestItemValidation(t *testing.T) {
	a, _ := open(t)
	ok := Item{Kind: "position", Key: "x1", Name: "X"}
	for name, mut := range map[string]func(*Item){
		"kind":     func(i *Item) { i.Kind = "other" },
		"key":      func(i *Item) { i.Key = "Bad Key" },
		"empty":    func(i *Item) { i.Key = "" },
		"name":     func(i *Item) { i.Name = "" },
		"target":   func(i *Item) { i.Target = "enemy" },
		"position": func(i *Item) { i.Positions = []string{"A B"} },
	} {
		it := ok
		mut(&it)
		if err := a.PutItem(t.Context(), it); !errors.Is(err, ErrInvalid) {
			t.Errorf("%s: PutItem = %v, want ErrInvalid", name, err)
		}
	}
}

func fullSheet() Sheet {
	return Sheet{
		MatchID: "m1",
		Own: TeamSheet{Style: "posse_de_bola", Formation: "4-2-1-3", Coach: "Eu", Players: []Player{
			{Name: "Alfa", Number: intp(9), Position: "ca", Style: "oportunista", DefStyle: "pressao", Starter: true, Card: cardp(7)},
			{Name: "Beta", Position: "zc", Starter: false},
		}},
		Opp: TeamSheet{Formation: "4-4-2", Players: []Player{
			{Name: "Rival", Number: intp(10), Position: "mat", Style: "ignorado", DefStyle: "ignorado", Starter: true},
		}},
		Instructions: []Instruction{
			{Slot: "defence1", Instruction: "marcacao_individual", OppPlayer: "Rival"},
			{Slot: "attack1", Instruction: "ancoragem", OwnPlayer: "Alfa"},
		},
		Notes: "jogo duro",
	}
}

func TestSheetRoundTrip(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	if _, err := a.Sheet(ctx, "m1"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("Sheet before save = %v, want ErrNotFound", err)
	}
	in := fullSheet()
	if err := a.PutSheet(ctx, in); err != nil {
		t.Fatal(err)
	}
	got, err := a.Sheet(ctx, "m1")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := time.Parse(timeLayout, got.UpdatedAt); err != nil {
		t.Fatalf("updated_at %q: %v", got.UpdatedAt, err)
	}
	want := in
	want.UpdatedAt = got.UpdatedAt
	want.Opp.Players[0].Style, want.Opp.Players[0].DefStyle = "", "" // opponent styles are not stored
	want.Instructions = []Instruction{in.Instructions[1], in.Instructions[0]}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("round trip:\n got %+v\nwant %+v", got, want)
	}
}

func TestSheetEmptySlicesNotNil(t *testing.T) {
	a, _ := open(t)
	if err := a.PutSheet(t.Context(), Sheet{MatchID: "m2"}); err != nil {
		t.Fatal(err)
	}
	got, err := a.Sheet(t.Context(), "m2")
	if err != nil {
		t.Fatal(err)
	}
	if got.Own.Players == nil || got.Opp.Players == nil || got.Instructions == nil {
		t.Fatalf("nil slice in %+v", got)
	}
}

func TestPutSheetReplaces(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	if err := a.PutSheet(ctx, fullSheet()); err != nil {
		t.Fatal(err)
	}
	second := Sheet{MatchID: "m1", Own: TeamSheet{Players: []Player{{Name: "Gama", Starter: true}}}}
	if err := a.PutSheet(ctx, second); err != nil {
		t.Fatal(err)
	}
	got, _ := a.Sheet(ctx, "m1")
	if len(got.Own.Players) != 1 || got.Own.Players[0].Name != "Gama" || len(got.Opp.Players) != 0 ||
		len(got.Instructions) != 0 || got.Own.Formation != "" || got.Notes != "" {
		t.Fatalf("leftovers after second PutSheet: %+v", got)
	}
}

func cardp(v int64) *int64 { return &v }

func TestKnownStyles(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	put := func(id string, players ...Player) {
		t.Helper()
		if err := a.PutSheet(ctx, Sheet{MatchID: id, Own: TeamSheet{Players: players}}); err != nil {
			t.Fatal(err)
		}
		time.Sleep(3 * time.Millisecond) // updated_at has millisecond resolution
	}
	// Two cards of the same player (card 1 and card 4) keep their own styles; a
	// player without a card (typed in) gives none.
	put("old", Player{Name: "Alfa", Style: "oportunista", DefStyle: "pressao", Card: cardp(1)},
		Player{Name: "Beta", Style: "destruidor", Card: cardp(2)})
	put("new", Player{Name: "Alfa", Style: "criador_de_jogadas", Card: cardp(1)}, Player{Name: "Beta", Card: cardp(2)},
		Player{Name: "Gama", DefStyle: "cobertura", Card: cardp(3)}, Player{Name: "Alfa", Style: "pivo", Card: cardp(4)},
		Player{Name: "Delta", Style: "x"})
	got, err := a.KnownStyles(ctx)
	if err != nil {
		t.Fatal(err)
	}
	// Each style comes from the latest sheet that has it.
	want := map[int64]Styles{
		1: {Style: "criador_de_jogadas", DefStyle: "pressao"},
		2: {Style: "destruidor"},
		3: {DefStyle: "cobertura"},
		4: {Style: "pivo"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("KnownStyles = %v, want %v", got, want)
	}
	// Re-saving the older sheet makes it the latest.
	put("old", Player{Name: "Alfa", Style: "oportunista", Card: cardp(1)})
	got, _ = a.KnownStyles(ctx)
	if got[1] != (Styles{Style: "oportunista"}) { // no sheet keeps "pressao" any more
		t.Fatalf("KnownStyles after resave = %v", got)
	}
}

func TestUncardedAndSetCard(t *testing.T) {
	a, _ := open(t)
	ctx := t.Context()
	if err := a.PutSheet(ctx, Sheet{MatchID: "m1",
		Own: TeamSheet{Players: []Player{{Name: "Alfa", Style: "oportunista"}, {Name: "Beta", Card: cardp(2)}}},
		Opp: TeamSheet{Players: []Player{{Name: "Rival"}}}}); err != nil {
		t.Fatal(err)
	}
	refs, err := a.Uncarded(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if want := []PlayerRef{{MatchID: "m1", Idx: 0, Name: "Alfa"}}; !reflect.DeepEqual(refs, want) {
		t.Fatalf("Uncarded = %+v, want %+v", refs, want)
	}
	if err := a.SetCard(ctx, refs[0], 9); err != nil {
		t.Fatal(err)
	}
	got, _ := a.KnownStyles(ctx)
	if want := map[int64]Styles{9: {Style: "oportunista"}}; !reflect.DeepEqual(got, want) {
		t.Fatalf("KnownStyles = %v, want %v", got, want)
	}
	if refs, _ := a.Uncarded(ctx); len(refs) != 0 {
		t.Fatalf("Uncarded after SetCard = %+v", refs)
	}
}

func TestSheetValidation(t *testing.T) {
	a, _ := open(t)
	many := make([]Player, maxPlayers+1)
	cases := map[string]Sheet{
		"no match":        {},
		"too many own":    {MatchID: "v", Own: TeamSheet{Players: many}},
		"too many opp":    {MatchID: "v", Opp: TeamSheet{Players: many}},
		"number low":      {MatchID: "v", Own: TeamSheet{Players: []Player{{Number: intp(0)}}}},
		"number high":     {MatchID: "v", Opp: TeamSheet{Players: []Player{{Number: intp(100)}}}},
		"bad slot":        {MatchID: "v", Instructions: []Instruction{{Slot: "attack3", Instruction: "x"}}},
		"duplicate slot":  {MatchID: "v", Instructions: []Instruction{{Slot: "attack1"}, {Slot: "attack1"}}},
		"empty slot name": {MatchID: "v", Instructions: []Instruction{{Slot: ""}}},
	}
	for name, s := range cases {
		if err := a.PutSheet(t.Context(), s); !errors.Is(err, ErrInvalid) {
			t.Errorf("%s: PutSheet = %v, want ErrInvalid", name, err)
		}
	}
	if _, err := a.Sheet(t.Context(), "v"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("an invalid sheet was stored: %v", err)
	}
	// Exactly the limit is fine.
	if err := a.PutSheet(t.Context(), Sheet{MatchID: "v", Own: TeamSheet{Players: many[:maxPlayers]}}); err != nil {
		t.Fatal(err)
	}
}
