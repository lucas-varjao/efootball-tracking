// Package worker turns recordings into reports: it takes the recordings copied
// into the inbox, queues them, and runs the Python pipeline (efb-match process)
// on one queued recording at a time.
package worker

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
)

// noMatch is the exit status of efb-match process for a recording without a match.
const noMatch = 3

const logLines = 150 // lines of output kept with a job

type Config struct {
	Inbox   string   // folder watched for new recordings; "" disables it
	Raw     string   // recordings live here as <id>.mp4 (same filesystem as Inbox: they are moved)
	Command []string // the pipeline, e.g. {"uv", "run", "efb-match"}
	Args    []string // added to every run, e.g. {"--db", path, "--media", dir}
	Dir     string   // its working directory
	Poll    time.Duration
	Settle  time.Duration // a new file must keep its size this long (copies take minutes)
}

type Worker struct {
	cfg  Config
	app  *app.App
	wake chan struct{}
	seen map[string]sighting
}

type sighting struct {
	size int64
	mod  time.Time
}

func New(cfg Config, a *app.App) *Worker {
	if cfg.Poll == 0 {
		cfg.Poll = 10 * time.Second
	}
	if cfg.Settle == 0 {
		cfg.Settle = 30 * time.Second
	}
	return &Worker{cfg: cfg, app: a, wake: make(chan struct{}, 1), seen: map[string]sighting{}}
}

// Enqueue queues a recording already in Raw (a reprocess) and wakes the runner.
func (w *Worker) Enqueue(ctx context.Context, matchID string, refresh bool) error {
	if _, err := os.Stat(w.video(matchID)); err != nil {
		return fmt.Errorf("%w: gravação %s.mp4", app.ErrNotFound, matchID)
	}
	if err := w.app.Enqueue(ctx, matchID, "", refresh); err != nil {
		return err
	}
	w.poke()
	return nil
}

func (w *Worker) video(matchID string) string { return filepath.Join(w.cfg.Raw, matchID+".mp4") }

func (w *Worker) poke() {
	select {
	case w.wake <- struct{}{}:
	default:
	}
}

// Run scans the inbox and runs the queue until ctx ends. A job cut by the end
// of ctx stays running in the database and is queued again on the next start.
func (w *Worker) Run(ctx context.Context) error {
	if n, err := w.app.RequeueRunning(ctx); err != nil {
		return err
	} else if n > 0 {
		slog.Info("requeued interrupted jobs", "n", n)
	}
	if w.cfg.Inbox != "" {
		go w.watch(ctx)
	}
	tick := time.NewTicker(w.cfg.Poll)
	defer tick.Stop()
	for {
		for {
			j, ok, err := w.app.StartNext(ctx)
			if err != nil {
				slog.Error("next job", "err", err)
				break
			}
			if !ok {
				break
			}
			w.process(ctx, j)
			if ctx.Err() != nil {
				return nil
			}
		}
		select {
		case <-ctx.Done():
			return nil
		case <-w.wake:
		case <-tick.C:
		}
	}
}

func (w *Worker) watch(ctx context.Context) {
	tick := time.NewTicker(w.cfg.Poll)
	defer tick.Stop()
	for {
		if err := w.scan(ctx); err != nil {
			slog.Error("inbox", "dir", w.cfg.Inbox, "err", err)
		}
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
		}
	}
}

// scan moves every settled recording of the inbox to Raw and queues it. A file
// is settled when its size and time did not change since the previous scan and
// it was last written Settle ago: a copy over the network takes minutes.
func (w *Worker) scan(ctx context.Context) error {
	entries, err := os.ReadDir(w.cfg.Inbox)
	if err != nil {
		return err
	}
	present := map[string]bool{}
	for _, e := range entries {
		name := e.Name()
		if e.IsDir() || !isRecording(name) {
			continue
		}
		info, err := e.Info()
		if err != nil {
			continue
		}
		present[name] = true
		cur := sighting{info.Size(), info.ModTime()}
		before, ok := w.seen[name]
		w.seen[name] = cur
		if !ok || before != cur || time.Since(info.ModTime()) < w.cfg.Settle {
			continue
		}
		id := recordingID(name, info.ModTime())
		if err := os.Rename(filepath.Join(w.cfg.Inbox, name), w.video(id)); err != nil {
			slog.Error("move recording", "file", name, "err", err)
			continue
		}
		delete(w.seen, name)
		if err := w.app.Enqueue(ctx, id, name, true); err != nil {
			slog.Error("queue recording", "id", id, "err", err)
			continue
		}
		slog.Info("queued", "id", id, "from", name)
		w.poke()
	}
	for name := range w.seen {
		if !present[name] {
			delete(w.seen, name)
		}
	}
	return nil
}

