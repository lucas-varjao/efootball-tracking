// Command efb-dash serves the match dashboard: the reports in data/efb.sqlite
// (written by efb-match) and the Svelte app embedded from web/dist. It also
// runs the processing queue: recordings copied into -inbox are processed one at
// a time by -pipeline, and reprocessing is asked from the dashboard.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io/fs"
	"log/slog"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/lucas-varjao/efootball-tracking/internal/api"
	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
	"github.com/lucas-varjao/efootball-tracking/internal/worker"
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
	appPath := flag.String("app", "data/efb-app.sqlite", "read-write SQLite file with the catalogue, match sheets and queue")
	media := flag.String("media", "data/media", "card and coach images written by efb-match")
	pipeline := flag.String("pipeline", "uv run efb-match", `the efb-match command ("" turns processing off)`)
	workdir := flag.String("workdir", ".", "working directory of the pipeline (the project, for its data/ caches)")
	raw := flag.String("raw", "data/raw", "recordings, stored as <id>.mp4")
	inbox := flag.String("inbox", "", `folder watched for new recordings, on the filesystem of -raw ("" = none)`)
	flag.Parse()

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	// The pipeline runs in -workdir: give it absolute paths.
	for _, p := range []*string{dbPath, media, raw, inbox} {
		if *p == "" {
			continue
		}
		abs, err := filepath.Abs(*p)
		if err != nil {
			return err
		}
		*p = abs
	}
	command := strings.Fields(*pipeline)
	// init also brings an existing database up to the pipeline's schema (new
	// tables are additive), which a new image needs before store.Open checks the version.
	if len(command) > 0 {
		if err := initReports(ctx, command, *workdir, *dbPath); err != nil {
			return err
		}
	}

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

	var proc api.Processor
	werr := make(chan error, 1)
	if len(command) > 0 {
		w := worker.New(worker.Config{
			Inbox: *inbox, Raw: *raw, Command: command, Dir: *workdir,
			Args: []string{"--db", *dbPath, "--media", *media},
		}, ap)
		proc = w
		go func() { werr <- w.Run(ctx) }()
	}

	srv := &http.Server{Addr: *addr, Handler: api.New(st, ap, dist, os.DirFS(*media), proc).Handler(), ReadHeaderTimeout: 5 * time.Second}
	errc := make(chan error, 1)
	go func() { errc <- srv.ListenAndServe() }()
	slog.Info("listening", "url", "http://"+*addr, "db", *dbPath, "app", *appPath, "inbox", *inbox, "pipeline", *pipeline)
	select {
	case err := <-errc:
		return err
	case err := <-werr:
		if err != nil {
			return fmt.Errorf("queue: %w", err)
		}
	case <-ctx.Done():
	}
	shut, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := srv.Shutdown(shut); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}

// initReports creates the report database, or upgrades it, whose schema the pipeline owns.
func initReports(ctx context.Context, command []string, dir, db string) error {
	args := append(append([]string{}, command[1:]...), "init", "--db", db)
	cmd := exec.CommandContext(ctx, command[0], args...)
	cmd.Dir = dir
	if out, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("create %s: %w: %s", db, err, out)
	}
	slog.Info("report database ready", "db", db)
	return nil
}
