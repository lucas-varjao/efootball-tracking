"""Team colours of one match, learned from its own radar.

Radar dots take their fill from the kits, so every match has its own pair of
colours. `calibrate` collects the fill colour of clear dots over a sample of
frames and splits them in two clusters. Team "a" is the one inside the
selection ring when there is one (Lucas's team); otherwise the order is
arbitrary and only stable within the recording.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import radar
from .video import read_frames

PALETTE_DIR = Path("data/palettes")
CLEAR_FRAC = 0.9       # candidates used for calibration: almost the whole rim passes
# Lab units: floor for the per-team acceptance radius. Fills of dots in a
# crowd or over a bright scene drift 15-30 from their centre; the two teams
# sit 60-95 apart on the recordings so far.
MIN_MAX_DIST = 35.0
MIN_RING_VOTES = 10    # frames with the selection ring away from the ball


class NoRadar(RuntimeError):
    """Too few radar dots to learn the team colours: the recording has no match."""


@dataclass
class Palette:
    centres: dict[str, list[float]]   # team -> Lab centre
    max_dist: dict[str, float]        # team -> acceptance radius (Lab)
    ring_team: str | None = None      # team of the selection ring; None: no ring seen

    def classify(self, lab: np.ndarray) -> str | None:
        best, best_d = None, np.inf
        for team, c in self.centres.items():
            d = float(np.linalg.norm(lab - np.asarray(c)))
            if d <= self.max_dist[team] and d < best_d:
                best, best_d = team, d
        return best

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"centres": self.centres, "max_dist": self.max_dist,
                                    "ring_team": self.ring_team}, indent=2))

    @classmethod
    def load(cls, path: Path) -> "Palette":
        d = json.loads(path.read_text())
        return cls(d["centres"], d["max_dist"], d.get("ring_team"))


def calibrate(video: str, every: int = 30, max_frames: int = 200) -> Palette:
    fills, ring_fills = [], []
    used = 0
    for img in read_frames(video, radar.RADAR_CROP, every=every):
        if not radar.radar_visible(img):
            continue
        selected, ball = radar.markers(img)
        for c in radar.candidates(img):
            if c.frac < CLEAR_FRAC:
                continue
            if ball is not None and radar._near(c, ball.x, ball.y, 6):
                continue
            if selected is not None and radar._near(c, selected.x, selected.y, 6):
                continue
            fills.append(c.fill)
        # The ball marker often sits on the controlled player and its yellow
        # would colour his fill: only use the ring when the ball is away.
        if selected is not None and (ball is None or not radar._near(selected, ball.x, ball.y, 10)):
            ring_fills.append(radar.fill_lab(img, selected.x, selected.y, 1.5))
        used += 1
        if used >= max_frames:
            break
    if len(fills) < 20:
        raise NoRadar(f"{video}: only {len(fills)} clear dots in {used} radar frames")
    data = np.array(fills, np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.1)
    _, labels, centres = cv2.kmeans(data, 2, None, crit, 5, cv2.KMEANS_PP_CENTERS)
    labels = labels.ravel()
    order, ring_team = [0, 1], None
    if len(ring_fills) >= MIN_RING_VOTES:
        # Majority vote: the cluster nearest to the fill inside the ring.
        rf = np.array(ring_fills)
        votes = np.linalg.norm(rf - centres[1], axis=1) < np.linalg.norm(rf - centres[0], axis=1)
        if votes.mean() > 0.5:
            order = [1, 0]
        ring_team = radar.TEAMS[0]
    out_c, out_d = {}, {}
    for team, k in zip(radar.TEAMS, order):
        dist = np.linalg.norm(data[labels == k] - centres[k], axis=1)
        out_c[team] = [round(float(v), 2) for v in centres[k]]
        out_d[team] = round(max(MIN_MAX_DIST, 2.0 * float(np.percentile(dist, 95))), 2)
    return Palette(out_c, out_d, ring_team)


def for_video(video: str, refresh: bool = False) -> Palette:
    """Cached palette of a recording (data/palettes/<stem>.json)."""
    path = PALETTE_DIR / f"{Path(video).stem}.json"
    if path.exists() and not refresh:
        return Palette.load(path)
    p = calibrate(video)
    p.save(path)
    return p
