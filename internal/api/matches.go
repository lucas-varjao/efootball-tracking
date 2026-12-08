package api

import (
	"net/http"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

// matchItem is one match of GET /api/matches: the report's summary and how far
// its match sheet is filled in.
type matchItem struct {
	store.MatchSummary
	Sheet *app.SheetStatus `json:"sheet"` // nil: no sheet saved
}

// matches lists the matches. A team's formation and style typed in the saved
// sheet win over the ones read from the lineup screens.
func (s *Server) matches(w http.ResponseWriter, r *http.Request) {
	ctx := r.Context()
	ms, err := s.store.Matches(ctx)
	if err != nil {
		reply(w, r, nil, err)
		return
	}
	sheets, err := s.app.SheetSummaries(ctx)
	if err != nil {
		reply(w, r, nil, err)
		return
	}
	items, err := s.app.Catalog(ctx)
	if err != nil {
		reply(w, r, nil, err)
		return
	}
	styleName := map[string]string{}
	for _, it := range items {
		if it.Kind == "team_style" {
			styleName[it.Key] = it.Name
		}
	}
	// A saved sheet's typed formation replaces the read ones, fluid or not.
	typed := func(setup store.TeamSetup, t app.SetupTyped) store.TeamSetup {
		if t.Style != "" {
			setup.Style = styleName[t.Style]
			if setup.Style == "" {
				setup.Style = t.Style // no longer in the catalogue
			}
		}
		if t.Formation != "" {
			setup.Formation, setup.DefFormation = t.Formation, t.DefFormation
		}
		return setup
	}
	out := make([]matchItem, len(ms))
	for i, m := range ms {
		out[i].MatchSummary = m
		sum, ok := sheets[m.ID]
		if !ok {
			continue
		}
		out[i].Sheet = &sum.Status
		setup := out[i].Setup
		setup["a"] = typed(setup["a"], sum.Own)
		setup["b"] = typed(setup["b"], sum.Opp)
	}
	reply(w, r, out, nil)
}
