// Package app owns data/efb-app.sqlite, the read-write database of the
// dashboard: an editable catalogue of eFootball terms and the per-match sheet
// the user fills in. It is separate from the report database because the
// Python pipeline deletes and recreates match rows there.
package app

import (
	"context"
	"database/sql"
	"embed"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"time"

	_ "modernc.org/sqlite"
)

var (
	// ErrNotFound is returned for a catalogue item or a sheet that does not exist.
	ErrNotFound = errors.New("não encontrado")
	// ErrInvalid is returned for input that fails validation.
	ErrInvalid = errors.New("dados inválidos")
)

//go:embed migrations/*.sql
var migrationFS embed.FS

//go:embed catalog_seed.json
var catalogSeed []byte

const timeLayout = "2006-01-02T15:04:05.000Z"

func formatTime(t time.Time) string { return t.UTC().Format(timeLayout) }

// App is the read-write application database.
type App struct{ db *sql.DB }

// Open opens (creating it when missing) the database at path, applies the
// pending migrations and seeds the catalogue when it is empty.
func Open(ctx context.Context, path string) (*App, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, fmt.Errorf("create directory of %s: %w", path, err)
	}
	q := url.Values{}
	q.Add("_pragma", "journal_mode(WAL)")
	q.Add("_pragma", "busy_timeout(5000)")
	q.Add("_pragma", "foreign_keys(1)")
	q.Add("_pragma", "synchronous(NORMAL)")
	q.Set("_txlock", "immediate")
	q.Set("_dqs", "0")
	db, err := sql.Open("sqlite", "file:"+(&url.URL{Path: path}).EscapedPath()+"?"+q.Encode())
	if err != nil {
		return nil, fmt.Errorf("open %s: %w", path, err)
	}
	a := &App{db: db}
	if err := a.migrate(ctx); err != nil {
		db.Close()
		return nil, fmt.Errorf("migrate %s: %w", path, err)
	}
	if err := a.seed(ctx); err != nil {
		db.Close()
		return nil, fmt.Errorf("seed %s: %w", path, err)
	}
	return a, nil
}

func (a *App) Close() error { return a.db.Close() }

// migrations returns the embedded migration scripts in order (file names sort).
func migrations() ([]string, error) {
	entries, err := migrationFS.ReadDir("migrations")
	if err != nil {
		return nil, err
	}
	out := make([]string, 0, len(entries))
	for _, e := range entries {
		b, err := migrationFS.ReadFile("migrations/" + e.Name())
		if err != nil {
			return nil, err
		}
		out = append(out, string(b))
	}
	return out, nil
}

// migrate runs each pending migration in its own transaction and records it in
// PRAGMA user_version. The version is read inside the transaction (which takes
// the write lock), so two processes opening a new file do not both migrate it.
func (a *App) migrate(ctx context.Context) error {
	migs, err := migrations()
	if err != nil {
		return err
	}
	for i, script := range migs {
		if err := a.applyMigration(ctx, i+1, len(migs), script); err != nil {
			return fmt.Errorf("migration %d: %w", i+1, err)
		}
	}
	var v int
	if err := a.db.QueryRowContext(ctx, "PRAGMA user_version").Scan(&v); err != nil {
		return err
	}
	if v > len(migs) {
		return fmt.Errorf("database has schema version %d, this code knows up to %d", v, len(migs))
	}
	return nil
}

func (a *App) applyMigration(ctx context.Context, n, known int, script string) error {
	tx, err := a.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var v int
	if err := tx.QueryRowContext(ctx, "PRAGMA user_version").Scan(&v); err != nil {
		return err
	}
	if v > known {
		return fmt.Errorf("database has schema version %d, this code knows up to %d", v, known)
	}
	if v >= n {
		return nil
	}
	if _, err := tx.ExecContext(ctx, script); err != nil {
		return err
	}
	if _, err := tx.ExecContext(ctx, fmt.Sprintf("PRAGMA user_version = %d", n)); err != nil {
		return err
	}
	return tx.Commit()
}

// seed loads catalog_seed.json when the catalogue table is empty.
func (a *App) seed(ctx context.Context) error {
	var seed struct {
		Items []Item `json:"items"`
	}
	if err := json.Unmarshal(catalogSeed, &seed); err != nil {
		return fmt.Errorf("parse catalog_seed.json: %w", err)
	}
	tx, err := a.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var n int
	if err := tx.QueryRowContext(ctx, "SELECT count(*) FROM catalog").Scan(&n); err != nil {
		return err
	}
	if n > 0 {
		return nil
	}
	for _, it := range seed.Items {
		if err := upsertItem(ctx, tx, it); err != nil {
			return fmt.Errorf("%s/%s: %w", it.Kind, it.Key, err)
		}
	}
	return tx.Commit()
}
