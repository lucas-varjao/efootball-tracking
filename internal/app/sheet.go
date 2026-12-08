package app

import (
	"context"
	"database/sql"
	"fmt"
	"slices"
	"time"
)

const maxPlayers = 23

// slots lists the instruction slots in display order.
var slots = []string{"attack1", "attack2", "defence1", "defence2"}

type Player struct {
	Name     string `json:"name"`
	Number   *int   `json:"number"`
	Position string `json:"position"`  // position key
	Style    string `json:"style"`     // attacking player_style key; own side only, "" for opp
	DefStyle string `json:"def_style"` // defensive player_style key; own side only
	Starter  bool   `json:"starter"`
	Card     *int64 `json:"card"` // card identity from the lineup screen; null when typed in
}

// Styles are a player's attacking and defensive playing styles.
type Styles struct {
	Style    string `json:"style"`
	DefStyle string `json:"def_style"`
}

type TeamSheet struct {
	Style string `json:"style"` // team_style key
	// Fluid: the team lines up differently with and without the ball. Formation is
	// then the attacking formation and DefFormation the defensive one; without it
	// Formation is the only one and DefFormation is "".
	Fluid        bool     `json:"fluid"`
	Formation    string   `json:"formation"` // e.g. "4-2-1-3"
	DefFormation string   `json:"def_formation"`
	Coach        string   `json:"coach"`
	Players      []Player `json:"players"` // ordered (idx); never null in JSON
}

// defFormation is what is stored as the defensive formation: none without a fluid formation.
func (t TeamSheet) defFormation() string {
	if !t.Fluid {
		return ""
	}
	return t.DefFormation
}

type Instruction struct {
	Slot        string `json:"slot"`        // attack1 | attack2 | defence1 | defence2
	Instruction string `json:"instruction"` // instruction key
	OwnPlayer   string `json:"own_player"`  // name of my player it applies to ("" if none)
	OppPlayer   string `json:"opp_player"`  // name of the opponent targeted ("" if none)
}

type Sheet struct {
	MatchID      string        `json:"match_id"`
	UpdatedAt    string        `json:"updated_at"` // set by PutSheet
	Own          TeamSheet     `json:"own"`        // the user's team (radar team "a")
	Opp          TeamSheet     `json:"opp"`
	Instructions []Instruction `json:"instructions"` // never null in JSON
	Notes        string        `json:"notes"`
}

func validateSheet(s Sheet) error {
	if s.MatchID == "" {
		return invalid("a partida não pode ser vazia")
	}
	for _, e := range []struct {
		side string
		t    TeamSheet
	}{{"próprio", s.Own}, {"adversário", s.Opp}} {
		side, t := e.side, e.t
		if len(t.Players) > maxPlayers {
			return invalid("time %s com %d jogadores (máximo %d)", side, len(t.Players), maxPlayers)
		}
		for i, p := range t.Players {
			if p.Number != nil && (*p.Number < 1 || *p.Number > 99) {
				return invalid("time %s, jogador %d: número %d fora de 1 a 99", side, i+1, *p.Number)
			}
		}
	}
	seen := map[string]bool{}
	for _, in := range s.Instructions {
		if !slices.Contains(slots, in.Slot) {
			return invalid("posição de instrução %q desconhecida", in.Slot)
		}
		if seen[in.Slot] {
			return invalid("posição de instrução %q repetida", in.Slot)
		}
		seen[in.Slot] = true
	}
	return nil
}

