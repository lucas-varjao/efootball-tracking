// Command efb-dash serves the match dashboard: the reports in data/efb.sqlite
// (written by `uv run efb-match build`) and the Svelte app embedded from web/dist.
package main

import (
	"context"
	"errors"
	"flag"
	"io/fs"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/lucas-varjao/efootball-tracking/internal/api"
	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
	"github.com/lucas-varjao/efootball-tracking/web"
)

func main() {
	if err := run(); err != nil {
		slog.Error("efb-dash", "err", err)
		os.Exit(1)
	}
}

func run() error {
	addr := flag.String("addr", "127.0.0.1:8765", "listen address")
	dbPath := flag.String("db", "data/efb.sqlite", "SQLite file written by efb-match")
	appPath := flag.String("app", "data/efb-app.sqlite", "read-write SQLite file with the catalogue and match sheets")
	media := flag.String("media", "data/media", "card and coach images written by efb-match")
	flag.Parse()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	st, err := store.Open(ctx, *dbPath)
	if err != nil {
		return err
	}
	defer st.Close()
	ap, err := app.Open(ctx, *appPath)
	if err != nil {
		return err
	}
	defer ap.Close()
	dist, err := fs.Sub(web.Dist, "dist")
	if err != nil {
		return err
	}
	srv := &http.Server{Addr: *addr, Handler: api.New(st, ap, dist, os.DirFS(*media)).Handler(), ReadHeaderTimeout: 5 * time.Second}
	errc := make(chan error, 1)
	go func() { errc <- srv.ListenAndServe() }()
	slog.Info("listening", "url", "http://"+*addr, "db", *dbPath, "app", *appPath)
	select {
	case err := <-errc:
		return err
	case <-ctx.Done():
	}
	shut, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := srv.Shutdown(shut); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}
