package store

import (
	"context"
	"database/sql"
	"errors"
)

// MatchExists reports whether the report database has a match with this id.
func (s *Store) MatchExists(ctx context.Context, id string) (bool, error) {
	var one int
	err := s.db.QueryRowContext(ctx, "SELECT 1 FROM matches WHERE id = ?", id).Scan(&one)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	return err == nil, err
}
