"""Game clock and score from the HUD scoreboard, read by OCR on keyframes.

The scoreboard (top left, 1080p) shows the home code, the score, the away code
and the game clock ("29:34"). It is hidden in replays and cut-scenes, and the
game clock runs faster than the recording. Reads are cached in
data/hud/<id>.json.

Contract (used by match_cli/report; do not change the signatures):

- `read(video, refresh)`: one `Read` per keyframe where the scoreboard was
  read at all, in time order.
- `clean(reads)`: only consistent reads: the clock never runs back inside a
  period (it restarts at 45:00 for the second half, at 90:00 and 105:00 in
  extra time), scores never drop, an
  isolated read that disagrees with its neighbours is dropped. Every kept read
  has game_s, home and away set.
- `goals(reads)`: one `Goal` per score change of the cleaned reads.
- `game_time(reads, t)`: game seconds at recording times `t`, interpolated
  between consecutive cleaned reads less than MAX_GAP_S apart, NaN elsewhere.

How the HUD looks, as far as the reads depend on it: the full scoreboard is
[home code][home goals][away goals][away code][clock]; during play it sometimes
folds to the clock alone (then the score is unknown on that keyframe). Online
matches add a signal icon to the left and shift everything a few pixels, and
the board sways a little, so nothing is read at fixed positions: the clock is
found by its text, the codes next to it, and the score on the two yellow cells
between the codes (`Ocr.tokens`).

Cleaning keeps the largest set of reads with a consistent clock (so a misread
digit falls out), then the largest set whose score never drops and is seen on
two keyframes in a row. A folded-board read takes the score of its neighbours
when they agree; around a goal (the score unseen for a while) such reads are
left out, so the goal's time is that of the first read that shows the new
score. The clock runs at a fixed multiple of recording time (9x in the matches
seen), which bounds how far a read may jump.
"""

import json
import logging
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from itertools import islice, pairwise
from pathlib import Path

import numpy as np

from .video import keyframe_times

CACHE_DIR = "data/hud"
WORKERS = min(6, os.cpu_count() or 1)
MAX_GAP_S = 30.0

# Crop of the keyframes sent to OCR (x, y, w, h at 1080p): both layouts, the
# clock included, and little else.
REGION = (60, 60, 720, 80)
ROW_TOL = 20            # px: tokens this close in y to the clock are on the scoreboard row
MIN_CONF = 0.6
MIN_TEXT_H, MAX_TEXT_H = 26, 60     # px: the scoreboard's text is ~38 px high, banners' smaller or much bigger
HALF_S = 45 * 60.0      # the second half restarts at 45:00
# Where the clock starts each period: halves, then extra time's two halves.
PERIOD_STARTS_S = (0.0, HALF_S, 90 * 60.0, 105 * 60.0)
MIN_YELLOW_PX = 2500                 # the clock box alone has ~5000 of them in the strip; replays, menus ~500
CELLS_W = (60, 130)                  # px: width of both cells together (~100)
SCORE_REACH = 170      # px: the score starts at most this far left of the away code (really ~110-140)
MAX_MINUTES = 150      # clock reads above this are noise (extra time included)
CLOCK = re.compile(r"(\d{1,3})\D(\d{2})")
# Clock speed (game s per recording s) is a match setting, so the bound that
# rejects jumps is relative to the speed the recording itself shows.
RATE_SLACK = 1.6
TIME_SLACK_S = 4.0
DEFAULT_RATE = 9.0


@dataclass
class Read:
    t: float                 # recording seconds of the keyframe
    game_s: float | None     # clock in seconds ("29:34" -> 1774.0), None when not read
    home: int | None
    away: int | None


@dataclass
class Goal:
    t: float                 # recording seconds of the first read with the new score
    game_s: float | None
    side: str                # "home" or "away", who scored
    home: int                # score after the goal
    away: int


