"""Screens around the final whistle and after goals: the "Pontuação dos
jogadores" ratings screen that follows the full-time stats, and the scorer and
minute the game shows a few seconds after each goal, read by OCR.

Contract (match_cli.py and store.py use these; do not change them):

- `detect(video, rec, screens, goals, refresh=False)` -> Found. `screens`: every
  stats screen found (gamestats.for_video); `goals`: (recording time, radar
  team) of each HUD goal, at the moment the ball went in (match_checks.goal_moment).
- Scorer.t: the goal's recording time from `goals` (None when it could not be
  matched); scorers in time order.

How the screens look (1080p):

- Ratings: right after the last full-time stats screen, for only 0.5-4 s, so
  keyframes can miss it and RATINGS_S of video is decoded at RATINGS_FPS. Its
  magenta title "Pontuação dos jogadores" sits on a mostly dark frame. Two
  columns, home on the left, a row per player: shirt number, name, rating, and a
  white star after the rating of the player of the match. At most 13 rows per
  team (the other pages are never shown).
- Scorer band: ~7 s after the ball goes in, for 1-1.5 s, a row above the lower
  scoreboard (the one with the yellow strip under the team names) shows the
  scorer and minute ("29'", "45+1'") on the scoring side: left half home.
- Scorer summary: the same rows, one per goal of each side stacked upward from
  the oldest (at most 5 seen), shown a few seconds before the half-time and
  full-time stats screens (unless the player skips it). It fills the goals whose
  band was not read, by order within each side, when the counts agree.
"""

import functools
import heapq
import json
import re
import subprocess
import unicodedata
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from .gamestats import SAME_SCREEN_S, Box, Reader, Screen
from .recordings import Recording
from .video import Crop
from .video import keyframe_times as _keyframe_times

CACHE_DIR = Path("data/postmatch")
CACHE_VERSION = 1

RATINGS_S, RATINGS_FPS = 15.0, 4
TITLE_REGION = (1000, 1400, 300, 370)          # x0, x1, y0, y1 of the magenta title
MAGENTA_HSV = ((160, 150, 150), (175, 255, 255))
MIN_MAGENTA, MIN_DARK = 300, 0.5               # title pixels; share of the frame below grey 40
RATINGS_TRIES = 3                              # frames OCR'd at most, the most magenta first
TITLES = ("pontuacaodosjogadores", "playerratings")      # compared without spaces: OCR drops some
ROW_TOL = 14                                   # px: boxes this close in y are one row (rows ~39 px apart)
ROWS_SPAN = 560                                # px below the title the rows go down to
MAX_ROWS = 13
STAR = (15, 110, 16)                           # px right of the rating box (from, to), half height
MIN_STAR_PIXELS = 80                           # white pixels of the star (~28 px wide)

BAND = Crop(0, 680, 1920, 320)                 # the scorer rows and the lower scoreboard
STRIP = (950, 965, 300, 1600)                  # y0, y1, x0, x1 of the scoreboard's yellow strip
MIN_STRIP = 0.3
BOTTOM_ROW = (845, 870)                        # y of the lowest scorer row's navy background
MIN_NAVY = 0.5                                 # share of it (~0.85 with a row, ~0 without)
GOAL_WINDOW = (-6.0, 20.0)                     # s around the goal's moment the band is looked for
GOAL_FPS = 2
GOAL_VOTES = 2                                 # equal reads that end the search
SUMMARY_S = 30.0                               # s before a stats screen the summary is looked for
SUMMARY_CAP = 5                                # rows per side the summary shows at most
COLUMNS = {"home": (189, 843), "away": (1077, 1731)}    # x of each side's rows
ROWS_Y = (690, 885)                            # y of the scorer rows
MINUTE_W = 140                                 # px: the minute sits this close to its column's right edge
MINUTE = re.compile(r"(\d{1,3})\s*(?:\+\s*(\d{1,2}))?\s*['’`´]?")

keyframe_times = functools.lru_cache(maxsize=2)(_keyframe_times)    # read once per recording


