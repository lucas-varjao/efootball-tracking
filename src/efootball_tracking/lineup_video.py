"""The lineup screens taken from the recording: candidate keyframes, their OCR
boxes (cached), the formation label read again where the whole-frame OCR
missed it, and the card and coach crops. Parsing is in `lineup.py`."""

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import gamestats as gs
from .gamestats import Box
from .lineup import CARD, COACH_PHOTO, Detected, formation_label, parse_screen
from .video import keyframe_times

SCAN = (384, 216)                       # prefilter scale (0.2)
CACHE_DIR = Path("data/lineups")
FORMATION_CELL = (395, 860, 720, 940)   # bottom left of the lineup pitch, 1080p
FORMATION_BOX = (410, 880, 530, 916)    # where a re-read label is placed among the frame's boxes


def candidates(video: str) -> list[float]:
    """Keyframes that may show a lineup / Titulares / instructions screen."""
    w, h = SCAN
    times = keyframe_times(video)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-i", video,
                             "-vf", f"scale={w}:{h}", "-fps_mode", "passthrough", "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    assert proc.stdout is not None
    out = []
    try:
        for t in times:
            buf = proc.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            hsv = cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(h, w, 3), cv2.COLOR_BGR2HSV)
            force = (cv2.inRange(hsv[51:66, 325:361], *map(np.array, gs.YELLOW_HSV)) > 0).mean()
            bar = hsv[36:42, 34:108]
            white = ((bar[..., 2] > 200) & (bar[..., 1] < 40)).mean()
            if force >= 0.12 or white >= 0.5:
                out.append(t)
    finally:
        proc.stdout.close()
        proc.wait()
    return out


def read(video: str, refresh: bool = False) -> list[tuple[float, list[Box]]]:
    """OCR boxes of the candidate keyframes, cached in data/lineups/<id>.json, with
    the formation labels of `formation_cells` added."""
    path = CACHE_DIR / f"{Path(video).stem}.json"
    if path.exists() and not refresh:
        frames = [(f["t"], [Box(*b) for b in f["boxes"]]) for f in json.loads(path.read_text())]
    else:
        reader = gs.Reader()
        frames = [(t, reader.boxes(gs._frame(video, t))) for t in candidates(video)]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([{"t": t, "boxes": [[round(b.x0), round(b.y0), round(b.x1), round(b.y1),
                                                        b.text] for b in bx]} for t, bx in frames],
                                   ensure_ascii=False))
    cells = formation_cells(video, frames, refresh)
    return [(t, bx + [Box(*FORMATION_BOX, cells[t])] if cells.get(t) else bx) for t, bx in frames]


def formation_cells(video: str, frames: list[tuple[float, list[Box]]], refresh: bool = False) -> dict[float, str]:
    """The formation label read again, enlarged, on lineup screens whose label the
    whole-frame OCR missed (a short text like "4-3-3" often is). Cached in
    data/lineups/<id>.formations.json, "" where the cell gave nothing."""
    path = CACHE_DIR / f"{Path(video).stem}.formations.json"
    cache: dict[float, str] = {}
    if path.exists() and not refresh:
        cache = {float(t): v for t, v in json.loads(path.read_text()).items()}
    todo = [t for t, bx in frames if t not in cache
            and (s := parse_screen(bx, t)) is not None and s.formation is None]
    if todo:
        reader = gs.Reader()
        x0, y0, x1, y1 = FORMATION_CELL
        for t in todo:
            cell = cv2.resize(gs._frame(video, t)[y0:y1, x0:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            cell = cv2.copyMakeBorder(cell, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
            cache[t] = next((f for b in reader.boxes(cell) if (f := formation_label(b.text))), "")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({str(t): v for t, v in sorted(cache.items())}, indent=1))
    return cache


class Frames:
    """Frames of one recording by time, decoded once."""

    def __init__(self, video: str) -> None:
        self.video = video
        self.cache: dict[float, np.ndarray] = {}

    def __call__(self, t: float) -> np.ndarray:
        if t not in self.cache:
            self.cache[t] = gs._frame(self.video, t)
        return self.cache[t]


def save_images(frame: Frames, det: Detected, media: Path, match_id: str,
                aligned: dict[tuple[str, int], np.ndarray] | None = None) -> None:
    """Card and coach crops as PNG under media/<match_id>/; sets Card.image / coach_image.
    A card's crop is its aligned one (cards.read, by (team, 1-based idx)) when found."""
    out = media / match_id
    out.mkdir(parents=True, exist_ok=True)
    aligned = aligned or {}
    for team in det.teams.values():
        for i, c in enumerate(team.cards):
            crop = aligned.get((team.team, i + 1))
            if crop is None:
                x0, y0 = int(c.x - (CARD[2] - CARD[0]) / 2), int(c.y - (CARD[3] - CARD[1]) / 2)
                crop = frame(c.t)[max(y0, 0):y0 + CARD[3] - CARD[1], max(x0, 0):x0 + CARD[2] - CARD[0]]
            name = f"card-{team.team}-{i + 1:02d}.png"
            cv2.imwrite(str(out / name), crop)
            c.image = f"{match_id}/{name}"
        if team.photo_t is not None:
            x0, y0, x1, y1 = COACH_PHOTO
            cv2.imwrite(str(out / f"coach-{team.team}.png"), frame(team.photo_t)[y0:y1, x0:x1])
            team.coach_image = f"{match_id}/coach-{team.team}.png"
