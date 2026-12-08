"""The game's own stats screens (half-time and full-time), read by OCR.

They give the score and the game's possession, shots, passes... to check the
radar estimates against. The recording has one keyframe per second (OBS
profile), so only keyframes are decoded: candidates are those with some of
the screen's yellow background, then OCR confirms them ("Posse de bola" and
"Intervalo" / "Fim de jogo") and reads the table.

The table is three columns: home value, stat name, away value. Rows are found
from the OCR boxes, so the layout does not have to be pixel exact.
"""

import json
import logging
import re
import subprocess
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .video import keyframe_times

YELLOW_HSV = ((24, 150, 150), (36, 255, 255))
MIN_YELLOW = 0.15           # stats screens ~0.21; gameplay < 0.05
SCAN_SIZE = (192, 108)
ROW_TOL = 22                # px (1080p): boxes this close in y are one row
MOMENTS = {"intervalo": "half", "half time": "half", "fim de jogo": "full", "full time": "full"}
POSSESSION = ("posse de bola", "possession")
SCORE_CELL = (20, 110)      # px (1080p) from the table's middle to each score cell's inner and outer edge
SCORE_ROW = (100, 10)       # px above the moment line: the score row's top and bottom
POSSESSION_CELL = (160, 320)    # px from the table's middle to each possession value's inner and outer edge
POSSESSION_ROW = 30         # px above and below the "Posse de bola" label's centre
CACHE_DIR = Path("data/stats")
# Reads of one screen sit this close; extra time's halves (15 game minutes) are
# at least ~100 s of recording apart.
SAME_SCREEN_S = 60.0
CACHE_VERSION = 3           # 3: possession read again from its cells


@dataclass
class Box:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Screen:
    moment: str                         # "half" or "full"
    t: float                            # seconds of the recording
    home_goals: int | None
    away_goals: int | None
    stats: list[tuple[str, float, float]] = field(default_factory=list)  # name, home, away
    coaches: list[str] = field(default_factory=list)                     # [home, away] under the table
    teams: list[str] = field(default_factory=list)                       # [home, away] beside the score

    def value(self, names: tuple[str, ...]) -> tuple[float, float] | None:
        for name, h, a in self.stats:
            if _norm(name) in names:
                return h, a
        return None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def _number(s: str) -> float | None:
    m = re.fullmatch(r"\s*(\d{1,4})\s*%?\s*", s)
    return float(m[1]) if m else None


def parse(boxes: list[Box], t: float = 0.0) -> Screen | None:
    """A stats screen from OCR boxes (full-frame pixels), None if it is not one."""
    moment = next((MOMENTS[k] for b in boxes for k in MOMENTS if k in _norm(b.text)), None)
    title = next((b for b in boxes if _norm(b.text) in POSSESSION), None)
    if moment is None or title is None:
        return None
    mid = title.cx
    numbers = [(b, v) for b in boxes if (v := _number(b.text)) is not None]
    stats = []
    last = title.cy
    for label in sorted((b for b in boxes if _number(b.text) is None and abs(b.cx - mid) < 120
                         and b.cy >= title.cy - ROW_TOL), key=lambda b: b.cy):
        row = [(b, v) for b, v in numbers if abs(b.cy - label.cy) < ROW_TOL]
        left = [(b, v) for b, v in row if b.cx < label.x0]
        right = [(b, v) for b, v in row if b.cx > label.x1]
        if left and right:
            h = max(left, key=lambda bv: bv[0].cx)[1]       # the ones nearest the label
            a = min(right, key=lambda bv: bv[0].cx)[1]
            last = label.cy
            # The game's two possession shares always add up to 100: any other pair is a misread.
            if _norm(label.text) not in POSSESSION or h + a == 100:
                stats.append((label.text.strip(), h, a))
    # Score: the two numbers on the row of team names above the moment line.
    marker = next(b for b in boxes if any(k in _norm(b.text) for k in MOMENTS))
    above = [(b, v) for b, v in numbers
             if 10 < marker.cy - b.cy < 100 and abs(b.cx - mid) < 200 and v < 30]
    score = sorted(above, key=lambda bv: bv[0].cx)
    home_goals, away_goals = (int(score[0][1]), int(score[-1][1])) if len(score) >= 2 else (None, None)
    return Screen(moment, t, home_goals, away_goals, stats, _coaches(boxes, mid, last), _teams(boxes, mid, marker))