@dataclass
class Token:
    """One OCR text box (full-frame pixels) with its words' x extents."""
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    words: list[tuple[str, float, float]] = field(default_factory=list)   # text, x0, x1

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def digits(self) -> list[tuple[str, float]]:
        """(digit, centre x) of every character; a word read as "51" is split evenly."""
        out = []
        for text, x0, x1 in self.words or [(self.text, self.x0, self.x1)]:
            text = text.replace(" ", "")
            w = (x1 - x0) / max(len(text), 1)
            out += [(c, x0 + w * (i + 0.5)) for i, c in enumerate(text)]
        return out


@dataclass
class Board:
    """What the tokens of a keyframe say about the scoreboard row."""
    game_s: float
    away_code: Token | None     # the text right of the score, None in the folded (clock only) board
    home_code: Token | None     # the one left of the score, None when it was not read
    score: list[Token]          # digit tokens between the home and the away code


def board(tokens: list[Token]) -> Board | None:
    clocks = []
    for k in tokens:
        m = CLOCK.fullmatch(re.sub(r"\s+", "", k.text))
        if m and k.score >= MIN_CONF and int(m[2]) < 60 and int(m[1]) <= MAX_MINUTES:
            clocks.append((k, int(m[1]) * 60.0 + int(m[2])))
    if not clocks:
        return None
    clock, game_s = max(clocks, key=lambda c: c[0].score)
    row = [k for k in tokens if k is not clock and abs(k.cy - clock.cy) <= ROW_TOL and k.x1 <= clock.x0 + 5]
    codes = [k for k in row if sum(c.isalpha() for c in k.text) >= 2]
    if not codes:
        return Board(game_s, None, None, [])
    codes.sort(key=lambda k: k.x1)
    away = codes[-1]
    home = codes[-2] if len(codes) > 1 else None
    # The score sits just left of the away code; the home code is further left.
    score = [k for k in row if k.text.replace(" ", "").isdigit() and k.score >= MIN_CONF
             and away.x0 - SCORE_REACH <= k.x0 and k.x1 <= away.x0 + 5]
    return Board(game_s, away, home, score)


def parse(tokens: list[Token]) -> tuple[float | None, int | None, int | None]:
    """(game_s, home, away) from the OCR tokens of one keyframe; None for what is not there."""
    b = board(tokens)
    if b is None:
        return None, None, None
    digits = sorted((cx, c) for k in b.score for c, cx in k.digits())
    if len(digits) != 2:
        return b.game_s, None, None
    return b.game_s, int(digits[0][1]), int(digits[1][1])


def _stream(video: str, times: list[float]):
    """The REGION of every keyframe, decoding keyframes only."""
    x, y, w, h = REGION
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-i", video,
                             "-vf", f"crop={w}:{h}:{x}:{y}", "-fps_mode", "passthrough", "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    assert proc.stdout is not None
    n = 0
    try:
        for t in times:
            buf = proc.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            n += 1
            yield t, np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        proc.stdout.close()
        proc.wait()
    # A decode that died midway must not be cached as the whole recording.
    if n < len(times) and proc.returncode != 0:
        raise RuntimeError(f"ffmpeg stopped after {n} of {len(times)} keyframes of {video} "
                           f"(exit {proc.returncode})")


