package api_test

import (
	"context"
	"fmt"
	"testing"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
)

// recordings stands in for the worker: m1 and "menus" have a recording stored.
type recordings struct{ app *app.App }

func (p recordings) Enqueue(ctx context.Context, id string, refresh bool) error {
	if id != "m1" && id != "menus" {
		return fmt.Errorf("%w: gravação %s.mp4", app.ErrNotFound, id)
	}
	return p.app.Enqueue(ctx, id, "", refresh)
}

func TestJobEndpoints(t *testing.T) {
	srv := server(t)
	var jobs []app.Job
	get(t, srv.URL+"/api/jobs", 200, &jobs)
	if len(jobs) != 0 {
		t.Fatalf("jobs = %+v, want none", jobs)
	}

	var j app.Job
	send(t, "POST", srv.URL+"/api/matches/m1/process", `{"refresh":true}`, 200, &j)
	if j.MatchID != "m1" || j.State != app.Queued || !j.Refresh || j.Notes == nil {
		t.Fatalf("queued job = %+v", j)
	}
	// A recording that has no report yet (it failed, or had no match) can be queued too.
	send(t, "POST", srv.URL+"/api/matches/menus/process", `{}`, 200, &j)
	send(t, "POST", srv.URL+"/api/matches/nada/process", `{}`, 404, nil)
	send(t, "POST", srv.URL+"/api/matches/m1/process", `{"refrsh":true}`, 400, nil)

	get(t, srv.URL+"/api/jobs", 200, &jobs)
	if len(jobs) != 2 {
		t.Fatalf("jobs = %+v, want 2", jobs)
	}
}

func TestCorrectionEndpoints(t *testing.T) {
	srv := server(t)
	url := srv.URL + "/api/matches/m1/corrections"
	var c app.Corrections
	get(t, url, 200, &c)
	if !c.Empty() {
		t.Fatalf("corrections before any = %+v", c)
	}
	send(t, "PUT", url, `{"own_side":"away","home":{"code":"AVI","name":"Avispa"},"away":{"code":"","name":""},"opponent":"CPU"}`, 200, &c)
	want := app.Corrections{OwnSide: "away", Home: app.TeamFix{Code: "AVI", Name: "Avispa"}, Opponent: "CPU"}
	if c != want {
		t.Fatalf("stored = %+v, want %+v", c, want)
	}
	get(t, url, 200, &c)
	if c != want {
		t.Fatalf("read back = %+v, want %+v", c, want)
	}
	send(t, "PUT", url, `{"own_side":"meio"}`, 400, nil)
}
