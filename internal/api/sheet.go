package api

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"unicode"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

const maxBody = 1 << 20 // 1 MB

// decode reads a JSON request body, rejecting unknown fields and oversized bodies.
func decode(w http.ResponseWriter, r *http.Request, v any) error {
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, maxBody))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		return fmt.Errorf("%w: corpo da requisição: %v", app.ErrInvalid, err)
	}
	if dec.More() {
		return fmt.Errorf("%w: corpo da requisição com conteúdo extra", app.ErrInvalid)
	}
	return nil
}

func (s *Server) catalog(w http.ResponseWriter, r *http.Request) {
	items, err := s.app.Catalog(r.Context())
	reply(w, r, items, err)
}

func (s *Server) putItem(w http.ResponseWriter, r *http.Request) {
	var it app.Item
	if err := decode(w, r, &it); err != nil {
		reply(w, r, nil, err)
		return
	}
	it.Kind, it.Key = r.PathValue("kind"), r.PathValue("key")
	if err := s.app.PutItem(r.Context(), it); err != nil {
		reply(w, r, nil, err)
		return
	}
	stored, err := s.app.GetItem(r.Context(), it.Kind, it.Key)
	reply(w, r, stored, err)
}

func (s *Server) deleteItem(w http.ResponseWriter, r *http.Request) {
	if err := s.app.DeleteItem(r.Context(), r.PathValue("kind"), r.PathValue("key")); err != nil {
		reply(w, r, nil, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

// sheetReply is the body of GET /api/matches/{id}/sheet. Cards maps the card
// ids of the match's lineups to their crops (paths under /media/).
type sheetReply struct {
	Saved bool             `json:"saved"`
	Sheet app.Sheet        `json:"sheet"`
	Cards map[int64]string `json:"cards"`
}

func (s *Server) getSheet(w http.ResponseWriter, r *http.Request) {
	ctx, id := r.Context(), r.PathValue("id")
	if !s.requireMatch(w, r, id) {
		return
	}
	out := sheetReply{Saved: true, Cards: map[int64]string{}}
	var err error
	out.Sheet, err = s.app.Sheet(ctx, id)
	if errors.Is(err, app.ErrNotFound) {
		out.Saved = false
		out.Sheet, err = s.suggest(ctx, id)
	}
	if err != nil {
		reply(w, r, nil, err)
		return
	}
	det, err := s.store.Lineups(ctx, id)
	for _, l := range det.Teams {
		for _, c := range l.Players {
			if c.Card != nil && c.Image != nil {
				out.Cards[*c.Card] = *c.Image
			}
		}
	}
	reply(w, r, out, err)
}

func (s *Server) putSheet(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if !s.requireMatch(w, r, id) {
		return
	}
	var sh app.Sheet
	if err := decode(w, r, &sh); err != nil {
		reply(w, r, nil, err)
		return
	}
	sh.MatchID = id
	if err := s.app.PutSheet(r.Context(), sh); err != nil {
		reply(w, r, nil, err)
		return
	}
	stored, err := s.app.Sheet(r.Context(), id)
	reply(w, r, stored, err)
}

// requireMatch answers 404 (and returns false) when the report database has no such match.
func (s *Server) requireMatch(w http.ResponseWriter, r *http.Request, id string) bool {
	ok, err := s.store.MatchExists(r.Context(), id)
	if err == nil && !ok {
		err = store.ErrNotFound
	}
	if err != nil {
		reply(w, r, nil, err)
		return false
	}
	return true
}

// suggest builds the sheet shown for a match that has none saved: what the
// game's lineup and instructions screens showed (read by OCR), mapped onto the
// catalogue by in-game name or abbreviation, and each own player's playing
// styles from the latest sheet with the same card.
func (s *Server) suggest(ctx context.Context, id string) (app.Sheet, error) {
	sh := app.Sheet{
		MatchID:      id,
		Own:          app.TeamSheet{Players: []app.Player{}},
		Opp:          app.TeamSheet{Players: []app.Player{}},
		Instructions: []app.Instruction{},
	}
	det, err := s.store.Lineups(ctx, id)
	if err != nil {
		return sh, err
	}
	items, err := s.app.Catalog(ctx)
	if err != nil {
		return sh, err
	}
	known, err := s.knownStyles(ctx)
	if err != nil {
		return sh, err
	}
	cat := newLookup(items)
	for _, l := range det.Teams {
		t := app.TeamSheet{Players: []app.Player{}}
		t.Style = cat.find("team_style", deref(l.Style))
		t.Coach = deref(l.Coach)
		t.Fluid = l.Fluid != nil && *l.Fluid
		if t.Fluid {
			t.Formation, t.DefFormation = firstOf(l.FormationAttack, l.Formation), deref(l.FormationDefence)
		} else {
			t.Formation = firstOf(l.FormationDefence, l.Formation, l.FormationAttack)
		}
		for _, c := range l.Players {
			p := app.Player{Name: c.Name, Number: c.Number, Position: cat.find("position", c.Position),
				Starter: true, Card: c.Card}
			if l.Team == "a" && c.Card != nil {
				p.Style, p.DefStyle = known[*c.Card].Style, known[*c.Card].DefStyle
			}
			t.Players = append(t.Players, p)
		}
		if l.Team == "a" {
			sh.Own = t
		} else {
			sh.Opp = t
		}
	}
	for _, d := range det.Instructions {
		key := cat.find("instruction", d.Instruction)
		if key == "" {
			continue // "Desligado" or a name the catalogue does not know
		}
		in := app.Instruction{Slot: d.Slot, Instruction: key}
		if cat.target[key] == "own" {
			in.OwnPlayer = deref(d.Player)
		} else {
			in.OppPlayer = deref(d.Player)
		}
		sh.Instructions = append(sh.Instructions, in)
	}
	return sh, nil
}

// knownStyles is app.KnownStyles after giving cards to the sheets saved
// before cards existed: a player takes the card of the own lineup card with
// the same name in that match, once the match has card ids (processed again).
func (s *Server) knownStyles(ctx context.Context) (map[int64]app.Styles, error) {
	refs, err := s.app.Uncarded(ctx)
	if err != nil {
		return nil, err
	}
	byName := map[string]map[string][]int64{} // match -> folded name -> cards
	for _, p := range refs {
		names, ok := byName[p.MatchID]
		if !ok {
			names = map[string][]int64{}
			det, err := s.store.Lineups(ctx, p.MatchID)
			if err != nil && !errors.Is(err, store.ErrNotFound) {
				return nil, err
			}
			for _, l := range det.Teams {
				for _, c := range l.Players {
					if l.Team == "a" && c.Card != nil {
						names[fold(c.Name)] = append(names[fold(c.Name)], *c.Card)
					}
				}
			}
			byName[p.MatchID] = names
		}
		if cards := names[fold(p.Name)]; len(cards) == 1 {
			if err := s.app.SetCard(ctx, p, cards[0]); err != nil {
				return nil, err
			}
		}
	}
	return s.app.KnownStyles(ctx)
}

// lookup finds catalogue keys by the text the game shows: a position's
// abbreviation, any other item's name (case and accents ignored).
type lookup struct {
	keys   map[string]string // kind + "\x00" + folded text -> key
	target map[string]string // instruction key -> target
}

func newLookup(items []app.Item) lookup {
	l := lookup{keys: map[string]string{}, target: map[string]string{}}
	for _, it := range items {
		text := it.Name
		if it.Kind == "position" {
			text = it.Abbr
		}
		l.keys[it.Kind+"\x00"+fold(text)] = it.Key
		if it.Kind == "instruction" {
			l.target[it.Key] = it.Target
		}
	}
	return l
}

func (l lookup) find(kind, text string) string {
	if text == "" {
		return ""
	}
	return l.keys[kind+"\x00"+fold(text)]
}

// fold lowercases and drops Portuguese accents, so OCR text matches catalogue names.
func fold(s string) string {
	return strings.Map(func(r rune) rune {
		if b, ok := accents[r]; ok {
			return b
		}
		return unicode.ToLower(r)
	}, strings.Join(strings.Fields(s), " "))
}

var accents = map[rune]rune{
	'á': 'a', 'à': 'a', 'â': 'a', 'ã': 'a', 'Á': 'a', 'À': 'a', 'Â': 'a', 'Ã': 'a',
	'é': 'e', 'ê': 'e', 'É': 'e', 'Ê': 'e', 'í': 'i', 'Í': 'i',
	'ó': 'o', 'ô': 'o', 'õ': 'o', 'Ó': 'o', 'Ô': 'o', 'Õ': 'o', 'ú': 'u', 'ü': 'u', 'Ú': 'u',
	'ç': 'c', 'Ç': 'c',
}

func deref(s *string) string {
	if s == nil {
		return ""
	}
	return *s
}

func firstOf(ss ...*string) string {
	for _, s := range ss {
		if s != nil && *s != "" {
			return *s
		}
	}
	return ""
}
