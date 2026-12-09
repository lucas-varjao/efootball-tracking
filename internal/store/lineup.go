package store

import (
	"context"
	"database/sql"
	"strings"
	"unicode"
	"unicode/utf8"
)

// Lineup is a team's lineup screen as read by OCR (lineup.py): text as the
// game shows it, images as paths under the media directory.
type Lineup struct {
	Team             string  `json:"team"`
	Coach            *string `json:"coach"`
	CoachImage       *string `json:"coach_image"`
	Style            *string `json:"style"`
	Layout           string  `json:"layout"` // "attack", "defence" or "" (unlabelled) for the cards
	Formation        *string `json:"formation"`
	FormationAttack  *string `json:"formation_attack"`
	FormationDefence *string `json:"formation_defence"`
	// Fluid says the team lines up differently with and without the ball (the
	// screen's attack / defence tabs); nil for matches processed before it was read.
	Fluid   *bool        `json:"fluid"`
	Players []LineupCard `json:"players"`
}

// LineupCard is one player card; X/Y place it on the lineup pitch (0..1,
// Y = 0 at the team's own goal line) and Role is the report role it matched.
type LineupCard struct {
	Position string  `json:"position"` // in-game abbreviation, "" when not read
	Name     string  `json:"name"`
	Number   *int    `json:"number"`
	Rating   *int    `json:"rating"`
	X        float64 `json:"x"`
	Y        float64 `json:"y"`
	Role     *int    `json:"role"`
	Image    *string `json:"image"`
	Card     *int64  `json:"card"` // card identity (cards.py), the same card version across matches
	// At places the card on each layout of a fluid formation ("attack", "defence")
	// where it was read; empty otherwise.
	At map[string]PitchPoint `json:"at"`
}

// PitchPoint is a place on the lineup pitch, as LineupCard.X / Y.
type PitchPoint struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
}

// DetectedInstruction is an individual-instruction slot read from the game.
type DetectedInstruction struct {
	Slot        string  `json:"slot"`
	Instruction string  `json:"instruction"`
	Player      *string `json:"player"`
}

// LineupChange is a setting seen changed after kickoff (half-time, a pause).
type LineupChange struct {
	TS    float64 `json:"t_s"`
	Team  string  `json:"team"`
	What  string  `json:"what"` // style, formation[_attack|_defence], attack1..defence2, target:<instruction>
	Value string  `json:"value"`
}

// Lineups holds what the lineup and instructions screens of a match showed
// at kickoff, and what changed later.
type Lineups struct {
	Teams        []Lineup              `json:"teams"`
	Instructions []DetectedInstruction `json:"instructions"`
	Changes      []LineupChange        `json:"changes"`
}

func (s *Store) lineups(ctx context.Context, tx *sql.Tx, id string) (Lineups, error) {
	out := Lineups{Teams: []Lineup{}, Instructions: []DetectedInstruction{}, Changes: []LineupChange{}}
	err := each(ctx, tx, `SELECT team, coach, coach_image, style, layout, formation, formation_attack,
		formation_defence, fluid FROM lineups WHERE match_id = ? ORDER BY team`, id, func(rows *sql.Rows) error {
		l := Lineup{Players: []LineupCard{}}
		err := rows.Scan(&l.Team, &l.Coach, &l.CoachImage, &l.Style, &l.Layout, &l.Formation,
			&l.FormationAttack, &l.FormationDefence, &l.Fluid)
		out.Teams = append(out.Teams, l)
		return err
	})
	if err != nil {
		return out, err
	}
	for i := range out.Teams {
		t := &out.Teams[i]
		err = each(ctx, tx, `SELECT p.position, p.name, p.number, p.rating, p.x, p.y, p.role, p.image, c.card_id
			FROM lineup_players p LEFT JOIN lineup_cards c USING (match_id, team, idx)
			WHERE p.match_id = ? AND p.team = ? ORDER BY p.idx`, []any{id, t.Team}, func(rows *sql.Rows) error {
			c := LineupCard{At: map[string]PitchPoint{}}
			err := rows.Scan(&c.Position, &c.Name, &c.Number, &c.Rating, &c.X, &c.Y, &c.Role, &c.Image, &c.Card)
			t.Players = append(t.Players, c)
			return err
		})
		if err != nil {
			return out, err
		}
		err = each(ctx, tx, `SELECT idx, layout, x, y FROM lineup_layouts WHERE match_id = ? AND team = ?`,
			[]any{id, t.Team}, func(rows *sql.Rows) error {
				var idx int
				var layout string
				var p PitchPoint
				if err := rows.Scan(&idx, &layout, &p.X, &p.Y); err != nil {
					return err
				}
				if idx >= 1 && idx <= len(t.Players) { // idx is 1-based and dense (lineup_players)
					t.Players[idx-1].At[layout] = p
				}
				return nil
			})
		if err != nil {
			return out, err
		}
	}
	err = each(ctx, tx, `SELECT slot, instruction, player FROM lineup_instructions
		WHERE match_id = ? ORDER BY slot`, id, func(rows *sql.Rows) error {
		var d DetectedInstruction
		err := rows.Scan(&d.Slot, &d.Instruction, &d.Player)
		out.Instructions = append(out.Instructions, d)
		return err
	})
	if err != nil {
		return out, err
	}
	err = each(ctx, tx, `SELECT t_s, team, what, value FROM lineup_changes
		WHERE match_id = ? ORDER BY t_s, team, what`, id, func(rows *sql.Rows) error {
		var c LineupChange
		err := rows.Scan(&c.TS, &c.Team, &c.What, &c.Value)
		out.Changes = append(out.Changes, c)
		return err
	})
	if err != nil {
		return out, err
	}
	return out, fillFromOtherMatches(ctx, tx, id, out.Teams)
}