@dataclass
class Rating:
    team: str                   # radar team
    number: int | None
    name: str
    rating: float
    motm: bool


@dataclass
class Scorer:
    team: str
    t: float | None
    minute: str                 # as shown: "29'", "45+1'"
    scorer: str


@dataclass
class Found:
    ratings: list[Rating] = field(default_factory=list)     # per team in screen order
    scorers: list[Scorer] = field(default_factory=list)


@dataclass
class Row:
    """One scorer row as read: the minute None when OCR missed it."""
    name: str
    minute: str | None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def minute(text: str) -> str | None:
    """A minute mark as the game writes it ("29'", "90+2'"), None if text is not one."""
    m = MINUTE.fullmatch(text.strip())
    if not m or not 1 <= int(m[1]) <= 130:
        return None
    return f"{int(m[1])}+{int(m[2])}'" if m[2] else f"{int(m[1])}'"


def minute_key(m: str) -> tuple[int, int]:
    """Sort key of a minute mark: "45+1'" between "45'" and "46'"."""
    base, _, extra = m.rstrip("'").partition("+")
    return int(base), int(extra or 0)


# --- ratings screen ---------------------------------------------------------

RATING_ROW = re.compile(r"(?:(\d{1,3})\s+)?(.*?[^\W\d_].*?)\s+(\d{1,2})\s*[.,]\s*(\d)\s*([★*☆])?")


def _star(img: np.ndarray, box: Box) -> bool:
    x0, x1 = int(box.x1) + STAR[0], int(box.x1) + STAR[1]
    y0, y1 = max(int(box.cy) - STAR[2], 0), int(box.cy) + STAR[2]
    patch = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    return int((patch > 200).sum()) >= MIN_STAR_PIXELS


def parse_ratings(boxes: list[Box], img: np.ndarray | None = None) -> list[Rating]:
    """The rows of a ratings screen from its OCR boxes (full-frame pixels), team =
    "home" / "away"; [] if it is not one. With `img` the star is also found by its
    pixels (OCR seldom reads it)."""
    title = next((b for b in boxes if any(k in _norm(b.text).replace(" ", "") for k in TITLES)), None)
    if title is None:
        return []
    mid = title.cx
    body = [b for b in boxes if title.cy + 20 < b.cy < title.cy + ROWS_SPAN and abs(b.cx - mid) < 700]
    out = []
    for side, half in (("home", [b for b in body if b.cx < mid]), ("away", [b for b in body if b.cx >= mid])):
        rows: list[Rating] = []
        for row in _rows(half):
            text = " ".join(b.text.strip() for b in sorted(row, key=lambda b: b.x0))
            m = RATING_ROW.fullmatch(text)
            if not m:
                continue
            value = float(f"{m[3]}.{m[4]}")
            if not 3.0 <= value <= 10.0:
                continue
            motm = bool(m[5])
            if img is not None and not motm:
                rating_box = next((b for b in sorted(row, key=lambda b: -b.x1) if re.search(r"\d[.,]\d", b.text)), None)
                motm = rating_box is not None and _star(img, rating_box)
            rows.append(Rating(side, int(m[1]) if m[1] else None, m[2].strip(), value, motm))
        out += rows[:MAX_ROWS]
    return out


def _rows(boxes: list[Box]) -> list[list[Box]]:
    """Boxes grouped into rows by their centre's y, top to bottom."""
    rows: list[list[Box]] = []
    for b in sorted(boxes, key=lambda b: b.cy):
        if rows and abs(b.cy - np.mean([x.cy for x in rows[-1]])) < ROW_TOL:
            rows[-1].append(b)
        else:
            rows.append([b])
    return rows


def _ratings_screen(frame: np.ndarray) -> int:
    """Magenta title pixels when the frame looks like the ratings screen, else 0."""
    x0, x1, y0, y1 = TITLE_REGION
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    magenta = int((cv2.inRange(hsv, *map(np.array, MAGENTA_HSV)) > 0).sum())
    dark = float((cv2.cvtColor(frame[::8, ::8], cv2.COLOR_BGR2GRAY) < 40).mean())
    return magenta if magenta >= MIN_MAGENTA and dark >= MIN_DARK else 0


