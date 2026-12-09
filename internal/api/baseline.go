package api

import "net/http"

// baseline serves GET /api/matches/{id}/baseline: the match's metrics against the other matches.
func (s *Server) baseline(w http.ResponseWriter, r *http.Request) {
	b, err := s.store.Baseline(r.Context(), r.PathValue("id"))
	reply(w, r, b, err)
}
