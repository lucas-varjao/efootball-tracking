"""The in-play banner read from the recording, frame by frame (banners.py turns
the reads into substitutions and incidents).

How the banner looks (1080p): a yellow title (x 264-690, y 72-120:
"Substituições", "Cartão amarelo", "Expulso", "Em tratamento", "Voltou do
tratamento"), a dark name strip under it (y 120-160) ending in a mark (a red
down arrow for the player going off, a green up arrow for the one coming on, a
card for a booking) and the player's crest on the right (x 690-780). The same
panel also shows live stats ("Posse de bola", "Passes conc. (%)"...).

The title's yellow is looked for on every keyframe (one per second); each run
of keyframes that has it and whose title reads as a banner of interest is
decoded again at WINDOW_FPS, because a name stays on for about a second and
can sit between two keyframes. Title and name are read on their own tight
crops (recognition only), so the stadium text around the panel never mixes
in. The reads are cached in data/banners/<id>.json.
"""

import json
import logging
import subprocess
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from itertools import islice
from pathlib import Path

import cv2
import numpy as np

from .video import keyframe_times

CACHE_DIR = "data/banners"
CACHE_VERSION = 1
WORKERS = 6
WINDOW_FPS = 4.0
RUN_GAP_S = 3.0          # keyframes with the title this close are one run
PAD_S = 1.0              # decoded before and after a run
# Regions (x0, y0, x1, y1) at 1080p. Everything is decoded as STRIP.
STRIP = (264, 72, 780, 162)
TITLE_YELLOW = (304, 80, 680, 112)      # yellow test (the title text is a small share of it)
TITLE = (270, 76, 684, 118)
NAME = (270, 122, 616, 160)
MARK = (620, 125, 690, 155)
CREST = (694, 76, 776, 158)
YELLOW_HSV = ((24, 150, 150), (36, 255, 255))   # gamestats' stats-screen yellow
MIN_TITLE_YELLOW = 0.5   # the title has ~0.87, a panel sliding in or out less
MIN_MARK_PX = 100        # the arrow has ~330 px of its colour
GREEN_HSV = ((45, 120, 120), (75, 255, 255))
RED_HSV = (((0, 120, 120), (8, 255, 255)), ((172, 120, 120), (180, 255, 255)))
CREST_SIZE = 8           # crest thumbnail side, px
TITLES = {"substituicoes": "sub", "cartao amarelo": "yellow", "expulso": "red",
          "em tratamento": "injury", "voltou do tratamento": "injury_back"}
MIN_TITLE_RATIO = 0.75


@dataclass
class Frame:
    """What one decoded frame of the banner says."""
    t: float
    title: str
    name: str
    name_score: float
    mark: str | None         # "on" (green arrow), "off" (red: an arrow or a red card), None
    crest: list[int]         # CREST_SIZE^2 BGR thumbnail, flattened


def norm(text: str) -> str:
    """Lower case, no accents, letters and digits only, single spaces."""
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in s).split())


def kind_of(title: str) -> str | None:
    """"sub" or one of banners.KINDS for a banner title read by OCR; None for anything else."""
    t = norm(title)
    if not t:
        return None
    best = max(TITLES, key=lambda k: SequenceMatcher(None, t, k).ratio())
    return TITLES[best] if SequenceMatcher(None, t, best).ratio() >= MIN_TITLE_RATIO else None


def _sub(img: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x0, y0 = STRIP[:2]
    return img[box[1] - y0:box[3] - y0, box[0] - x0:box[2] - x0]


def title_yellow(img: np.ndarray) -> float:
    hsv = cv2.cvtColor(_sub(img, TITLE_YELLOW), cv2.COLOR_BGR2HSV)
    return float((cv2.inRange(hsv, *map(np.array, YELLOW_HSV)) > 0).mean())


def mark(img: np.ndarray) -> str | None:
    hsv = cv2.cvtColor(_sub(img, MARK), cv2.COLOR_BGR2HSV)
    green = int((cv2.inRange(hsv, *map(np.array, GREEN_HSV)) > 0).sum())
    red = sum(int((cv2.inRange(hsv, *map(np.array, r)) > 0).sum()) for r in RED_HSV)
    if max(green, red) < MIN_MARK_PX:
        return None
    return "on" if green > red else "off"


def crest(img: np.ndarray) -> list[int]:
    return cv2.resize(_sub(img, CREST), (CREST_SIZE, CREST_SIZE), interpolation=cv2.INTER_AREA).flatten().tolist()


class Ocr:
    """RapidOCR recognition only, on the title and name crops."""

    def __init__(self) -> None:
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 1,
                                     "EngineConfig.onnxruntime.inter_op_num_threads": 1})
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)

    def text(self, crop: np.ndarray) -> tuple[str, float]:
        r = self._ocr(np.ascontiguousarray(crop), use_det=False, use_cls=False, use_rec=True)
        if not r.txts:
            return "", 0.0
        return str(r.txts[0]).strip(), float(r.scores[0])

    def frame(self, t: float, img: np.ndarray) -> Frame:
        title, _ = self.text(_sub(img, TITLE))
        name, score = self.text(_sub(img, NAME)) if kind_of(title) else ("", 0.0)
        return Frame(round(t, 2), title, name, round(score, 3), mark(img), crest(img))


