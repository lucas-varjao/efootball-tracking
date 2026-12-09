package store

import (
	"context"
	"database/sql"
)

// Opponent says who the opponent of a match was, across matches: matches whose
// opponent fielded mostly the same cards share a Key.
type Opponent struct {
	Key   string `json:"key"`   // stable within one database; "" when the lineup was not read
	Nth   int    `json:"nth"`   // 1 for the first match against this opponent, in recording order
	Total int    `json:"total"` // matches against this opponent in the database
}

// opponents returns the opponent of each match by match id; a match missing
// from the map has no identified opponent.
func opponents(ctx context.Context, tx *sql.Tx) (map[string]Opponent, error) {
	return map[string]Opponent{}, nil
}

// Opponents is opponents in its own read transaction (for other packages, as the baseline).
func (s *Store) Opponents(ctx context.Context) (map[string]Opponent, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	return opponents(ctx, tx)
}
