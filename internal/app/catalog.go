package app

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"regexp"
)

// Item is one entry of the catalogue of eFootball terms.
type Item struct {
	Kind        string   `json:"kind"` // team_style | player_style | position | instruction
	Key         string   `json:"key"`  // ^[a-z0-9_]+$
	Name        string   `json:"name"` // pt-BR name as the game shows it
	Abbr        string   `json:"abbr"` // positions: in-game pt-BR abbreviation
	Description string   `json:"description"`
	Group       string   `json:"group"`     // player_style: attack|midfield|defence|goalkeeper; position: line; instruction: attack|defence
	Positions   []string `json:"positions"` // player_style: position keys it applies to ([] when empty)
	Target      string   `json:"target"`    // instruction: own | opponent | both
	Active      bool     `json:"active"`
	Sort        int      `json:"sort"`
}

var (
	keyRe = regexp.MustCompile(`^[a-z0-9_]+$`)

	kinds   = map[string]bool{"team_style": true, "player_style": true, "position": true, "instruction": true}
	targets = map[string]bool{"": true, "own": true, "opponent": true, "both": true}
)

func invalid(format string, args ...any) error {
	return fmt.Errorf("%w: %s", ErrInvalid, fmt.Sprintf(format, args...))
}

func validateItem(it Item) error {
	switch {
	case !kinds[it.Kind]:
		return invalid("tipo %q desconhecido", it.Kind)
	case !keyRe.MatchString(it.Key):
		return invalid("chave %q inválida (use a-z, 0-9 e _)", it.Key)
	case it.Name == "":
		return invalid("o nome não pode ser vazio")
	case !targets[it.Target]:
		return invalid("alvo %q desconhecido (own, opponent ou both)", it.Target)
	}
	for _, p := range it.Positions {
		if !keyRe.MatchString(p) {
			return invalid("posição %q inválida", p)
		}
	}
	return nil
}

// execer is the part of *sql.DB and *sql.Tx that the write helpers need.
type execer interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
}

func upsertItem(ctx context.Context, db execer, it Item) error {
	if err := validateItem(it); err != nil {
		return err
	}
	if it.Positions == nil {
		it.Positions = []string{}
	}
	pos, err := json.Marshal(it.Positions)
	if err != nil {
		return err
	}
	_, err = db.ExecContext(ctx, `
INSERT INTO catalog (kind, key, name, abbr, description, grp, positions, target, active, sort)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (kind, key) DO UPDATE SET
    name = excluded.name, abbr = excluded.abbr, description = excluded.description,
    grp = excluded.grp, positions = excluded.positions, target = excluded.target,
    active = excluded.active, sort = excluded.sort`,
		it.Kind, it.Key, it.Name, it.Abbr, it.Description, it.Group, string(pos), it.Target, boolInt(it.Active), it.Sort)
	return err
}

func boolInt(b bool) int {
	if b {
		return 1
	}
	return 0
}

const itemColumns = `kind, key, name, abbr, description, grp, positions, target, active, sort`

type scanner interface{ Scan(dest ...any) error }

func scanItem(r scanner) (Item, error) {
	var it Item
	var pos string
	var active int
	if err := r.Scan(&it.Kind, &it.Key, &it.Name, &it.Abbr, &it.Description, &it.Group, &pos, &it.Target, &active, &it.Sort); err != nil {
		return Item{}, err
	}
	it.Active = active == 1
	it.Positions = []string{}
	if err := json.Unmarshal([]byte(pos), &it.Positions); err != nil {
		return Item{}, fmt.Errorf("catalog %s/%s: positions: %w", it.Kind, it.Key, err)
	}
	if it.Positions == nil {
		it.Positions = []string{}
	}
	return it, nil
}

// Catalog returns every item ordered by kind, sort and name.
func (a *App) Catalog(ctx context.Context) ([]Item, error) {
	rows, err := a.db.QueryContext(ctx, "SELECT "+itemColumns+" FROM catalog ORDER BY kind, sort, name, key")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Item{}
	for rows.Next() {
		it, err := scanItem(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, it)
	}
	return items, rows.Err()
}

// GetItem returns one item, or ErrNotFound.
func (a *App) GetItem(ctx context.Context, kind, key string) (Item, error) {
	it, err := scanItem(a.db.QueryRowContext(ctx, "SELECT "+itemColumns+" FROM catalog WHERE kind = ? AND key = ?", kind, key))
	if err == sql.ErrNoRows {
		return Item{}, fmt.Errorf("%w: item %s/%s", ErrNotFound, kind, key)
	}
	return it, err
}

// PutItem inserts the item or updates the one with the same kind and key.
func (a *App) PutItem(ctx context.Context, it Item) error {
	return upsertItem(ctx, a.db, it)
}

// DeleteItem removes an item; sheets that use its key keep the raw key.
func (a *App) DeleteItem(ctx context.Context, kind, key string) error {
	res, err := a.db.ExecContext(ctx, "DELETE FROM catalog WHERE kind = ? AND key = ?", kind, key)
	if err != nil {
		return err
	}
	if n, err := res.RowsAffected(); err != nil {
		return err
	} else if n == 0 {
		return fmt.Errorf("%w: item %s/%s", ErrNotFound, kind, key)
	}
	return nil
}
