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

// teamFill counts what one side of a sheet has filled in.
type teamFill struct {
	style, formation    string
	players, noPosition int
	noStyle, noDefStyle int // own side only: the opponent's player styles are not tracked
}

// missing lists what a side lacks: team style, formation, at least one player, and
// every player's position; on the own side also every player's attacking and
// defensive styles.
func (t teamFill) missing(own bool) []string {
	side := "adversário"
	if own {
		side = "seu time"
	}
	var out []string
	if t.style == "" {
		out = append(out, "estilo de jogo do time ("+side+")")
	}
	if t.formation == "" {
		out = append(out, "formação ("+side+")")
	}
	if t.players == 0 {
		return append(out, "jogadores ("+side+")")
	}
	count := func(n int, what string) {
		if n > 0 {
			out = append(out, fmt.Sprintf("%s de %d jogador%s (%s)", what, n, plural(n), side))
		}
	}
	count(t.noPosition, "posição")
	if own {
		count(t.noStyle, "estilo ofensivo")
		count(t.noDefStyle, "estilo defensivo")
	}
	return out
}

func plural(n int) string {
	if n == 1 {
		return ""
	}
	return "es"
}

// SheetStatuses returns the status of every saved sheet, by match id. A match
// without a saved sheet has no entry.
func (a *App) SheetStatuses(ctx context.Context) (map[string]SheetStatus, error) {
	rows, err := a.db.QueryContext(ctx, `
SELECT s.match_id, s.own_style, s.own_formation, s.opp_style, s.opp_formation,
       coalesce(sum(p.side = 'own'), 0),
       coalesce(sum(p.side = 'own' AND p.position = ''), 0),
       coalesce(sum(p.side = 'own' AND p.style = ''), 0),
       coalesce(sum(p.side = 'own' AND p.def_style = ''), 0),
       coalesce(sum(p.side = 'opp'), 0),
       coalesce(sum(p.side = 'opp' AND p.position = ''), 0)
FROM sheets s LEFT JOIN sheet_players p ON p.match_id = s.match_id
GROUP BY s.match_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]SheetStatus{}
	for rows.Next() {
		var id string
		var own, opp teamFill
		if err := rows.Scan(&id, &own.style, &own.formation, &opp.style, &opp.formation,
			&own.players, &own.noPosition, &own.noStyle, &own.noDefStyle, &opp.players, &opp.noPosition); err != nil {
			return nil, err
		}
		out[id] = SheetStatus{Missing: append(append([]string{}, own.missing(true)...), opp.missing(false)...)}
	}
	return out, rows.Err()
}
