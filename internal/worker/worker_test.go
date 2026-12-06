package worker

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
)

// A stand-in for efb-match: "process <id> [--refresh] [--meta f]" prints what
// the real one prints; ids starting with "nomatch" or "bad" end as those do.
const fakePipeline = `#!/bin/sh
echo "args: $*"
echo "@stage radar"
case "$2" in nomatch*) echo "no match"; exit 3;; bad*) echo boom >&2; exit 1;; esac
prev=""
for a in "$@"; do [ "$prev" = "--meta" ] && cat "$a"; prev=$a; done
echo "@stage gravando"
echo "@note Placar do HUD não lido"
echo "raw=$EFB_RAW_DIR"
`

func setup(t *testing.T) (*Worker, *app.App, string, string) {
	t.Helper()
	dir := t.TempDir()
	a, err := app.Open(t.Context(), filepath.Join(dir, "app.sqlite"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { a.Close() })
	inbox, raw := filepath.Join(dir, "entrada"), filepath.Join(dir, "raw")
	for _, d := range []string{inbox, raw} {
		if err := os.Mkdir(d, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	script := filepath.Join(dir, "efb-match")
	if err := os.WriteFile(script, []byte(fakePipeline), 0o755); err != nil {
		t.Fatal(err)
	}
	w := New(Config{Inbox: inbox, Raw: raw, Command: []string{script}, Args: []string{"--db", "x.sqlite"}, Dir: dir, Settle: time.Second}, a)
	return w, a, inbox, raw
}

func drop(t *testing.T, dir, name string, age time.Duration) {
	t.Helper()
	p := filepath.Join(dir, name)
	if err := os.WriteFile(p, []byte("video"), 0o644); err != nil {
		t.Fatal(err)
	}
	old := time.Now().Add(-age)
	if err := os.Chtimes(p, old, old); err != nil {
		t.Fatal(err)
	}
}

func TestInboxQueuesSettledRecordings(t *testing.T) {
	w, a, inbox, raw := setup(t)
	ctx := t.Context()
	drop(t, inbox, "efootball 2026-12-06 20-15-00.mp4", time.Minute)
	drop(t, inbox, "copiando.mp4", 0) // still being written
	drop(t, inbox, ".oculto.mp4", time.Minute)
	drop(t, inbox, "notas.txt", time.Minute)

	// The first sighting only records the size: a copy may still be growing.
	if err := w.scan(ctx); err != nil {
		t.Fatal(err)
	}
	if jobs, _ := a.Jobs(ctx); len(jobs) != 0 {
		t.Fatalf("queued on the first sighting: %+v", jobs)
	}
	if err := w.scan(ctx); err != nil {
		t.Fatal(err)
	}
	jobs, err := a.Jobs(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if len(jobs) != 1 || jobs[0].MatchID != "2026-12-06_20-15-00" || jobs[0].State != app.Queued ||
		jobs[0].Source != "efootball 2026-12-06 20-15-00.mp4" || !jobs[0].Refresh {
		t.Fatalf("jobs = %+v", jobs)
	}
	if _, err := os.Stat(filepath.Join(raw, "2026-12-06_20-15-00.mp4")); err != nil {
		t.Fatalf("not moved to raw: %v", err)
	}
	left, _ := os.ReadDir(inbox)
	if len(left) != 3 {
		t.Fatalf("inbox left %d files, want the 3 not taken", len(left))
	}
}

func TestRecordingID(t *testing.T) {
	mod := time.Date(2026, 12, 7, 9, 30, 0, 0, time.Local)
	for name, want := range map[string]string{
		"efootball 2026-12-05 15-50-45.mp4": "2026-12-05_15-50-45",
		"2026-12-05_22-40-50.mp4":           "2026-12-05_22-40-50",
		"partida.mp4":                       "2026-12-07_09-30-00",
	} {
		if got := recordingID(name, mod); got != want {
			t.Errorf("recordingID(%q) = %q, want %q", name, got, want)
		}
	}
}

func run(t *testing.T, w *Worker, a *app.App, id string) app.Job {
	t.Helper()
	ctx := t.Context()
	j, ok, err := a.StartNext(ctx)
	if err != nil || !ok || j.MatchID != id {
		t.Fatalf("StartNext = %+v, %v, %v", j, ok, err)
	}
	w.process(ctx, j)
	got, err := a.Job(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	return got
}

func TestProcessOutcomes(t *testing.T) {
	w, a, _, raw := setup(t)
	ctx := t.Context()
	for _, id := range []string{"ok", "nomatch", "bad"} {
		drop(t, raw, id+".mp4", 0)
	}
	if err := a.PutCorrections(ctx, "ok", app.Corrections{OwnSide: "away", Opponent: "CPU"}); err != nil {
		t.Fatal(err)
	}

	if err := w.Enqueue(ctx, "ok", false); err != nil {
		t.Fatal(err)
	}
	j := run(t, w, a, "ok")
	if j.State != app.Done || j.Stage != "gravando" || len(j.Notes) != 1 || j.Notes[0] != "Placar do HUD não lido" {
		t.Fatalf("done job = %+v", j)
	}
	for _, want := range []string{"args: process ok --meta ", `"own_side":"away"`, `"opponent":"CPU"`, "raw=" + raw} {
		if !strings.Contains(j.Log, want) {
			t.Fatalf("log lacks %q:\n%s", want, j.Log)
		}
	}

	if err := w.Enqueue(ctx, "nomatch", true); err != nil {
		t.Fatal(err)
	}
	if j := run(t, w, a, "nomatch"); j.State != app.NoMatch || !strings.Contains(j.Log, "args: process nomatch --refresh --db x.sqlite") {
		t.Fatalf("no-match job = %+v", j)
	}

	if err := w.Enqueue(ctx, "bad", false); err != nil {
		t.Fatal(err)
	}
	if j := run(t, w, a, "bad"); j.State != app.Failed || !strings.Contains(j.Log, "boom") || !strings.Contains(j.Log, "exit status 1") {
		t.Fatalf("failed job = %+v", j)
	}

	if err := w.Enqueue(ctx, "missing", false); err == nil {
		t.Fatal("queued a recording that is not in raw")
	}
}

func TestQueueRules(t *testing.T) {
	_, a, _, _ := setup(t)
	ctx := t.Context()
	for _, id := range []string{"b", "a"} {
		if err := a.Enqueue(ctx, id, "", false); err != nil {
			t.Fatal(err)
		}
		time.Sleep(3 * time.Millisecond) // queued_at has millisecond resolution
	}
	j, _, _ := a.StartNext(ctx)
	if j.MatchID != "b" {
		t.Fatalf("started %q, want the oldest (b)", j.MatchID)
	}
	if err := a.Enqueue(ctx, "b", "", true); err == nil {
		t.Fatal("re-queued a running job")
	}
	// A dashboard stopped mid-run leaves the job running; the next start queues it again.
	if n, err := a.RequeueRunning(ctx); err != nil || n != 1 {
		t.Fatalf("RequeueRunning = %d, %v", n, err)
	}
	if j, _ := a.Job(ctx, "b"); j.State != app.Queued {
		t.Fatalf("after requeue: %+v", j)
	}
	ctxDone, cancel := context.WithCancel(ctx)
	cancel()
	if _, _, err := a.StartNext(ctxDone); err == nil {
		t.Fatal("StartNext ignored a cancelled context")
	}
}
