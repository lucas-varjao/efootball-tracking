// Package api serves the match reports as JSON and the embedded dashboard.
package api

import (
	"encoding/json"
	"errors"
	"io/fs"
	"log/slog"
	"net/http"
	"strconv"

	"github.com/lucas-varjao/efootball-tracking/internal/store"
)

type Server struct {
	store *store.Store
	web   fs.FS
}

func New(s *store.Store, web fs.FS) *Server { return &Server{store: s, web: web} }

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/matches", s.matches)
	mux.HandleFunc("GET /api/matches/{id}", s.report)
	mux.HandleFunc("GET /api/matches/{id}/heatmaps", s.heatmaps)
	mux.Handle("GET /", spa(s.web))
	return mux
}

func (s *Server) matches(w http.ResponseWriter, r *http.Request) {
	m, err := s.store.Matches(r.Context())
	reply(w, r, m, err)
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
	case errors.Is(err, store.ErrNotFound):
		http.Error(w, err.Error(), http.StatusNotFound)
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
func spa(web fs.FS) http.Handler {
	files := http.FileServerFS(web)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			if _, err := fs.Stat(web, r.URL.Path[1:]); err != nil {
				r = r.Clone(r.Context())
				r.URL.Path = "/"
			}
		}
		files.ServeHTTP(w, r)
	})
}
