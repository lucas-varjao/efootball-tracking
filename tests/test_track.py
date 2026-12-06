"""Tracker on synthetic players: dropped dots, long occlusions and false positives."""

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from efootball_tracking import track

FPS = 60.0


def _walk(rng: np.random.Generator, n: int, players: int) -> np.ndarray:
    """Smooth paths at up to ~7 m/s inside the pitch, (n, players, 2)."""
    pos = np.empty((n, players, 2))
    pos[0] = rng.uniform((10, 8), (95, 60), (players, 2))
    vel = rng.normal(0, 3, (players, 2))
    for i in range(1, n):
        vel += rng.normal(0, 0.6, (players, 2))
        speed = np.linalg.norm(vel, axis=1, keepdims=True)
        vel *= np.minimum(1, 7 / np.maximum(speed, 1e-9))
        pos[i] = pos[i - 1] + vel / FPS
        out = (pos[i] < (2, 2)) | (pos[i] > (103, 66))
        vel[out] *= -1
        pos[i] = np.clip(pos[i], (2, 2), (103, 66))
    return pos


def _detections(rng, truth, team, drop=0.1, occlusions=(), fakes=()):
    rows = []
    n, players, _ = truth.shape
    for i in range(n):
        for p in range(players):
            if rng.random() < drop or any(p == q and a <= i < b for q, a, b in occlusions):
                continue
            x, y = truth[i, p] + rng.normal(0, 0.08, 2)
            rows.append((i, i / FPS, team, x, y, 1.0))
        for x, y, a, b in fakes:
            if a <= i < b:
                rows.append((i, i / FPS, team, x, y, 0.6))
    return rows


def _errors(players: pd.DataFrame, truth: np.ndarray, team: str):
    """Per-frame Hungarian match of slots to true players: position errors, and
    the share of frames in which each slot follows its usual player."""
    d = players[players["team"] == team].sort_values(["frame", "slot"])
    errs, follows = [], []
    for frame, g in d.groupby("frame"):
        xy = g[["x", "y"]].to_numpy()
        cost = np.linalg.norm(xy[:, None] - truth[frame][None], axis=2)
        r, c = linear_sum_assignment(cost)
        errs.extend(cost[r, c])
        follows.append(dict(zip(g["slot"].to_numpy()[r], c, strict=True)))
    same = 0
    for s in range(track.PLAYERS):
        seq = [f[s] for f in follows if s in f]
        same += np.bincount(seq).max()
    return np.array(errs), same / sum(len(f) for f in follows)


def test_tracks_through_drops_occlusions_and_fakes():
    rng = np.random.default_rng(7)
    n = 900
    truth = {t: _walk(rng, n, 11) for t in ("a", "b")}
    rows = _detections(rng, truth["a"], "a", occlusions=[(3, 100, 220), (8, 400, 700)],
                       fakes=[(50, 30, 10, 13), (70, 50, 300, 302)])
    # A false dot lasting 1.5 s (scene behind the radar while the camera is still).
    rows += _detections(rng, truth["b"], "b", drop=0.2, fakes=[(20, 20, 300, 390)])
    df = pd.DataFrame(rows, columns=["frame", "t", "kind", "x_m", "y_m", "score"])
    tr = track.track(df, FPS)

    assert tr.quality["segments"] == 1
    assert tr.quality["full_frames_share"] > 0.99
    for team in ("a", "b"):
        errs, same = _errors(tr.players, truth[team], team)
        assert np.median(errs) < 0.2, team
        assert np.percentile(errs, 99) < 6, team
        assert same > 0.9, team


def test_segments_restart_after_radar_gap():
    rng = np.random.default_rng(1)
    truth = _walk(rng, 200, 11)
    rows = [r for r in _detections(rng, truth, "a", drop=0) if not 80 <= r[0] < 140]
    df = pd.DataFrame(rows, columns=["frame", "t", "kind", "x_m", "y_m", "score"])
    tr = track.track(df, FPS)
    assert tr.quality["segments"] == 2
    assert not tr.players["frame"].between(80, 139).any()


def test_fill_interpolates_and_holds_ends():
    t = np.arange(6, dtype=float)
    xy = np.array([[np.nan, 0], [0, 0], [np.nan, np.nan], [2, 2], [np.nan, np.nan], [np.nan, 9]])
    xy[0, 1] = np.nan
    xy[5, 1] = np.nan
    out = track.fill(t, xy)
    np.testing.assert_allclose(out[:, 0], [0, 0, 1, 2, 2, 2])