def spaced(name: str) -> str:
    """OCR drops the space between words in big type: "FCBarcelona" -> "FC Barcelona"."""
    return re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-zà-ÿ])", " ", name.strip())


def _teams(boxes: list[Box], mid: float, marker: Box) -> list[str]:
    """The team names on the score row, above the moment line: [home, away]."""
    row = [b for b in boxes if _number(b.text) is None and 10 < marker.cy - b.cy < 100
           and 120 < abs(b.cx - mid) < 700 and sum(c.isalpha() for c in b.text) >= 3]
    left = [b for b in row if b.cx < mid]
    right = [b for b in row if b.cx > mid]
    if not (left and right):
        return []
    return [spaced(max(left, key=lambda b: b.cx).text), spaced(min(right, key=lambda b: b.cx).text)]


def _coaches(boxes: list[Box], mid: float, last: float) -> list[str]:
    """The coaches' names: the first row under the table with a name on each side of the middle."""
    below = sorted((b for b in boxes if _number(b.text) is None and b.cy > last + ROW_TOL
                    and abs(b.cx - mid) < 400), key=lambda b: b.cy)
    for b in below:
        row = [x for x in below if abs(x.cy - b.cy) < ROW_TOL]
        left = [x for x in row if x.x1 <= mid + 10]
        right = [x for x in row if x.x0 >= mid - 10]
        if left and right:
            return [max(left, key=lambda x: x.x1).text.strip(), min(right, key=lambda x: x.x0).text.strip()]
    return []


def candidates(video: str) -> list[float]:
    """Keyframe times whose share of the stats-screen yellow is at least MIN_YELLOW."""
    times = keyframe_times(video)
    w, h = SCAN_SIZE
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
            if (cv2.inRange(hsv, *map(np.array, YELLOW_HSV)) > 0).mean() >= MIN_YELLOW:
                out.append(t)
    finally:
        proc.stdout.close()
        proc.wait()
    return out


def _frame(video: str, t: float) -> np.ndarray:
    buf = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t}", "-i", video,
                          "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(buf, np.uint8).reshape(1080, 1920, 3)


class Reader:
    """RapidOCR (ONNX, CPU), loaded once."""

    def __init__(self) -> None:
        from rapidocr import RapidOCR  # heavy import: only when screens are read

        self._ocr = RapidOCR()
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)   # it sets INFO on construction

    def boxes(self, img: np.ndarray) -> list[Box]:
        r = self._ocr(img)
        if r.boxes is None:
            return []
        return [Box(float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()),
                    float(b[:, 1].max()), str(txt)) for b, txt in zip(r.boxes, r.txts, strict=True)]