class Ocr:
    """RapidOCR (ONNX, CPU) for the small strip. Its input scaling is set to the
    strip's size (the default one blows an 80 px high image up to 736 px), the
    recogniser's minimum width is lowered (crops here are short), and the
    threads are capped: on small inputs more of them only burn CPU."""

    def __init__(self) -> None:
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(params={"Det.limit_type": "max", "Det.limit_side_len": 512,
                                     "Rec.rec_img_shape": [3, 48, 96],
                                     "EngineConfig.onnxruntime.intra_op_num_threads": 1,
                                     "EngineConfig.onnxruntime.inter_op_num_threads": 1})
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)   # "detection result is empty" on every empty strip

    def _rec(self, img: np.ndarray, x0: int, y0: int, x1: int, y1: int, pad: int = 4) -> Token | None:
        """The text in a box of the strip (strip pixels), as a token in full-frame pixels."""
        h, w = img.shape[:2]
        crop = img[max(y0 - pad, 0):min(y1 + pad, h), max(x0 - pad, 0):min(x1 + pad, w)]
        if crop.size == 0:
            return None
        # RapidOCR keeps the last use_* flags, so every call sets all of them.
        rec = self._ocr(crop, use_det=False, use_cls=False, use_rec=True)
        if not rec.txts:
            return None
        x, y = REGION[:2]
        return Token(str(rec.txts[0]), float(rec.scores[0]), x0 + x, y0 + y, x1 + x, y1 + y)

    def tokens(self, img: np.ndarray) -> list[Token]:
        """Detection first, then recognition of the boxes the scoreboard's text
        can be (banners and ads around it are most of the work otherwise). The
        score is not taken from those boxes, which join or drop its digits and
        misread a "1" next to a "0": once the away code is found, each digit is
        read on its own yellow cell."""
        if _yellow(img).sum() < MIN_YELLOW_PX:      # no clock box: replay, cut-scene, menu
            return []
        r = self._ocr(img, use_det=True, use_cls=False, use_rec=False)
        boxes = [] if r.boxes is None else [(int(b[:, 0].min()), int(b[:, 1].min()), int(b[:, 0].max()),
                                             int(b[:, 1].max())) for b in r.boxes]
        # Text cut by the strip's top edge is a banner above the board.
        out = [t for b in boxes if MIN_TEXT_H <= b[3] - b[1] <= MAX_TEXT_H and b[1] >= 3 and (t := self._rec(img, *b))]
        found = board(out)
        if found is None or found.away_code is None or found.home_code is None:
            return out
        x, y = REGION[:2]
        a, h = found.away_code, found.home_code
        top, bottom = int(a.y0 - y), int(a.y1 - y)
        cells = score_cells(img, int(h.x1 - x) + 3, int(a.x0 - x) - 4, top, bottom)
        boxes = [glyph_box(img, c0, c1, top - 6, bottom + 6) for c0, c1 in cells]
        digits = [self._rec(img, *g) if g else None for g in boxes]
        if len(digits) != 2 or any(d is None or not d.text.strip().isdigit() or len(d.text.strip()) != 1 for d in digits):
            return out
        return [k for k in out if k not in found.score] + digits


def _yellow(bgr: np.ndarray) -> np.ndarray:
    """The yellow of the scoreboard's clock and score boxes."""
    b = bgr.astype(np.int16)
    return (b[..., 2] > 150) & (b[..., 1] > 140) & (b[..., 0] < 110)


def glyph_box(img: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> tuple[int, int, int, int] | None:
    """Bounding box of the dark digit inside a yellow cell. The recogniser reads
    a lone digit only when the crop is as tight as a text detector's box: with
    the whole cell, a "1" came out as "0"."""
    sub = img[max(y0, 0) + 4:y1 - 4, x0 + 4:x1 - 4].astype(np.int16)
    ys, xs = np.nonzero((sub[..., 2] < 120) & (sub[..., 1] < 120))
    if xs.size < 20:
        return None
    return (x0 + 4 + int(xs.min()), max(y0, 0) + 4 + int(ys.min()),
            x0 + 4 + int(xs.max()) + 1, max(y0, 0) + 4 + int(ys.max()) + 1)


def score_cells(img: np.ndarray, left: int, right: int, y0: int, y1: int) -> list[tuple[int, int]]:
    """The x extents of the two score cells (yellow squares, one digit each)
    between the home code (`left`, strip pixels) and the away code (`right`);
    [] when they are not there. A digit leaves the cell's columns mostly
    yellow, and the dark rule between the cells is thin, so the yellow extent
    split in half gives both."""
    left = max(left, 0)
    band = img[max(y0, 0):y1, left:max(right, left)]
    if band.size == 0:
        return []
    cols = np.flatnonzero(_yellow(band).mean(axis=0) > 0.12)
    if cols.size == 0:
        return []
    a, b = left + int(cols[0]), left + int(cols[-1]) + 1
    if not CELLS_W[0] <= b - a <= CELLS_W[1]:
        return []
    mid = (a + b) // 2
    return [(a, mid), (mid, b)]


def read_video(video: str, workers: int = WORKERS) -> list[Read]:
    """The OCR runs in threads, one single-threaded model each: onnxruntime
    releases the GIL, and many small inputs scale better that way than with
    its own threads."""
    local = threading.local()

    def one(item: tuple[float, np.ndarray]) -> Read | None:
        if not hasattr(local, "ocr"):
            local.ocr = Ocr()
        game_s, home, away = parse(local.ocr.tokens(item[1]))
        return None if game_s is None else Read(item[0], game_s, home, away)

    out = []
    with ThreadPoolExecutor(workers) as pool:
        frames = _stream(video, keyframe_times(video))
        while chunk := list(islice(frames, 8 * workers)):
            out += [r for r in pool.map(one, chunk) if r is not None]
    return out


def read(video: str, refresh: bool = False) -> list[Read]:
    """Cached in data/hud/<id>.json."""
    path = Path(CACHE_DIR) / f"{Path(video).stem}.json"
    if path.exists() and not refresh:
        return [Read(**r) for r in json.loads(path.read_text())]
    reads = read_video(video)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([asdict(r) for r in reads]))
    return reads