def read_ratings(video: str, t0: float, reader: Reader) -> tuple[float | None, list[Rating]]:
    """The ratings screen in [t0, t0 + RATINGS_S]: (its time, rows), the frame with
    the most rows among the RATINGS_TRIES most magenta ones."""
    hits = ((m, t, f) for t, f in _decode(video, t0, RATINGS_S, None, RATINGS_FPS) if (m := _ratings_screen(f)))
    best: tuple[float | None, list[Rating]] = (None, [])
    for _, t, f in heapq.nlargest(RATINGS_TRIES, hits, key=lambda h: h[0]):
        rows = parse_ratings(reader.boxes(f), f)
        if len(rows) > len(best[1]):
            best = (t, rows)
        if all(sum(r.team == s for r in rows) >= 11 for s in COLUMNS):
            break
    return best


# --- scorer rows --------------------------------------------------------------

def _rows_up(band: np.ndarray) -> bool:
    """Whether a scorer row may be on screen (`band` is a BAND crop): the lower
    scoreboard's yellow strip, and the navy background of a side's bottom row."""
    y0, y1, x0, x1 = STRIP
    s = band[y0 - BAND.y:y1 - BAND.y, x0:x1].astype(int)
    if float(((s[..., 2] > 180) & (s[..., 1] > 180) & (s[..., 0] < 90)).mean()) < MIN_STRIP:
        return False
    y0, y1 = BOTTOM_ROW
    for c0, c1 in COLUMNS.values():
        r = band[y0 - BAND.y:y1 - BAND.y, c0 + 10:c1 - 10].astype(int)
        if float(((r[..., 0] > r[..., 2] + 15) & (r[..., 0] < 120) & (r[..., 1] < 80)).mean()) >= MIN_NAVY:
            return True
    return False


