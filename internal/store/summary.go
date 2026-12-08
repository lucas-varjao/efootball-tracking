package store

import (
	"context"
	"database/sql"
	"fmt"
)

// ShotsOnTargetStat is the row of the game's stats screens counted as shots on target.
const ShotsOnTargetStat = "Chutes a gol"

// TeamSetup is how a team lined up, as the lineup screens showed it.
type TeamSetup struct {
	Formation    string `json:"formation"`     // with a fluid formation the attacking one; "" when not read
	DefFormation string `json:"def_formation"` // a fluid formation's defensive one; "" otherwise or not read
	Style        string `json:"style"`         // team playing style as the game names it ("Posse de bola"); "" when not read
}

// setups reads each team's formation and team style from the lineup screens; a
// formation not read there falls back to the hand-written one of the teams table.
// Without a fluid formation the defence layout wins, as in the match sheet's suggestion.
func setups(ctx context.Context, tx *sql.Tx, out []MatchSummary) error {
	found := map[string]TeamSetup{} // match id + "/" + team
	err := each(ctx, tx, `SELECT match_id || '/' || team, coalesce(style, ''),
		CASE WHEN fluid THEN coalesce(nullif(formation_attack, ''), formation, '')
		     ELSE coalesce(nullif(formation_defence, ''), nullif(formation, ''), formation_attack, '') END,
		CASE WHEN fluid THEN coalesce(formation_defence, '') ELSE '' END
		FROM lineups`, []any{}, func(rows *sql.Rows) error {
		var key string
		var t TeamSetup
		if err := rows.Scan(&key, &t.Style, &t.Formation, &t.DefFormation); err != nil {
			return err
		}
		found[key] = t
		return nil
	})
	if err != nil {
		return fmt.Errorf("query lineups: %w", err)
	}
	for i := range out {
		m := &out[i]
		m.Setup = map[string]TeamSetup{}
		for _, t := range m.Teams {
			s := found[m.ID+"/"+t.Team]
			for _, f := range []*string{t.LineupDefence, t.LineupAttack} {
				if s.Formation == "" && f != nil {
					s.Formation = *f
				}
			}
			m.Setup[t.Team] = s
		}
	}
	return nil
}

// shotsOnTarget reads each team's shots on target from the full-time stats screen;
// a match without that screen (or that row) keeps nil.
func shotsOnTarget(ctx context.Context, tx *sql.Tx, out []MatchSummary) error {
	found := map[string]map[string]int{}
	err := each(ctx, tx, `SELECT g.match_id, t.team, CASE t.side WHEN 'home' THEN g.home ELSE g.away END
		FROM game_stats g JOIN teams t ON t.match_id = g.match_id
		WHERE g.moment = 'full' AND g.stat = ?`, ShotsOnTargetStat, func(rows *sql.Rows) error {
		var id, team string
		var n float64
		if err := rows.Scan(&id, &team, &n); err != nil {
			return err
		}
		if found[id] == nil {
			found[id] = map[string]int{}
		}
		found[id][team] = int(n)
		return nil
	})
	if err != nil {
		return fmt.Errorf("query shots on target: %w", err)
	}
	for i := range out {
		if s, ok := found[out[i].ID]; ok && len(s) == 2 {
			out[i].ShotsOnTarget = s
		}
	}
	return nil
}