def _clock_rate(reads: list[Read]) -> float:
    """Median clock speed over keyframes that follow each other (game s per recording s)."""
    slopes = [(b.game_s - a.game_s) / (b.t - a.t) for a, b in pairwise(reads)
              if a.game_s is not None and b.game_s is not None and 0 < b.t - a.t <= 1.5
              and 0 < b.game_s - a.game_s < 60]
    return float(np.median(slopes)) if len(slopes) >= 10 else DEFAULT_RATE


def _clock_chain(reads: list[Read]) -> list[Read]:
    """The largest set of reads whose clock is consistent: non-decreasing, never
    faster than the recording's own clock speed allows, restarting at the start
    of each later period (45:00, and 90:00 and 105:00 in extra time) after
    stoppage time. A misread digit breaks consistency with its neighbours, so
    it falls out of the largest set."""
    n = len(reads)
    if n == 0:
        return []
    t = np.array([r.t for r in reads])
    g = np.array([r.game_s for r in reads])
    bound = _clock_rate(reads) * RATE_SLACK
    periods = len(PERIOD_STARTS_S)
    best = np.zeros((n, periods), int)     # chain length ending at i, in period p
    best[:, 0] = 1                         # a later period's chain needs its restart
    prev = np.full((n, periods, 2), -1, int)   # (j, period of j)
    for i in range(1, n):
        dt = t[i] - t[:i]
        dg = g[i] - g[:i]
        ok = (dg >= 0) & (dg <= bound * dt + TIME_SLACK_S)
        steps = [(p, ok, p) for p in range(periods)]
        # Restart: the clock was past the period's start and is back at it (or a little after).
        for p, start in enumerate(PERIOD_STARTS_S[1:], 1):
            restart = (dg < 0) & (g[:i] >= start) & (g[i] >= start - 2) & (g[i] <= start + bound * dt + TIME_SLACK_S)
            steps.append((p, restart, p - 1))
        for p, mask, src in steps:
            cand = np.where(mask, best[:i, src], 0)
            j = int(cand.argmax())
            if cand[j] > 0 and cand[j] + 1 > best[i, p]:
                best[i, p] = cand[j] + 1
                prev[i, p] = (j, src)
    i, h = max(((i, p) for i in range(n) for p in range(periods)), key=lambda k: (best[k], k[0]))
    chain = []
    while i >= 0:
        chain.append(reads[i])
        i, h = prev[i, h]
    return chain[::-1]


def _score_chain(reads: list[Read]) -> list[Read]:
    """Reads whose score is part of the longest run that never drops (both
    sides non-decreasing)."""
    n = len(reads)
    if n == 0:
        return []
    h = np.array([r.home for r in reads])
    a = np.array([r.away for r in reads])
    best = np.ones(n, int)
    prev = np.full(n, -1, int)
    for i in range(1, n):
        cand = np.where((h[:i] <= h[i]) & (a[:i] <= a[i]), best[:i], 0)
        j = int(cand.argmax())
        if cand[j] > 0:
            best[i], prev[i] = cand[j] + 1, j
    i = int(max(range(n), key=lambda k: (best[k], k)))
    chain = []
    while i >= 0:
        chain.append(reads[i])
        i = prev[i]
    return chain[::-1]