def _minute_cell(reader: Reader, img: np.ndarray, side: str, cy: float, offset: int) -> str | None:
    """The minute read again on its cell alone, enlarged (whole-band OCR can miss a short "6'")."""
    x1 = COLUMNS[side][1]
    y0, y1 = int(cy) - 18 - offset, int(cy) + 18 - offset
    cell = cv2.resize(img[max(y0, 0):y1, x1 - MINUTE_W:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    cell = cv2.copyMakeBorder(cell, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    return next((m for b in reader.boxes(cell) if (m := minute(b.text))), None)


def parse_rows(boxes: list[Box], reader: Reader | None = None, img: np.ndarray | None = None,
               offset: int = 0) -> dict[str, list[Row]]:
    """The scorer rows of each side, bottom (oldest) first, from OCR boxes in
    full-frame pixels. With `reader` and `img` (whose row 0 is full-frame y `offset`)
    a row whose minute OCR missed is read again from its cell."""
    out: dict[str, list[Row]] = {}
    for side, (c0, c1) in COLUMNS.items():
        cand = [b for b in boxes if ROWS_Y[0] < b.cy < ROWS_Y[1] and c0 - 20 < b.x0 and b.x1 < c1 + 30]
        rows = []
        for row in reversed(_rows(cand)):
            name, mark = [], None
            for b in sorted(row, key=lambda b: b.x0):
                text = b.text.strip()
                if b.x0 > c1 - MINUTE_W - 60 and (m := minute(text)):
                    mark = m
                elif b.x0 < c0 + 200 and sum(ch.isalpha() for ch in text) >= 3:
                    head, _, tail = text.rpartition(" ")
                    if head and (m := minute(tail)):        # "Kylian Mbappé 29'" read as one box
                        text, mark = head, m
                    name.append(text)
            if not name:
                continue
            if mark is None and reader is not None and img is not None:
                mark = _minute_cell(reader, img, side, float(np.mean([b.cy for b in row])), offset)
            rows.append(Row(" ".join(name), mark))
        out[side] = rows
    return out


def _band_frames(video: str, t0: float, dur: float, fps: float | None) -> Iterator[tuple[float, np.ndarray]]:
    return ((t, f) for t, f in _decode(video, t0, dur, BAND, fps) if _rows_up(f))


def read_band(video: str, t: float, reader: Reader) -> dict[str, list[str]]:
    """The scorer band after a goal at t: side -> [name, minute], the read seen most
    often (GOAL_VOTES equal reads end the search)."""
    votes: Counter[tuple[str, str, str]] = Counter()
    for _, f in _band_frames(video, max(t + GOAL_WINDOW[0], 0.0), GOAL_WINDOW[1] - GOAL_WINDOW[0], GOAL_FPS):
        for side, rows in parse_rows(_offset(reader.boxes(f)), reader, f, BAND.y).items():
            if rows and rows[-1].minute:              # the band holds one row; the top one is the newest
                votes[side, rows[-1].name, rows[-1].minute] += 1
        if votes and votes.most_common(1)[0][1] >= GOAL_VOTES:
            break
    out: dict[str, list[str]] = {}
    for (side, name, mark), _ in votes.most_common():
        out.setdefault(side, [name, mark])
    return out


def read_summary(video: str, t: float, reader: Reader) -> dict[str, list[list]]:
    """The scorer summary on the keyframes of the SUMMARY_S before a stats screen
    at t: side -> [[name, minute], ...] bottom first, the frame with the most rows."""
    times = [k for k in keyframe_times(video) if t - SUMMARY_S <= k < t]
    best: dict[str, list[Row]] = {}
    if times:
        for _, f in _band_frames(video, times[0], t - times[0], None):
            rows = parse_rows(_offset(reader.boxes(f)), reader, f, BAND.y)
            if sum(len(r) for r in rows.values()) > sum(len(r) for r in best.values()):
                best = rows
    return {side: [[r.name, r.minute] for r in rows] for side, rows in best.items() if rows}


def _offset(boxes: list[Box]) -> list[Box]:
    return [Box(b.x0, b.y0 + BAND.y, b.x1, b.y1 + BAND.y, b.text) for b in boxes]


def _decode(video: str, t0: float, dur: float, crop: Crop | None, fps: float | None,
            ) -> Iterator[tuple[float, np.ndarray]]:
    """(time, frame) of [t0, t0 + dur]: at `fps`, or the keyframes when fps is None."""
    times = None if fps else [k for k in keyframe_times(video) if t0 <= k < t0 + dur]
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if fps is None:
        cmd += ["-skip_frame", "nokey"]
    cmd += ["-ss", f"{t0}", "-i", video, "-t", f"{dur}", "-an"]
    w, h = (crop.w, crop.h) if crop else (1920, 1080)
    vf = [f"fps={fps}"] if fps else []
    if crop:
        vf.append(f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y}")
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-fps_mode", "passthrough" if fps is None else "cfr", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    try:
        i = 0
        while len(buf := proc.stdout.read(w * h * 3)) == w * h * 3:
            t = t0 + i / fps if fps else (times[i] if times and i < len(times) else t0 + i)
            yield t, np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            i += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


# --- putting it together ----------------------------------------------------

def _increasing(rows: list[Row]) -> bool:
    keys = [minute_key(r.minute) for r in rows if r.minute]
    return all(a < b for a, b in pairwise(keys))


def _side_scorers(goals: list[float], bands: list[Row | None],
                  summaries: list[tuple[float, list[Row]]]) -> tuple[dict[int, Row], list[Row]]:
    """One side's goals (times, in order) and their band reads, filled from the summaries
    (latest first): row k of a summary is the side's k-th goal when the summary has a row
    per goal before it (or is full at SUMMARY_CAP rows) and agrees with the band reads.
    A summary with more rows than HUD goals gives the extra rows (t unknown) when every
    HUD goal's band minute is among its rows."""
    got = {i: b for i, b in enumerate(bands) if b is not None and b.minute}
    extras: list[Row] = []
    for t, rows in sorted(summaries, key=lambda s: -s[0]):
        before = [i for i, g in enumerate(goals) if g < t]
        if not rows or not _increasing(rows):
            continue
        if len(rows) == len(before) or SUMMARY_CAP <= len(rows) < len(before):
            pairs = list(zip(before, rows, strict=False))
            if any(i in got and r.minute and got[i].minute != r.minute for i, r in pairs):
                continue
            for i, r in pairs:
                if i not in got and r.minute:
                    got[i] = r
        elif len(rows) > len(before) and all(i in got for i in before):
            minutes = {r.minute for r in rows}
            if all(got[i].minute in minutes for i in before):
                seen = {got[i].minute for i in before} | {r.minute for r in extras}
                extras += [r for r in rows if r.minute and r.minute not in seen]
    return got, extras


def combine(rec: Recording, ratings: list[Rating], goals: Sequence[tuple[float, str]],
            bands: Sequence[dict[str, Row]], summaries: Sequence[tuple[float, dict[str, list[Row]]]]) -> Found:
    """The Found of a match from what was read: `ratings` with team = "home" / "away",
    `bands[i]` the band read after goals[i] (side -> row), `summaries` (stats screen
    time, side -> rows bottom first)."""
    team_of = {tm.side: k for k, tm in rec.teams.items()}
    out = Found([Rating(team_of[r.team], r.number, r.name, r.rating, r.motm) for r in ratings])
    order = sorted(range(len(goals)), key=lambda i: goals[i][0])
    for side, team in team_of.items():
        mine = [i for i in order if goals[i][1] == team]
        got, extras = _side_scorers([goals[i][0] for i in mine], [bands[i].get(side) for i in mine],
                                    [(t, s.get(side, [])) for t, s in summaries])
        out.scorers += [Scorer(team, goals[mine[k]][0], r.minute or "", r.name) for k, r in got.items()]
        out.scorers += [Scorer(team, None, r.minute or "", r.name) for r in extras]
    out.scorers.sort(key=lambda s: (minute_key(s.minute), s.t if s.t is not None else float("inf")))
    return out


def _screen_starts(screens: Sequence[Screen]) -> list[float]:
    """When each stats screen came up: the first of each run of reads of one moment."""
    starts, last = [], None
    for s in sorted(screens, key=lambda s: s.t):
        if last is None or s.moment != last.moment or s.t - last.t > SAME_SCREEN_S:
            starts.append(s.t)
        last = s
    return starts


def _key(t: float) -> str:
    return f"{t:.2f}"


def detect(video: str, rec: Recording, screens: Sequence[Screen], goals: Sequence[tuple[float, str]],
           refresh: bool = False) -> Found:
    path = CACHE_DIR / f"{Path(video).stem}.json"
    cache = json.loads(path.read_text()) if path.exists() and not refresh else {}
    if cache.get("version") != CACHE_VERSION:
        cache = {"version": CACHE_VERSION, "ratings": {}, "bands": {}, "summaries": {}}
    reader: Reader | None = None
    changed = False

    def ocr() -> Reader:
        nonlocal reader, changed
        reader, changed = reader or Reader(), True
        return reader

    full = max((s.t for s in screens if s.moment == "full"), default=None)
    if full is not None and _key(full) not in cache["ratings"]:
        t, rows = read_ratings(video, full, ocr())
        cache["ratings"][_key(full)] = {"t": t, "rows": [asdict(r) for r in rows]}
    for t, _ in goals:
        if _key(t) not in cache["bands"]:
            cache["bands"][_key(t)] = read_band(video, t, ocr())
    starts = _screen_starts(screens)
    for t in starts:
        if _key(t) not in cache["summaries"]:
            cache["summaries"][_key(t)] = read_summary(video, t, ocr())
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    ratings = [Rating(**r) for r in cache["ratings"][_key(full)]["rows"]] if full is not None else []
    bands = [{side: Row(*v) for side, v in cache["bands"][_key(t)].items()} for t, _ in goals]
    summaries = [(t, {side: [Row(*r) for r in rows] for side, rows in cache["summaries"][_key(t)].items()})
                 for t in starts]
    return combine(rec, ratings, goals, bands, summaries)
