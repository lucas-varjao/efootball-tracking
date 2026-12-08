package app

import (
	"context"
	"fmt"
)

// SheetStatus says how far a saved match sheet is filled in.
type SheetStatus struct {
	// Missing lists, in Portuguese, what the sheet still lacks to count as filled in;
	// empty (never null in JSON) when it is complete.
	Missing []string `json:"missing"`
}

// SheetSummary is what the match list needs from a saved sheet: its status and the
// team style (catalogue key) and formations typed for each team.
type SheetSummary struct {
	Status   SheetStatus
	Own, Opp SetupTyped
}

// SetupTyped is a team's style and formations in a saved sheet (see TeamSheet).
type SetupTyped struct {
	Style                   string
	Fluid                   bool
	Formation, DefFormation string
}

// ownFill counts what the user's side of a sheet has filled in. Only that side
// counts toward completeness: the opponent's may stay incomplete.
type ownFill struct {
	SetupTyped
	players, noPosition int
	noStyle, noDefStyle int
}

// missing lists what the own side lacks: team style, formation (both of a fluid
// one), at least one player, and every player's position, attacking and
// defensive styles (substitutes too).
func (t ownFill) missing() []string {
	out := []string{}
	if t.Style == "" {
		out = append(out, "estilo de jogo do time")
	}
	switch {
	case !t.Fluid && t.Formation == "":
		out = append(out, "formação")
	case t.Fluid && t.Formation == "":
		out = append(out, "formação ofensiva")
	}
	if t.Fluid && t.DefFormation == "" {
		out = append(out, "formação defensiva")
	}
	if t.players == 0 {
		return append(out, "jogadores")
	}
	for _, c := range []struct {
		n    int
		what string
	}{{t.noPosition, "posição"}, {t.noStyle, "estilo ofensivo"}, {t.noDefStyle, "estilo defensivo"}} {
		if c.n > 0 {
			out = append(out, fmt.Sprintf("%s de %d jogador%s", c.what, c.n, plural(c.n)))
		}
	}
	return out
}

func plural(n int) string {
	if n == 1 {
		return ""
	}
	return "es"
}

// SheetSummaries returns the summary of every saved sheet, by match id. A match
// without a saved sheet has no entry.
func (a *App) SheetSummaries(ctx context.Context) (map[string]SheetSummary, error) {
	rows, err := a.db.QueryContext(ctx, `
SELECT s.match_id, s.own_style, s.own_fluid, s.own_formation, s.own_def_formation,
       s.opp_style, s.opp_fluid, s.opp_formation, s.opp_def_formation,
       count(p.idx),
       coalesce(sum(p.position = ''), 0),
       coalesce(sum(p.style = ''), 0),
       coalesce(sum(p.def_style = ''), 0)
FROM sheets s LEFT JOIN sheet_players p ON p.match_id = s.match_id AND p.side = 'own'
GROUP BY s.match_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]SheetSummary{}
	for rows.Next() {
		var id string
		var sum SheetSummary
		var own ownFill
		if err := rows.Scan(&id, &sum.Own.Style, &sum.Own.Fluid, &sum.Own.Formation, &sum.Own.DefFormation,
			&sum.Opp.Style, &sum.Opp.Fluid, &sum.Opp.Formation, &sum.Opp.DefFormation,
			&own.players, &own.noPosition, &own.noStyle, &own.noDefStyle); err != nil {
			return nil, err
		}
		own.SetupTyped = sum.Own
		sum.Status = SheetStatus{Missing: own.missing()}
		out[id] = sum
	}
	return out, rows.Err()
}