def _cells(reader: "Reader", img: np.ndarray, mid: float, edges: tuple[int, int], y0: float, y1: float,
           ) -> list[list[float]]:
    """The numbers OCR reads on the cell left and right of the table's middle, each
    enlarged on its own: on the whole frame OCR can miss or garble a short value."""
    y0, y1 = max(int(y0), 0), int(y1)
    out = []
    for x0, x1 in ((mid - edges[1], mid - edges[0]), (mid + edges[0], mid + edges[1])):
        cell = cv2.resize(img[y0:y1, int(x0):int(x1)], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        cell = cv2.copyMakeBorder(cell, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
        out.append([v for b in reader.boxes(cell) if (v := _number(b.text)) is not None])
    return out


def score_cells(reader: "Reader", img: np.ndarray, boxes: list[Box]) -> tuple[int | None, int | None]:
    """The score read again cell by cell (`_cells`). `boxes` are the frame's, from a
    stats screen (see `parse`)."""
    mid = next(b for b in boxes if _norm(b.text) in POSSESSION).cx
    marker = next(b for b in boxes if any(k in _norm(b.text) for k in MOMENTS))
    goals = []
    for values in _cells(reader, img, mid, SCORE_CELL, marker.cy - SCORE_ROW[0], marker.cy - SCORE_ROW[1]):
        values = [v for v in values if v < 30]
        goals.append(int(values[0]) if len(values) == 1 else None)
    return goals[0], goals[1]


def possession_cells(reader: "Reader", img: np.ndarray, boxes: list[Box]) -> tuple[float, float] | None:
    """Possession read again cell by cell (`_cells`; whole-frame OCR read a "59%" as
    "%6S"), None unless each cell gives one value and the two add up to 100."""
    title = next(b for b in boxes if _norm(b.text) in POSSESSION)
    home, away = _cells(reader, img, title.cx, POSSESSION_CELL,
                        title.cy - POSSESSION_ROW, title.cy + POSSESSION_ROW)
    if len(home) == len(away) == 1 and home[0] + away[0] == 100:
        return home[0], away[0]
    return None


def pick(screens: list[Screen]) -> list[Screen]:
    """One screen per moment, the most complete read of it (both score digits
    read first, then the most stats, then the earliest). A match with extra
    time shows each screen twice: "Fim de jogo" after 90 minutes and after 120,
    "Intervalo" at half-time and between extra time's halves. The match's
    half-time is the "Intervalo" before the first "Fim de jogo", its full time
    the last "Fim de jogo" (its reads within SAME_SCREEN_S)."""
    full = [s for s in screens if s.moment == "full"]
    last_full = max((s.t for s in full), default=None)
    first_full = min((s.t for s in full), default=np.inf)
    out = []
    for group in ([s for s in screens if s.moment == "half" and s.t < first_full],
                  [s for s in full if last_full is not None and s.t >= last_full - SAME_SCREEN_S]):
        if group:
            out.append(max(group, key=lambda s: (s.home_goals is not None and s.away_goals is not None,
                                                 len(s.stats), -s.t)))
    return sorted(out, key=lambda s: s.t)


def normal_time_end(screens: list[Screen]) -> float | None:
    """Time of the first "Fim de jogo" read when another screen comes after it
    (the match went to extra time), else None."""
    first_full = min((s.t for s in screens if s.moment == "full"), default=None)
    if first_full is not None and any(s.t > first_full + SAME_SCREEN_S for s in screens):
        return first_full
    return None


def find(video: str) -> list[Screen]:
    """Every read of a stats screen in the recording, in time order."""
    reader = Reader()
    screens = []
    for t in candidates(video):
        img = _frame(video, t)
        boxes = reader.boxes(img)
        screen = parse(boxes, t)
        if screen is None:
            continue
        if screen.home_goals is None or screen.away_goals is None:
            screen.home_goals, screen.away_goals = score_cells(reader, img, boxes)
        if screen.value(POSSESSION) is None and (poss := possession_cells(reader, img, boxes)):
            title = next(b for b in boxes if _norm(b.text) in POSSESSION)
            screen.stats.insert(0, (title.text.strip(), *poss))
        screens.append(screen)
    return screens


def for_video(video: str, refresh: bool = False) -> list[Screen]:
    """Every read (`find`; `pick` gives one per moment), cached in
    data/stats/<id>.json. A cache from before extra time was handled (a bare
    list, one read per moment already picked) is read again."""
    path = CACHE_DIR / f"{Path(video).stem}.json"
    cached = json.loads(path.read_text()) if path.exists() and not refresh else None
    if isinstance(cached, dict) and cached.get("version") == CACHE_VERSION:
        screens = [Screen(**{**s, "stats": [tuple(x) for x in s["stats"]]}) for s in cached["screens"]]
    else:
        screens = find(video)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": CACHE_VERSION, "screens": [asdict(s) for s in screens]},
                                   ensure_ascii=False, indent=1))
    return screens