def _ffmpeg(args: list[str], n: int | None = None):
    """Frames of STRIP from an ffmpeg run (`args`: input and filters)."""
    x0, y0, x1, y1 = STRIP
    w, h = x1 - x0, y1 - y0
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *args, "-an", "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    assert proc.stdout is not None
    k = 0
    try:
        while n is None or k < n:
            buf = proc.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            k += 1
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        proc.stdout.close()
        proc.wait()
    # A decode that died midway must not be cached as the whole recording or window. With n,
    # ffmpeg killed by the closed pipe after the n-th frame is the normal end, not a failure.
    if proc.returncode != 0 and (n is None or k < n):
        raise RuntimeError(f"ffmpeg stopped after {k} frames (exit {proc.returncode})")


def _crop() -> str:
    x0, y0, x1, y1 = STRIP
    return f"crop={x1 - x0}:{y1 - y0}:{x0}:{y0}"


def keyframes(video: str) -> list[tuple[float, np.ndarray]]:
    """Keyframes whose title area is yellow."""
    times = keyframe_times(video)
    frames = _ffmpeg(["-skip_frame", "nokey", "-i", video, "-vf", _crop(), "-fps_mode", "passthrough"],
                     len(times))
    return [(t, img) for t, img in zip(times, frames, strict=False) if title_yellow(img) >= MIN_TITLE_YELLOW]


def runs(times: list[float], gap: float = RUN_GAP_S) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for t in sorted(times):
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [(a, b) for a, b in out]


def window(video: str, t0: float, t1: float) -> list[tuple[float, np.ndarray]]:
    """[t0, t1] at WINDOW_FPS."""
    t0 = max(t0, 0.0)
    frames = _ffmpeg(["-ss", f"{t0:.3f}", "-i", video, "-t", f"{t1 - t0:.3f}",
                      "-vf", f"fps={WINDOW_FPS},{_crop()}"])
    return [(t0 + k / WINDOW_FPS, img) for k, img in enumerate(frames)]


def read_video(video: str, workers: int = WORKERS) -> list[Frame]:
    """The OCR runs in threads, one single-threaded model each (as hud.read_video)."""
    local = threading.local()

    def ocr() -> Ocr:
        if not hasattr(local, "ocr"):
            local.ocr = Ocr()
        return local.ocr

    def title(item: tuple[float, np.ndarray]) -> tuple[float, str | None]:
        return item[0], kind_of(ocr().text(_sub(item[1], TITLE))[0])

    def one(item: tuple[float, np.ndarray]) -> Frame:
        return ocr().frame(*item)

    out: list[Frame] = []
    with ThreadPoolExecutor(workers) as pool:
        wanted = [t for t, kind in pool.map(title, keyframes(video)) if kind]
        for t0, t1 in runs(wanted):
            frames = (f for f in window(video, t0 - PAD_S, t1 + PAD_S) if title_yellow(f[1]) >= MIN_TITLE_YELLOW)
            while chunk := list(islice(frames, 8 * workers)):
                out += [f for f in pool.map(one, chunk) if kind_of(f.title)]
    return out


def read(video: str, refresh: bool = False) -> list[Frame]:
    """Cached in data/banners/<id>.json."""
    path = Path(CACHE_DIR) / f"{Path(video).stem}.json"
    if path.exists() and not refresh:
        data = json.loads(path.read_text())
        if data.get("version") == CACHE_VERSION:
            return [Frame(**f) for f in data["frames"]]
    frames = read_video(video)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": CACHE_VERSION, "frames": [asdict(f) for f in frames]},
                               ensure_ascii=False))
    return frames
