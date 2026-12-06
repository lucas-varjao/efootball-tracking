package api

import (
	"context"
	"net/http"

	"github.com/lucas-varjao/efootball-tracking/internal/app"
)

// Processor queues a recording already stored for processing (the worker).
type Processor interface {
	Enqueue(ctx context.Context, matchID string, refresh bool) error
}

func (s *Server) jobs(w http.ResponseWriter, r *http.Request) {
	j, err := s.app.Jobs(r.Context())
	reply(w, r, j, err)
}

// process queues a recording again: refresh extracts and reads it all again,
// otherwise the radar positions already extracted are reused.
func (s *Server) process(w http.ResponseWriter, r *http.Request) {
	if s.proc == nil {
		http.Error(w, "processamento desligado neste servidor", http.StatusServiceUnavailable)
		return
	}
	var body struct {
		Refresh bool `json:"refresh"`
	}
	if err := decode(w, r, &body); err != nil {
		reply(w, r, nil, err)
		return
	}
	id := r.PathValue("id")
	if err := s.proc.Enqueue(r.Context(), id, body.Refresh); err != nil {
		reply(w, r, nil, err)
		return
	}
	j, err := s.app.Job(r.Context(), id)
	reply(w, r, j, err)
}

func (s *Server) getCorrections(w http.ResponseWriter, r *http.Request) {
	c, err := s.app.Corrections(r.Context(), r.PathValue("id"))
	reply(w, r, c, err)
}

// putCorrections stores them; they apply on the next processing of the match.
func (s *Server) putCorrections(w http.ResponseWriter, r *http.Request) {
	var c app.Corrections
	if err := decode(w, r, &c); err != nil {
		reply(w, r, nil, err)
		return
	}
	id := r.PathValue("id")
	if err := s.app.PutCorrections(r.Context(), id, c); err != nil {
		reply(w, r, nil, err)
		return
	}
	stored, err := s.app.Corrections(r.Context(), id)
	reply(w, r, stored, err)
}
