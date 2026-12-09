package store

import (
	"context"
	"database/sql"
	"math"
)

// Opponent says who the opponent of a match was, across matches: matches whose
// opponent fielded mostly the same cards share a Key.
type Opponent struct {
	Key   string `json:"key"`   // stable within one database; "" when the lineup was not read
	Nth   int    `json:"nth"`   // 1 for the first match against this opponent, in recording order
	Total int    `json:"total"` // matches against this opponent in the database
}

// Two matches are the same opponent when team "b" fielded at least
// sameSquadCards of the same cards in both; with fewer known cards than a full
// side the bar is sameSquadShare of the smaller set, never below minSharedCards
// (a couple of cards in common is a coincidence: a star card is in many squads).
// Chains link: A~B and B~C make A, B and C one opponent even if A and C overlap
// less, which follows a squad that rotates a few players per match.
const (
	sameSquadCards = 8
	sameSquadShare = 0.7
	minSharedCards = 4
	fullSquadCards = 11
)

// needShared is how many cards two sets must share, given the size of the smaller one.
func needShared(smaller int) int {
	if smaller >= fullSquadCards {
		return sameSquadCards
	}
	need := int(math.Ceil(sameSquadShare * float64(smaller)))
	return min(max(need, minSharedCards), sameSquadCards)
}

// opponents returns the opponent of each match by match id; a match missing
// from the map has no identified opponent.
func opponents(ctx context.Context, tx *sql.Tx) (map[string]Opponent, error) {
	var ids []string // matches with team "b" cards, in match-id (recording) order
	sets := map[string]map[int64]struct{}{}
	err := each(ctx, tx, `SELECT match_id, card_id FROM lineup_cards WHERE team = 'b'
		ORDER BY match_id, idx`, []any{}, func(rows *sql.Rows) error {
		var id string
		var card int64
		if err := rows.Scan(&id, &card); err != nil {
			return err
		}
		if _, ok := sets[id]; !ok {
			ids = append(ids, id)
			sets[id] = map[int64]struct{}{}
		}
		sets[id][card] = struct{}{}
		return nil
	})
	if err != nil {
		return nil, err
	}

	parent := make([]int, len(ids)) // union-find; the root is the earliest match of the cluster
	for i := range parent {
		parent[i] = i
	}
	var find func(int) int
	find = func(i int) int {
		if parent[i] != i {
			parent[i] = find(parent[i])
		}
		return parent[i]
	}
	for i := range ids {
		for j := i + 1; j < len(ids); j++ {
			a, b := sets[ids[i]], sets[ids[j]]
			if sharedCards(a, b) >= needShared(min(len(a), len(b))) {
				ri, rj := find(i), find(j)
				parent[max(ri, rj)] = min(ri, rj)
			}
		}
	}

	size := map[int]int{}
	for i := range ids {
		size[find(i)]++
	}
	out := make(map[string]Opponent, len(ids))
	seen := map[int]int{}
	for i, id := range ids {
		root := find(i)
		seen[root]++
		out[id] = Opponent{Key: ids[root], Nth: seen[root], Total: size[root]}
	}
	return out, nil
}

func sharedCards(a, b map[int64]struct{}) int {
	if len(a) > len(b) {
		a, b = b, a
	}
	n := 0
	for c := range a {
		if _, ok := b[c]; ok {
			n++
		}
	}
	return n
}

// Opponents is opponents in its own read transaction (for other packages, as the baseline).
func (s *Store) Opponents(ctx context.Context) (map[string]Opponent, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	return opponents(ctx, tx)
}