def _stable_scores(reads: list[Read]) -> list[Read]:
    """Reads of the scoreboard with a score seen on two consecutive score reads at
    least: a single read that differs from both neighbours is a misread. The
    last read has no next one to confirm it, so it stays when it is exactly one
    goal more than the read before (a goal just before the recording ends)."""
    out = []
    for k, r in enumerate(reads):
        same = (k > 0 and (reads[k - 1].home, reads[k - 1].away) == (r.home, r.away)) or \
               (k + 1 < len(reads) and (reads[k + 1].home, reads[k + 1].away) == (r.home, r.away))
        if not same and k == len(reads) - 1 and k > 0:
            p = reads[k - 1]
            same = (r.home - p.home, r.away - p.away) in ((1, 0), (0, 1))
        if same:
            out.append(r)
    return out or reads


def clean(reads: list[Read]) -> list[Read]:
    timed = _clock_chain(sorted((r for r in reads if r.game_s is not None), key=lambda r: r.t))
    scored = _score_chain(_stable_scores([r for r in timed if r.home is not None and r.away is not None]))
    if not scored:
        return []
    out = []
    # A keyframe where the board was folded takes the score of its neighbours
    # when both agree; between two different scores (a goal in between) or
    # before the first one seen it is not known, so it is left out.
    k = 0
    for r in timed:
        while k < len(scored) and scored[k].t < r.t:
            k += 1
        before = scored[k - 1] if k > 0 else None
        after = scored[k] if k < len(scored) else None
        if after is not None and after.t == r.t:
            out.append(Read(r.t, r.game_s, after.home, after.away))
        elif before is not None and (after is None or (before.home, before.away) == (after.home, after.away)):
            out.append(Read(r.t, r.game_s, before.home, before.away))
        elif before is None and after is not None and (after.home, after.away) == (0, 0):
            out.append(Read(r.t, r.game_s, 0, 0))
    return out


def normal_time_end(reads: list[Read]) -> float | None:
    """Recording time of the last cleaned read of normal time when the clock
    restarts at 90:00 later (extra time), else None."""
    et = PERIOD_STARTS_S[2]
    for a, b in pairwise(reads):
        if a.game_s is not None and b.game_s is not None and b.game_s < a.game_s and \
                et - 2 <= b.game_s < PERIOD_STARTS_S[3]:
            return a.t
    return None


def goals(reads: list[Read]) -> list[Goal]:
    out = []
    for a, b in pairwise(reads):
        if a.home is None or a.away is None or b.home is None or b.away is None:
            continue
        home, away = a.home, a.away
        # Two goals between consecutive reads: the home one is listed first.
        for side, n in (("home", b.home - a.home), ("away", b.away - a.away)):
            for _ in range(max(n, 0)):
                home, away = (home + 1, away) if side == "home" else (home, away + 1)
                out.append(Goal(b.t, b.game_s, side, home, away))
    return out


def game_time(reads: list[Read], t: np.ndarray) -> np.ndarray:
    pts = sorted((r.t, r.game_s) for r in reads if r.game_s is not None)
    t = np.asarray(t, float)
    out = np.full(t.shape, np.nan)
    if not pts:
        return out
    rt = np.array([p[0] for p in pts])
    rg = np.array([p[1] for p in pts])
    if len(pts) > 1:
        k = np.searchsorted(rt, t, side="right") - 1          # the read at or before t
        inside = (k >= 0) & (k < len(rt) - 1)
        k = np.clip(k, 0, len(rt) - 2)
        span = rt[k + 1] - rt[k]
        # A pair that spans the half-time restart (the clock runs back) has no game time between.
        ok = inside & (span < MAX_GAP_S) & (rg[k + 1] >= rg[k])
        frac = (t - rt[k]) / np.where(span > 0, span, 1)
        out[ok] = (rg[k] + frac * (rg[k + 1] - rg[k]))[ok]
    # At the time of a read the clock is known, whatever the gaps around it.
    i = np.minimum(np.searchsorted(rt, t), len(rt) - 1)
    hit = rt[i] == t
    out[hit] = rg[i][hit]
    return out
