package store

import (
	"context"
	"database/sql"
)

// Substitution is one change read on the in-play banner (banners.py); from T S on,
// PlayerIn plays the report role Role of PlayerOut.
type Substitution struct {
	Idx       int      `json:"idx"`
	TS        float64  `json:"t_s"`
	GameS     *float64 `json:"game_s"`
	Team      *string  `json:"team"` // nil when it could not be told
	PlayerOut string   `json:"player_out"`
	PlayerIn  string   `json:"player_in"`
	Role      *int     `json:"role"` // nil when unknown
}

// Incident is a card or a treatment read on the in-play banner.
type Incident struct {
	Idx    int      `json:"idx"`
	TS     float64  `json:"t_s"`
	GameS  *float64 `json:"game_s"`
	Kind   string   `json:"kind"` // "yellow", "red", "injury", "injury_back"
	Team   *string  `json:"team"`
	Player string   `json:"player"`
}

// PlayerRating is one row of the post-match ratings screen (postmatch.py).
type PlayerRating struct {
	Team   string  `json:"team"`
	Idx    int     `json:"idx"`
	Number *int    `json:"number"`
	Name   string  `json:"name"`
	Rating float64 `json:"rating"`
	MOTM   bool    `json:"motm"` // player of the match
}

// GoalScorer is who scored a goal and when, as the game shows it after the goal.
type GoalScorer struct {
	Idx    int      `json:"idx"`
	Team   string   `json:"team"`
	TS     *float64 `json:"t_s"` // the goal event's time; nil when unknown
	Minute string   `json:"minute"`
	Scorer string   `json:"scorer"`
}

// readScreens fills the report's in-play banner and post-match screen tables ("[]" when none).
func readScreens(ctx context.Context, tx *sql.Tx, id string, r *Report) error {
	r.Substitutions, r.Incidents, r.Ratings, r.Scorers = []Substitution{}, []Incident{}, []PlayerRating{}, []GoalScorer{}
	err := each(ctx, tx, `SELECT idx, t_s, game_s, team, player_out, player_in, role FROM substitutions
		WHERE match_id = ? ORDER BY idx`, id, func(rows *sql.Rows) error {
		var s Substitution
		err := rows.Scan(&s.Idx, &s.TS, &s.GameS, &s.Team, &s.PlayerOut, &s.PlayerIn, &s.Role)
		r.Substitutions = append(r.Substitutions, s)
		return err
	})
	if err != nil {
		return err
	}
	err = each(ctx, tx, `SELECT idx, t_s, game_s, kind, team, player FROM incidents
		WHERE match_id = ? ORDER BY idx`, id, func(rows *sql.Rows) error {
		var n Incident
		err := rows.Scan(&n.Idx, &n.TS, &n.GameS, &n.Kind, &n.Team, &n.Player)
		r.Incidents = append(r.Incidents, n)
		return err
	})
	if err != nil {
		return err
	}
	err = each(ctx, tx, `SELECT team, idx, number, name, rating, motm FROM player_ratings
		WHERE match_id = ? ORDER BY team, idx`, id, func(rows *sql.Rows) error {
		var p PlayerRating
		err := rows.Scan(&p.Team, &p.Idx, &p.Number, &p.Name, &p.Rating, &p.MOTM)
		r.Ratings = append(r.Ratings, p)
		return err
	})
	if err != nil {
		return err
	}
	return each(ctx, tx, `SELECT idx, team, t_s, minute, scorer FROM goal_scorers
		WHERE match_id = ? ORDER BY idx`, id, func(rows *sql.Rows) error {
		var g GoalScorer
		err := rows.Scan(&g.Idx, &g.Team, &g.TS, &g.Minute, &g.Scorer)
		r.Scorers = append(r.Scorers, g)
		return err
	})
}
