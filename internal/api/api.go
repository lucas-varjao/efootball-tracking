// Package api serves the match reports as JSON and the embedded dashboard.
package api

import (
	"encoding/json"
	"errors"
	"io/fs"
	"log/slog"
	"net/http"
	"strconv"
	"strings"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

type Server struct {
	store *store.Store
	app   *app.App
	web   fs.FS
	media fs.FS
	proc  Processor
}

// New serves the report store s, the app database a, the built Svelte app web
// and the card and coach images in media (paths as stored in the report). proc
// queues reprocessing; nil turns it off.
func New(s *store.Store, a *app.App, web, media fs.FS, proc Processor) *Server {
	return &Server{store: s, app: a, web: web, media: media, proc: proc}
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/matches", s.matches)
	mux.HandleFunc("GET /api/matches/{id}", s.report)
	mux.HandleFunc("GET /api/matches/{id}/heatmaps", s.heatmaps)
	mux.HandleFunc("GET /api/matches/{id}/frames", s.frames)
	mux.HandleFunc("GET /api/matches/{id}/sheet", s.getSheet)
	mux.HandleFunc("PUT /api/matches/{id}/sheet", s.putSheet)
	mux.HandleFunc("POST /api/matches/{id}/process", s.process)
	mux.HandleFunc("GET /api/matches/{id}/corrections", s.getCorrections)
	mux.HandleFunc("PUT /api/matches/{id}/corrections", s.putCorrections)
	mux.HandleFunc("GET /api/jobs", s.jobs)
	mux.HandleFunc("GET /api/catalog", s.catalog)
	mux.HandleFunc("PUT /api/catalog/{kind}/{key}", s.putItem)
	mux.HandleFunc("DELETE /api/catalog/{kind}/{key}", s.deleteItem)
	mux.Handle("GET /media/", http.StripPrefix("/media/", files(s.media)))
	mux.Handle("GET /", spa(s.web))
	return mux
}

// files serves regular files only (no directory listings).
func files(dir fs.FS) http.Handler {
	h := http.FileServerFS(dir)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		st, err := fs.Stat(dir, r.URL.Path)
		if err != nil || st.IsDir() {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Cache-Control", "no-cache") // a rebuild rewrites the crops in place
		h.ServeHTTP(w, r)
	})
}

// matchItem is one match of GET /api/matches: the report's summary and how far
// its match sheet is filled in.
type matchItem struct {
	store.MatchSummary
	Sheet *app.SheetStatus `json:"sheet"` // nil: no sheet saved
}

func (s *Server) matches(w http.ResponseWriter, r *http.Request) {
	ms, err := s.store.Matches(r.Context())
	if err != nil {
		reply(w, r, nil, err)
		return
	}
	sheets, err := s.app.SheetStatuses(r.Context())
	out := make([]matchItem, len(ms))
	for i, m := range ms {
		out[i].MatchSummary = m
		if st, ok := sheets[m.ID]; ok {
			out[i].Sheet = &st
		}
	}
	reply(w, r, out, err)
}

func (s *Server) report(w http.ResponseWriter, r *http.Request) {
	rep, err := s.store.Report(r.Context(), r.PathValue("id"))
	reply(w, r, rep, err)
}

func (s *Server) heatmaps(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	team, phase := q.Get("team"), q.Get("phase")
	half, err := strconv.Atoi(q.Get("half"))
	if (team != "a" && team != "b") || (phase != "all" && phase != "in" && phase != "out") ||
		err != nil || half < 0 || half > 2 {
		http.Error(w, "want team=a|b, half=0|1|2, phase=all|in|out", http.StatusBadRequest)
		return
	}
	h, err := s.store.Heatmaps(r.Context(), r.PathValue("id"), team, half, phase)
	reply(w, r, h, err)
}

func reply(w http.ResponseWriter, r *http.Request, v any, err error) {
	switch {
	case errors.Is(err, store.ErrNotFound), errors.Is(err, app.ErrNotFound):
		http.Error(w, err.Error(), http.StatusNotFound)
		return
	case errors.Is(err, app.ErrInvalid):
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	case err != nil:
		slog.ErrorContext(r.Context(), "request failed", "path", r.URL.Path, "err", err)
		http.Error(w, "internal error", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	if err := json.NewEncoder(w).Encode(v); err != nil {
		slog.WarnContext(r.Context(), "write response", "path", r.URL.Path, "err", err)
	}
}

// spa serves the built files and falls back to index.html for client routes.
// Vite names the assets by content hash, so they can be kept; index.html must
// be revalidated, or a browser keeps loading the assets of an older build.
func spa(web fs.FS) http.Handler {
	files := http.FileServerFS(web)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			if _, err := fs.Stat(web, r.URL.Path[1:]); err != nil {
				r = r.Clone(r.Context())
				r.URL.Path = "/"
			}
		}
		if strings.HasPrefix(r.URL.Path, "/assets/") {
			w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
		} else {
			w.Header().Set("Cache-Control", "no-cache")
		}
		files.ServeHTTP(w, r)
	})
}
