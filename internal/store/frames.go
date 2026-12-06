package store

import (
	"context"
	"database/sql"
	"encoding/binary"
	"errors"
	"fmt"
)

// FramesHz is the rate of the stored tracks.
const FramesHz = 10

const (
	trackedPlayers = 22 // team "a" roles 1..11, then team "b"
	blobBytes      = trackedPlayers * 2 * 2
	decimetres     = 10
	framesQuery    = `SELECT t_s, half, possession, dead, ball_x, ball_y, players FROM frames
		WHERE match_id = ? AND t_s >= ? AND t_s <= ? ORDER BY t_s`
)

// Frame is one track sample in team "a"'s frame, positions in metres.
type Frame struct {
	TS         float64      `json:"t_s"`
	Half       int          `json:"half"`
	Possession string       `json:"possession"` // "a", "b" or ""
	Dead       bool         `json:"dead"`
	Ball       *[2]float64  `json:"ball"` // nil when the ball was not seen
	Players    [][2]float64 `json:"players"`
}

// Frames is the answer of one time span of the tracks.
type Frames struct {
	Hz     int     `json:"hz"`
	Frames []Frame `json:"frames"`
}

// Frames returns the tracks with from <= t_s <= to, in time order.
func (s *Store) Frames(ctx context.Context, id string, from, to float64) (*Frames, error) {
	tx, err := s.readTx(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	var one int
	err = tx.QueryRowContext(ctx, `SELECT 1 FROM matches WHERE id = ?`, id).Scan(&one)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, fmt.Errorf("query match %s: %w", id, err)
	}
	out := &Frames{Hz: FramesHz, Frames: []Frame{}}
	err = each(ctx, tx, framesQuery, []any{id, from, to}, func(rows *sql.Rows) error {
		var f Frame
		var dead int
		var bx, by *float64
		var blob []byte
		if err := rows.Scan(&f.TS, &f.Half, &f.Possession, &dead, &bx, &by, &blob); err != nil {
			return err
		}
		if len(blob) != blobBytes {
			return fmt.Errorf("frame at %g s: players has %d bytes, want %d", f.TS, len(blob), blobBytes)
		}
		f.Dead = dead == 1
		if bx != nil && by != nil {
			f.Ball = &[2]float64{*bx, *by}
		}
		f.Players = make([][2]float64, trackedPlayers)
		for i := range f.Players {
			x := int16(binary.LittleEndian.Uint16(blob[4*i:]))
			y := int16(binary.LittleEndian.Uint16(blob[4*i+2:]))
			f.Players[i] = [2]float64{float64(x) / decimetres, float64(y) / decimetres}
		}
		out.Frames = append(out.Frames, f)
		return nil
	})
	if err != nil {
		return nil, err
	}
	return out, nil
}