// cardReads is what the lineup screens of every match read for one card.
type cardReads struct {
	names     map[string]int // name as read -> matches
	positions map[string]int
}

// fillFromOtherMatches mends this match's reads with what other matches read
// for the same card (same art = same card): a name that is empty, three
// characters or fewer, or a shorter fragment of the card's best name, and an
// empty position. Done at read time, so matches processed before cards
// existed benefit as soon as they have card ids. The stored rows are not touched.
func fillFromOtherMatches(ctx context.Context, tx *sql.Tx, id string, teams []Lineup) error {
	reads := map[int64]*cardReads{}
	err := each(ctx, tx, `SELECT c.card_id, p.name, p.position, count(*)
		FROM lineup_cards c JOIN lineup_players p USING (match_id, team, idx)
		WHERE c.card_id IN (SELECT card_id FROM lineup_cards WHERE match_id = ?)
		GROUP BY c.card_id, p.name, p.position`, id, func(rows *sql.Rows) error {
		var card int64
		var name, pos string
		var n int
		if err := rows.Scan(&card, &name, &pos, &n); err != nil {
			return err
		}
		r := reads[card]
		if r == nil {
			r = &cardReads{names: map[string]int{}, positions: map[string]int{}}
			reads[card] = r
		}
		r.names[name] += n
		if pos != "" {
			r.positions[pos] += n
		}
		return nil
	})
	if err != nil {
		return err
	}
	for i := range teams {
		for j := range teams[i].Players {
			p := &teams[i].Players[j]
			if p.Card == nil || reads[*p.Card] == nil {
				continue
			}
			r := reads[*p.Card]
			if best := r.bestName(); best != "" && brokenName(p.Name, best) {
				p.Name = best
			}
			if p.Position == "" {
				p.Position = r.bestPosition()
			}
		}
	}
	return nil
}

// minNameRunes: a read of up to this many characters ("pe") is never a full name.
const minNameRunes = 3

// bestName is the most frequent full read (longer than minNameRunes); ties go
// to the longest, then alphabetically so the choice is stable.
func (r *cardReads) bestName() string {
	best, bestN := "", 0
	for name, n := range r.names {
		name = strings.TrimSpace(name)
		if utf8.RuneCountInString(name) <= minNameRunes {
			continue
		}
		longer := utf8.RuneCountInString(name) - utf8.RuneCountInString(best)
		if n > bestN || n == bestN && (longer > 0 || longer == 0 && name < best) {
			best, bestN = name, n
		}
	}
	return best
}

// bestPosition is the most frequent non-empty position (ties: alphabetical); "" without any.
func (r *cardReads) bestPosition() string {
	best, bestN := "", 0
	for pos, n := range r.positions {
		if n > bestN || n == bestN && pos < best {
			best, bestN = pos, n
		}
	}
	return best
}

// brokenName says whether a read should give way to the card's best name: it
// is empty or very short, or it is a shorter fragment of it (case and accents
// ignored). A read that is as long as the best name or longer is kept: it is a
// different name, not a bad read of this one.
func brokenName(name, best string) bool {
	name = strings.TrimSpace(name)
	n, b := utf8.RuneCountInString(name), utf8.RuneCountInString(best)
	if n >= b {
		return false
	}
	return n <= minNameRunes || strings.Contains(fold(best), fold(name))
}

// fold lower-cases, strips the accents of Latin letters and drops the spaces:
// the OCR sometimes loses the one between words ("RaphaëlVarane"), and a
// fragment read with it ("Raphaël V") must still match.
func fold(s string) string {
	return strings.Map(func(r rune) rune {
		r = unicode.ToLower(r)
		if b, ok := unaccent[r]; ok {
			return b
		}
		return r
	}, strings.Join(strings.Fields(s), ""))
}

var unaccent = func() map[rune]rune {
	m := map[rune]rune{}
	for plain, accented := range map[rune]string{
		'a': "áàâãäåā", 'e': "éèêëē", 'i': "íìîïī", 'o': "óòôõöøō", 'u': "úùûüū",
		'c': "çć", 'n': "ñń", 'y': "ýÿ", 's': "šś", 'z': "žźż", 'l': "ł", 'd': "đ",
	} {
		for _, r := range accented {
			m[r] = plain
		}
	}
	return m
}()

// Lineups returns the lineup screens read for one match (empty when none were seen).
func (s *Store) Lineups(ctx context.Context, id string) (Lineups, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return Lineups{}, err
	}
	defer tx.Rollback()
	return s.lineups(ctx, tx, id)
}
