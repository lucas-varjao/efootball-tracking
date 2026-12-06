package api

import (
	"math"
	"net/http"
	"strconv"
)

// maxFramesSpanS bounds one frames request (MAX_FRAMES_SPAN_S in web/src/lib/api.ts).
const maxFramesSpanS = 120

func (s *Server) frames(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	from, errFrom := strconv.ParseFloat(q.Get("from"), 64)
	to, errTo := strconv.ParseFloat(q.Get("to"), 64)
	// ParseFloat accepts "NaN" and "Inf"; neither is a time.
	if errFrom != nil || errTo != nil || math.IsNaN(from) || math.IsNaN(to) ||
		math.IsInf(from, 0) || math.IsInf(to, 0) || to < from || to-from > maxFramesSpanS {
		http.Error(w, "want from=<s>&to=<s>, from <= to, at most 120 s apart", http.StatusBadRequest)
		return
	}
	f, err := s.store.Frames(r.Context(), r.PathValue("id"), from, to)
	reply(w, r, f, err)
}