// PutSheet stores the sheet of a match, replacing any earlier one, and sets UpdatedAt.
func (a *App) PutSheet(ctx context.Context, s Sheet) error {
	if err := validateSheet(s); err != nil {
		return err
	}
	tx, err := a.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	_, err = tx.ExecContext(ctx, `
INSERT INTO sheets (match_id, own_style, own_fluid, own_formation, own_def_formation, own_coach,
                    opp_style, opp_fluid, opp_formation, opp_def_formation, opp_coach, notes, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (match_id) DO UPDATE SET
    own_style = excluded.own_style, own_fluid = excluded.own_fluid, own_formation = excluded.own_formation,
    own_def_formation = excluded.own_def_formation, own_coach = excluded.own_coach,
    opp_style = excluded.opp_style, opp_fluid = excluded.opp_fluid, opp_formation = excluded.opp_formation,
    opp_def_formation = excluded.opp_def_formation, opp_coach = excluded.opp_coach,
    notes = excluded.notes, updated_at = excluded.updated_at`,
		s.MatchID, s.Own.Style, boolInt(s.Own.Fluid), s.Own.Formation, s.Own.defFormation(), s.Own.Coach,
		s.Opp.Style, boolInt(s.Opp.Fluid), s.Opp.Formation, s.Opp.defFormation(), s.Opp.Coach,
		s.Notes, formatTime(time.Now()))
	if err != nil {
		return err
	}
	for _, table := range []string{"sheet_players", "sheet_instructions"} {
		if _, err := tx.ExecContext(ctx, "DELETE FROM "+table+" WHERE match_id = ?", s.MatchID); err != nil {
			return err
		}
	}
	for side, t := range map[string]TeamSheet{"own": s.Own, "opp": s.Opp} {
		for i, p := range t.Players {
			style, def := p.Style, p.DefStyle
			if side == "opp" {
				style, def = "", "" // styles are tracked for the user's players only
			}
			if _, err := tx.ExecContext(ctx,
				`INSERT INTO sheet_players (match_id, side, idx, name, number, position, style, def_style, starter, card_id)
				 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
				s.MatchID, side, i, p.Name, p.Number, p.Position, style, def, boolInt(p.Starter), p.Card); err != nil {
				return err
			}
		}
	}
	for _, in := range s.Instructions {
		if _, err := tx.ExecContext(ctx,
			`INSERT INTO sheet_instructions (match_id, slot, instruction, own_player, opp_player) VALUES (?, ?, ?, ?, ?)`,
			s.MatchID, in.Slot, in.Instruction, in.OwnPlayer, in.OppPlayer); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// Sheet returns the saved sheet of a match, or ErrNotFound.
func (a *App) Sheet(ctx context.Context, matchID string) (Sheet, error) {
	tx, err := a.db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return Sheet{}, err
	}
	defer tx.Rollback()
	s := Sheet{MatchID: matchID, Own: TeamSheet{Players: []Player{}}, Opp: TeamSheet{Players: []Player{}}, Instructions: []Instruction{}}
	err = tx.QueryRowContext(ctx, `
SELECT own_style, own_fluid, own_formation, own_def_formation, own_coach,
       opp_style, opp_fluid, opp_formation, opp_def_formation, opp_coach, notes, updated_at
FROM sheets WHERE match_id = ?`, matchID).Scan(
		&s.Own.Style, &s.Own.Fluid, &s.Own.Formation, &s.Own.DefFormation, &s.Own.Coach,
		&s.Opp.Style, &s.Opp.Fluid, &s.Opp.Formation, &s.Opp.DefFormation, &s.Opp.Coach, &s.Notes, &s.UpdatedAt)
	if err == sql.ErrNoRows {
		return Sheet{}, fmt.Errorf("%w: ficha da partida %s", ErrNotFound, matchID)
	}
	if err != nil {
		return Sheet{}, err
	}
	if err := loadPlayers(ctx, tx, &s); err != nil {
		return Sheet{}, err
	}
	if err := loadInstructions(ctx, tx, &s); err != nil {
		return Sheet{}, err
	}
	return s, nil
}

func loadPlayers(ctx context.Context, tx *sql.Tx, s *Sheet) error {
	rows, err := tx.QueryContext(ctx,
		`SELECT side, name, number, position, style, def_style, starter, card_id FROM sheet_players WHERE match_id = ? ORDER BY side, idx`, s.MatchID)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var side string
		var p Player
		var number sql.NullInt64
		var starter int
		if err := rows.Scan(&side, &p.Name, &number, &p.Position, &p.Style, &p.DefStyle, &starter, &p.Card); err != nil {
			return err
		}
		if number.Valid {
			n := int(number.Int64)
			p.Number = &n
		}
		p.Starter = starter == 1
		if side == "own" {
			s.Own.Players = append(s.Own.Players, p)
		} else {
			s.Opp.Players = append(s.Opp.Players, p)
		}
	}
	return rows.Err()
}

func loadInstructions(ctx context.Context, tx *sql.Tx, s *Sheet) error {
	rows, err := tx.QueryContext(ctx,
		`SELECT slot, instruction, own_player, opp_player FROM sheet_instructions WHERE match_id = ?`, s.MatchID)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var in Instruction
		if err := rows.Scan(&in.Slot, &in.Instruction, &in.OwnPlayer, &in.OppPlayer); err != nil {
			return err
		}
		s.Instructions = append(s.Instructions, in)
	}
	if err := rows.Err(); err != nil {
		return err
	}
	slices.SortFunc(s.Instructions, func(x, y Instruction) int {
		return slices.Index(slots, x.Slot) - slices.Index(slots, y.Slot)
	})
	return nil
}

// KnownStyles maps each card of the user's players to its styles: each one
// (attacking, defensive) from the most recently updated sheet that has it.
func (a *App) KnownStyles(ctx context.Context) (map[int64]Styles, error) {
	rows, err := a.db.QueryContext(ctx, `
SELECT p.card_id, p.style, p.def_style FROM sheet_players p JOIN sheets s ON s.match_id = p.match_id
WHERE p.side = 'own' AND p.card_id IS NOT NULL AND (p.style <> '' OR p.def_style <> '')
ORDER BY s.updated_at, s.match_id, p.idx`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	styles := map[int64]Styles{}
	for rows.Next() {
		var card int64
		var style, def string
		if err := rows.Scan(&card, &style, &def); err != nil {
			return nil, err
		}
		known := styles[card] // later rows are newer sheets
		if style != "" {
			known.Style = style
		}
		if def != "" {
			known.DefStyle = def
		}
		styles[card] = known
	}
	return styles, rows.Err()
}

// PlayerRef is a saved sheet's own player.
type PlayerRef struct {
	MatchID string
	Idx     int
	Name    string
}

// Uncarded lists the user's players in saved sheets without a card: sheets
// saved before cards existed, and players typed in by hand.
func (a *App) Uncarded(ctx context.Context) ([]PlayerRef, error) {
	rows, err := a.db.QueryContext(ctx,
		`SELECT match_id, idx, name FROM sheet_players WHERE side = 'own' AND card_id IS NULL ORDER BY match_id, idx`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []PlayerRef
	for rows.Next() {
		var p PlayerRef
		if err := rows.Scan(&p.MatchID, &p.Idx, &p.Name); err != nil {
			return nil, err
		}
		out = append(out, p)
	}
	return out, rows.Err()
}

// SetCard sets the card of a saved sheet's own player.
func (a *App) SetCard(ctx context.Context, p PlayerRef, card int64) error {
	_, err := a.db.ExecContext(ctx,
		`UPDATE sheet_players SET card_id = ? WHERE match_id = ? AND side = 'own' AND idx = ? AND card_id IS NULL`,
		card, p.MatchID, p.Idx)
	return err
}