func isRecording(name string) bool {
	ext := strings.ToLower(filepath.Ext(name))
	return !strings.HasPrefix(name, ".") && (ext == ".mp4" || ext == ".mkv")
}

// OBS names recordings "efootball 2026-12-05 15-50-45.mp4": the id is that
// date and time ("2026-12-05_15-50-45"); other names take the file's time.
var stamp = regexp.MustCompile(`(\d{4}-\d{2}-\d{2})[ _T](\d{2})[-:.](\d{2})[-:.](\d{2})`)

func recordingID(name string, mod time.Time) string {
	if m := stamp.FindStringSubmatch(name); m != nil {
		return fmt.Sprintf("%s_%s-%s-%s", m[1], m[2], m[3], m[4])
	}
	return mod.Format("2006-01-02_15-04-05")
}

// process runs the pipeline on one job and records how it ended.
func (w *Worker) process(ctx context.Context, j app.Job) {
	slog.Info("processing", "id", j.MatchID, "refresh", j.Refresh)
	args := append(append([]string{}, w.cfg.Command[1:]...), "process", j.MatchID)
	if j.Refresh {
		args = append(args, "--refresh")
	}
	fix, err := w.app.Corrections(ctx, j.MatchID)
	if err == nil && !fix.Empty() {
		var path string
		if path, err = writeMeta(fix); err == nil {
			defer os.Remove(path)
			args = append(args, "--meta", path)
		}
	}
	if err != nil {
		w.finish(j.MatchID, app.Failed, nil, "correções: "+err.Error())
		return
	}
	args = append(args, w.cfg.Args...)
	cmd := exec.CommandContext(ctx, w.cfg.Command[0], args...)
	cmd.Dir = w.cfg.Dir
	cmd.Env = append(os.Environ(), "EFB_RAW_DIR="+w.cfg.Raw, "PYTHONUNBUFFERED=1")
	out, in := io.Pipe()
	cmd.Stdout, cmd.Stderr = in, in
	if err := cmd.Start(); err != nil {
		w.finish(j.MatchID, app.Failed, nil, err.Error())
		return
	}
	done := make(chan struct{})
	var notes, tail []string
	go func() {
		defer close(done)
		sc := bufio.NewScanner(out)
		sc.Buffer(make([]byte, 64*1024), 1024*1024)
		for sc.Scan() {
			line := sc.Text()
			switch {
			case strings.HasPrefix(line, "@stage "):
				if err := w.app.SetStage(context.WithoutCancel(ctx), j.MatchID, strings.TrimPrefix(line, "@stage ")); err != nil {
					slog.Error("stage", "id", j.MatchID, "err", err)
				}
			case strings.HasPrefix(line, "@note "):
				notes = append(notes, strings.TrimPrefix(line, "@note "))
			}
			if tail = append(tail, line); len(tail) > logLines {
				tail = tail[len(tail)-logLines:]
			}
		}
		_, _ = io.Copy(io.Discard, out)
	}()
	err = cmd.Wait()
	in.Close()
	<-done
	if ctx.Err() != nil {
		return // stopping: left running, requeued on the next start
	}
	state := app.Done
	var exit *exec.ExitError
	switch {
	case errors.As(err, &exit) && exit.ExitCode() == noMatch:
		state = app.NoMatch
	case err != nil:
		state = app.Failed
		tail = append(tail, err.Error())
	}
	w.finish(j.MatchID, state, notes, strings.Join(tail, "\n"))
}

func (w *Worker) finish(id string, state app.JobState, notes []string, log string) {
	if err := w.app.Finish(context.Background(), id, state, notes, log); err != nil {
		slog.Error("finish job", "id", id, "err", err)
		return
	}
	slog.Info("processed", "id", id, "state", state)
}

// writeMeta writes the corrections in the JSON efb-match --meta reads (meta.apply).
func writeMeta(c app.Corrections) (string, error) {
	f, err := os.CreateTemp("", "efb-meta-*.json")
	if err != nil {
		return "", err
	}
	defer f.Close()
	if err := json.NewEncoder(f).Encode(c); err != nil {
		os.Remove(f.Name())
		return "", err
	}
	return f.Name(), nil
}
