package api_test

import (
	"fmt"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// read is a card as one match's lineup screen read it.
type read struct {
	card      int64
	pos, name string
}

// squadRows is a team's lineup in a match: players (their idx is the order given) and their cards.
func squadRows(match, team string, reads ...read) []string {
	rows := []string{fmt.Sprintf(`INSERT INTO lineups VALUES ('%s', '%s', NULL, NULL, NULL, '', NULL, NULL, NULL, 0)`, match, team)}
	for i, r := range reads {
		rows = append(rows,
			fmt.Sprintf(`INSERT INTO lineup_players VALUES ('%s', '%s', %d, '%s', '%s', NULL, NULL, 0.5, 0.5, NULL, NULL)`,
				match, team, i+1, r.pos, r.name),
			fmt.Sprintf(`INSERT OR IGNORE INTO cards VALUES (%d, '%s', NULL)`, r.card, r.name),
			fmt.Sprintf(`INSERT INTO lineup_cards VALUES ('%s', '%s', %d, %d, NULL)`, match, team, i+1, r.card))
	}
	return rows
}

// matchRows adds a match (Lucas "a" at home against "b") to the seed's m1.
func matchRows(id string) []string {
	return []string{
		fmt.Sprintf(`INSERT INTO matches VALUES ('%s', 60, 900, 450, 5, '2026-12-06T20:00:00Z', NULL)`, id),
		fmt.Sprintf(`INSERT INTO teams VALUES ('%s', 'a', 'home', 'BAR', 'Barcelona', 'cyan', 'Lucas', NULL, NULL)`, id),
		fmt.Sprintf(`INSERT INTO teams VALUES ('%s', 'b', 'away', 'MUN', 'Manchester United', 'white', 'CPU', NULL, NULL)`, id),
	}
}

// squad is n anonymous players with consecutive cards from first.
func squad(first int64, n int) []read {
	var out []read
	for i := range n {
		out = append(out, read{card: first + int64(i), pos: "ZC", name: fmt.Sprintf("Jogador %d", first+int64(i))})
	}
	return out
}

func join(parts ...[]string) []string {
	var out []string
	for _, p := range parts {
		out = append(out, p...)
	}
	return out
}

func opponentsOf(t *testing.T, extra []string) map[string]*store.Opponent {
	t.Helper()
	var got []store.MatchSummary
	get(t, server(t, extra...).URL+"/api/matches", 200, &got)
	out := map[string]*store.Opponent{}
	for _, m := range got {
		out[m.ID] = m.Opponent
	}
	return out
}

func TestOpponentClusters(t *testing.T) {
	// m1 is the seed's match. The opponent's cards:
	//   m1  1..11                   m2  1..8 + 3 others (8 shared with m1: the same opponent)
	//   m3  1..7 + 4 others         (7 shared with m1 and m2: another opponent)
	//   m4  40..50                  m5  40..43 + 99 (5 cards, 4 shared with m4 = 70 % rounded up)
	//   m6  1, 2, 3                 (too few cards to say) m7: no opponent lineup read
	var rows [][]string
	for _, m := range []struct {
		id    string
		cards []read
	}{
		{"m1", squad(1, 11)},
		{"m2", append(squad(1, 8), squad(20, 3)...)},
		{"m3", append(squad(1, 7), squad(30, 4)...)},
		{"m4", squad(40, 11)},
		{"m5", append(squad(40, 4), squad(99, 1)...)},
		{"m6", squad(1, 3)},
		{"m7", nil},
	} {
		if m.id != "m1" {
			rows = append(rows, matchRows(m.id))
		}
		if m.cards != nil {
			rows = append(rows, squadRows(m.id, "b", m.cards...))
		}
	}
	got := opponentsOf(t, join(rows...))

	want := map[string]store.Opponent{
		"m1": {Key: "m1", Nth: 1, Total: 2}, "m2": {Key: "m1", Nth: 2, Total: 2},
		"m3": {Key: "m3", Nth: 1, Total: 1},
		"m4": {Key: "m4", Nth: 1, Total: 2}, "m5": {Key: "m4", Nth: 2, Total: 2},
		"m6": {Key: "m6", Nth: 1, Total: 1},
	}
	for id, w := range want {
		if g := got[id]; g == nil || *g != w {
			t.Errorf("%s opponent = %+v, want %+v", id, g, w)
		}
	}
	if got["m7"] != nil {
		t.Errorf("m7 without opponent cards = %+v, want null", got["m7"])
	}
}

// A squad that rotates a few players per match links the chain, the first match is the key.
func TestOpponentChain(t *testing.T) {
	got := opponentsOf(t, join(
		squadRows("m1", "b", squad(1, 11)...),
		matchRows("m2"), squadRows("m2", "b", squad(4, 11)...), // 8 shared with m1
		matchRows("m3"), squadRows("m3", "b", squad(7, 11)...), // 8 shared with m2, 5 with m1
	))
	for id, nth := range map[string]int{"m1": 1, "m2": 2, "m3": 3} {
		if g := got[id]; g == nil || *g != (store.Opponent{Key: "m1", Nth: nth, Total: 3}) {
			t.Errorf("%s opponent = %+v, want m1 %d of 3", id, g, nth)
		}
	}
}

// Another team's cards do not make an opponent: only team "b" counts.
func TestOpponentIgnoresOwnTeam(t *testing.T) {
	got := opponentsOf(t, join(
		squadRows("m1", "a", squad(1, 11)...), squadRows("m1", "b", squad(100, 11)...),
		matchRows("m2"), squadRows("m2", "a", squad(1, 11)...), squadRows("m2", "b", squad(200, 11)...),
	))
	if g := got["m2"]; g == nil || *g != (store.Opponent{Key: "m2", Nth: 1, Total: 1}) {
		t.Fatalf("m2 opponent = %+v, want alone", g)
	}
}

// The same card read badly in one match is filled from the others.
func TestLineupFillFromOtherMatches(t *testing.T) {
	rd := func(card int64, pos, name string) read { return read{card, pos, name} }
	srv := server(t, join(
		// m1 (the seed) and m3 read the cards well; m2 is the broken one, its team "a" is checked.
		squadRows("m1", "a",
			rd(1, "ZC", "Raphaël Varane"), rd(2, "VOL", "Tchouaméni"), rd(3, "PE", "Forlán"),
			rd(4, "ZC", "Pedri"), rd(5, "ZC", "Pedri"), rd(6, "ZC", "Cubarsí"), rd(7, "GO", "Joan García")),
		matchRows("m3"), squadRows("m3", "a",
			rd(1, "ZC", "Raphaël Varane"), rd(2, "VOL", "Tchouaméni"), rd(3, "PE", "Forlán"),
			rd(4, "ZC", "Pedri"), rd(5, "ZC", "Pedri"), rd(6, "ZC", "Cubarsí"), rd(7, "GO", "Joan García")),
		matchRows("m2"), squadRows("m2", "a",
			rd(1, "ZC", "Raphaël V"),      // fragment of the best name
			rd(2, "", "Tchouaméni"),       // position not read
			rd(3, "", ""),                 // nothing read
			rd(4, "ZC", "pe"),             // very short
			rd(5, "ZC", "Pedri González"), // longer than the best name: kept
			rd(6, "ZC", "nou Cubarsí"),    // another name of the same length class: kept
			rd(7, "GO", "Joan"),           // fragment (prefix) of the best name
		),
	)...)
	var got store.Report
	get(t, srv.URL+"/api/matches/m2", 200, &got)
	var seen []string
	for _, p := range got.Lineups.Teams[0].Players {
		seen = append(seen, p.Name+"/"+p.Position)
	}
	want := []string{"Raphaël Varane/ZC", "Tchouaméni/VOL", "Forlán/PE", "Pedri/ZC", "Pedri González/ZC", "nou Cubarsí/ZC", "Joan García/GO"}
	if fmt.Sprint(seen) != fmt.Sprint(want) {
		t.Fatalf("m2 players = %q\nwant %q", seen, want)
	}

	// Matches already complete are unchanged; the stored rows are not rewritten.
	var first store.Report
	get(t, srv.URL+"/api/matches/m1", 200, &first)
	if p := first.Lineups.Teams[0].Players[0]; p.Name != "Raphaël Varane" {
		t.Fatalf("m1 first player = %+v", p)
	}

	// The match sheet suggestion is built from the same lineups.
	var sheet sheetReply
	send(t, "GET", srv.URL+"/api/matches/m2/sheet", "", 200, &sheet)
	if p := sheet.Sheet.Own.Players[3]; p.Name != "Pedri" || p.Position != "cb" {
		t.Fatalf("m2 sheet player 4 = %+v, want Pedri, cb", p)
	}
}

// The best name may have lost its space in the OCR ("RaphaëlVarane", real
// data): the fragment read with the space is still a fragment of it.
func TestLineupFillIgnoresSpaces(t *testing.T) {
	srv := server(t, join(
		squadRows("m1", "b", read{1, "ZC", "RaphaëlVarane"}),
		matchRows("m2"), squadRows("m2", "b", read{1, "ZC", "Raphaël V"}),
	)...)
	var got store.Report
	get(t, srv.URL+"/api/matches/m2", 200, &got)
	if p := got.Lineups.Teams[0].Players[0]; p.Name != "RaphaëlVarane" {
		t.Fatalf("player = %+v, want the fragment replaced", p)
	}
}

// With a single read of a card there is nothing to fill from.
func TestLineupFillNeedsAnotherRead(t *testing.T) {
	srv := server(t, squadRows("m1", "a", read{1, "", "pe"})...)
	var got store.Report
	get(t, srv.URL+"/api/matches/m1", 200, &got)
	if p := got.Lineups.Teams[0].Players[0]; p.Name != "pe" || p.Position != "" {
		t.Fatalf("player = %+v, want the read kept", p)
	}
}
