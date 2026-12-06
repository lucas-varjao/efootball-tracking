"""Player and ball detection on the eFootball HUD radar (minimap).

The radar is a translucent panel at the bottom centre of the screen with the
pitch drawn on it. Players are opaque discs, ~10 px across, filled with a
colour taken from their team's kit and edged by a light rim; the colours change
from match to match. The ball is a yellow dot inside a dashed yellow ring, and
the player Lucas controls has a cyan ring around his dot; those two never
change. All geometry below is for a 1920x1080 capture.

Dots are found by shape: every dot's rim is much brighter than the panel just
outside it, whatever its fill. The team comes from the fill colour, matched
against the match's palette (see `palette.py`).
"""

from dataclasses import dataclass
from importlib import resources

import cv2
import numpy as np

from .video import Crop

# Region read from each frame; a few pixels of margin around the panel.
RADAR_CROP = Crop(x=815, y=860, w=290, h=180)
# Radar panel inside the crop (x0, y0, x1, y1): detections outside are ignored,
# the 3D scene shows at full brightness there.
PANEL = (10, 10, 281, 172)
# Dot centres are searched inside the panel and, beyond its edge, only around
# the corner flags (a corner taker's dot sticks out of the panel there).
CORNER_FLAG_R = 12.0
# Pitch lines drawn on the radar (touchlines, goal lines), crop pixels.
PITCH = (14.0, 13.0, 277.0, 168.0)
PITCH_M = (105.0, 68.0)

TEAMS = ("a", "b")  # "a": Lucas's team (the one with the selection ring)

# Fixed markers. OpenCV HSV (H 0-179).
SELECTED_HSV = [((85, 170, 190), (94, 255, 255))]
# Ball: saturated bright yellow. Gold kit dots reach S ~170 / V ~180 and never
# pass 220 on both; 3/4 of the ball marker's pixels do.
BALL_HSV = [((18, 220, 220), (34, 255, 255))]
SELECTED_RING_RADIUS = 5.5  # px, measured on labelled frames (ring spans ~4-6.5)
SELECTED_RADIUS = 4.5       # px; a dot this close to the ring centre is its own dot

# Rim test: brightness on the rim vs just outside it, in N directions.
# Measured profiles (all palettes): rim ~165-200 at r 4-4.5, panel ~65-80 at r >= 6.
RIM_R_IN, RIM_R_OUT = 4.25, 6.25
RIM_ANGLES = 24
RIM_MIN_STEP = 40.0     # grey levels: a direction counts when rim - outside exceeds this
RIM_MIN_FRAC = 0.6      # share of directions that must count
# Dots touching others (corners, box scrambles) lose rim directions to their
# neighbours' rims. Weaker candidates are taken only while their team still
# has fewer than 11 dots, strongest first, next to another dot or marker, and
# with a clear rim step on average (gaps between dots and scene stuff are dim).
RIM_WEAK_FRAC = 0.35
PLAYERS_PER_TEAM = 11
CROWD_R = 12.0          # px: a weak candidate needs a dot or marker this close
WEAK_MIN_CONTRAST = 50.0  # grey levels: mean rim step a weak candidate needs
PEAK_MIN_SEP = 3.0      # px between two candidate centres
FILL_R = 2.0            # px: the fill colour is averaged inside this radius
BALL_EXCLUDE = 3.5      # px: a candidate centred on the ball is the ball marker
#                         (dots next to it show through its dashed ring)
LINE_SCORE_MIN = 10.0   # radar on screen: ~20+; off: < 5 on the recordings so far


@dataclass(frozen=True)
class Dot:
    kind: str          # "a", "b", "ball" or "selected"
    x: float           # crop pixels; pixel (x, y) has its centre at integer (x, y)
    y: float
    score: float = 1.0  # share of rim directions that passed (1.0 for markers)


@dataclass(frozen=True)
class Candidate:
    x: float
    y: float
    frac: float              # share of rim directions that passed
    contrast: float          # mean rim - outside step, grey levels
    fill: np.ndarray         # mean fill colour, CIE Lab (L 0-100)


# --- radar on screen ---------------------------------------------------------

_LINES = cv2.imread(str(resources.files(__package__) / "assets" / "radar_lines.png"), 0) > 0
_k3, _k7 = np.ones((3, 3), np.uint8), np.ones((7, 7), np.uint8)
_NEAR_LINES = (cv2.dilate(_LINES.astype(np.uint8), _k7) > 0) & ~(cv2.dilate(_LINES.astype(np.uint8), _k3) > 0)


def line_score(crop_bgr: np.ndarray) -> float:
    """How much brighter the radar's pitch lines are than the pixels beside them."""
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hp = g - cv2.GaussianBlur(g, (0, 0), 2.0)
    return float(hp[_LINES].mean() - hp[_NEAR_LINES].mean())


def radar_visible(crop_bgr: np.ndarray) -> bool:
    return line_score(crop_bgr) >= LINE_SCORE_MIN


# --- candidate dots ----------------------------------------------------------

def _area_mask(corner_r: float) -> np.ndarray:
    """The panel plus discs of `corner_r` around the four corner flags."""
    m = np.zeros((RADAR_CROP.h, RADAR_CROP.w), bool)
    x0, y0, x1, y1 = PANEL
    m[y0:y1, x0:x1] = True
    yy, xx = np.mgrid[:RADAR_CROP.h, :RADAR_CROP.w]
    px0, py0, px1, py1 = PITCH
    for cx, cy in ((px0, py0), (px1, py0), (px0, py1), (px1, py1)):
        m |= (xx - cx) ** 2 + (yy - cy) ** 2 <= corner_r ** 2
    return m


_DOT_AREA_MASK = _area_mask(CORNER_FLAG_R)

_ANG = np.linspace(0, 2 * np.pi, RIM_ANGLES, endpoint=False)
_COS, _SIN = np.cos(_ANG).astype(np.float32), np.sin(_ANG).astype(np.float32)


def _sample(img: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Bilinear samples of `img` at float coordinates (any matching shapes)."""
    shape = xs.shape
    mx = xs.reshape(1, -1).astype(np.float32)
    my = ys.reshape(1, -1).astype(np.float32)
    out = cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out.reshape(shape + img.shape[2:])


def _rim_steps(gray: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Rim minus outside brightness per direction, shape (len(xs), RIM_ANGLES)."""
    px, py = xs[:, None], ys[:, None]
    inner = _sample(gray, px + RIM_R_IN * _COS, py + RIM_R_IN * _SIN)
    outer = _sample(gray, px + RIM_R_OUT * _COS, py + RIM_R_OUT * _SIN)
    return inner - outer


def _rim_maps(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-pixel share of passing directions and mean step."""
    h, w = gray.shape
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    passed = np.zeros((h, w), np.float32)
    total = np.zeros((h, w), np.float32)
    for c, s in zip(_COS, _SIN):
        inner = cv2.remap(gray, gx + RIM_R_IN * c, gy + RIM_R_IN * s, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
        outer = cv2.remap(gray, gx + RIM_R_OUT * c, gy + RIM_R_OUT * s, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
        step = inner - outer
        passed += step > RIM_MIN_STEP
        total += step
    return passed / RIM_ANGLES, total / RIM_ANGLES


def _refine(gray: np.ndarray, x: float, y: float) -> tuple[float, float]:
    """Sub-pixel centre: the offset (0.25 px grid) with the highest mean rim step."""
    offs = np.arange(-0.75, 0.76, 0.25, dtype=np.float32)
    ox, oy = np.meshgrid(offs, offs)
    xs, ys = (x + ox).ravel(), (y + oy).ravel()
    score = _rim_steps(gray, xs, ys).mean(axis=1)
    i = int(np.argmax(score))
    return float(xs[i]), float(ys[i])


def fill_lab(crop_bgr: np.ndarray, x: float, y: float, r: float = FILL_R) -> np.ndarray:
    """Fill colour (CIE Lab): median of samples inside radius r, so a ring or a
    neighbouring dot reaching into the fill does not pull it."""
    pts = [(0.0, 0.0)] + [(rr * np.cos(a), rr * np.sin(a)) for rr in (r / 2, r)
                          for a in np.linspace(0, 2 * np.pi, 8, endpoint=False)]
    xs = np.array([x + dx for dx, _ in pts], np.float32)
    ys = np.array([y + dy for _, dy in pts], np.float32)
    bgr = _sample(crop_bgr.astype(np.float32) / 255.0, xs, ys)
    lab = cv2.cvtColor(bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2Lab).reshape(-1, 3)
    return np.median(lab, axis=0)


def candidates(crop_bgr: np.ndarray, min_frac: float = RIM_MIN_FRAC) -> list[Candidate]:
    """Every disc-shaped bright-rimmed thing on the panel, strongest first."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    frac, mean = _rim_maps(gray)
    ok = _DOT_AREA_MASK
    peak = (mean == cv2.dilate(mean, _k3)) & (frac >= min_frac) & ok
    ys, xs = np.nonzero(peak)
    order = np.argsort(-mean[ys, xs])
    kept: list[tuple[int, int]] = []
    for x, y in zip(xs[order], ys[order]):
        if all((x - kx) ** 2 + (y - ky) ** 2 >= PEAK_MIN_SEP ** 2 for kx, ky in kept):
            kept.append((int(x), int(y)))
    out = []
    for x, y in kept:
        rx, ry = _refine(gray, float(x), float(y))
        out.append(Candidate(rx, ry, float(frac[y, x]), float(mean[y, x]), fill_lab(crop_bgr, rx, ry)))
    return out


# --- fixed markers -----------------------------------------------------------

# Markers are drawn around dots, so near the corner flags they reach a ring
# radius further out than the dots.
_MARKER_AREA = _area_mask(CORNER_FLAG_R + 7)


def _mask(hsv: np.ndarray, ranges) -> np.ndarray:
    m = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in ranges:
        m |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    m[~_MARKER_AREA] = 0
    return m


def _ring(hsv: np.ndarray, ranges, kind: str, radius: float | None = None) -> Dot | None:
    """Centre of a ring marker (ball, selected player): one per frame at most.

    With a known radius the centre is fitted to the ring, so it stays right
    when part of the ring is covered (the ball marker over the selection ring).
    """
    ys, xs = np.nonzero(_mask(hsv, ranges))
    if len(xs) < 6:
        return None
    cx, cy = float(np.median(xs)), float(np.median(ys))
    near = (xs - cx) ** 2 + (ys - cy) ** 2 <= 10 ** 2
    if near.sum() < 6:
        return None
    xs, ys = xs[near], ys[near]
    cx, cy = float(xs.mean()), float(ys.mean())
    if radius is not None:
        cx, cy = _fit_centre(xs, ys, cx, cy, radius)
    return Dot(kind, cx, cy)


def _fit_centre(xs, ys, cx, cy, radius, search=4.0, step=0.25, tol=1.25):
    """Centre near (cx, cy) with the most ring pixels at `radius` from it."""
    offs = np.arange(-search, search + step / 2, step)
    gx, gy = np.meshgrid(cx + offs, cy + offs)
    d = np.hypot(xs[None, None, :] - gx[..., None], ys[None, None, :] - gy[..., None])
    score = (np.abs(d - radius) <= tol).sum(axis=2).astype(float)
    score -= 1e-3 * np.hypot(gx - cx, gy - cy)  # ties: stay near the centroid
    iy, ix = np.unravel_index(np.argmax(score), score.shape)
    return float(gx[iy, ix]), float(gy[iy, ix])


def markers(crop_bgr: np.ndarray) -> tuple[Dot | None, Dot | None]:
    """(selected, ball) markers, each None when absent."""
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    return (_ring(hsv, SELECTED_HSV, "selected", SELECTED_RING_RADIUS),
            _ring(hsv, BALL_HSV, "ball"))


# --- detection ---------------------------------------------------------------

def _near(d, x: float, y: float, r: float) -> bool:
    return (d.x - x) ** 2 + (d.y - y) ** 2 < r ** 2


# Fill samples for a dot that may be partly covered: rings up to just inside the rim.
_FILL_PTS = np.array([(0.0, 0.0)] + [(r * np.cos(a), r * np.sin(a)) for r in (1.0, 2.0, 3.0)
                                     for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)],
                     np.float32)
COVER_R = 5.0           # px: a dot on top covers this radius around its centre
MIN_FILL_SAMPLES = 4


def _marker_pixels(hsv: np.ndarray) -> np.ndarray:
    """Pixels of the ball marker or the selection ring (loose colour match)."""
    out = np.zeros(hsv.shape[:2], bool)
    for (lo, hi) in BALL_HSV + SELECTED_HSV:
        lo = (lo[0], max(lo[1] - 40, 0), max(lo[2] - 40, 0))
        out |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8)) > 0
    return out


def _visible_fill(crop_bgr: np.ndarray, c: Candidate, covers: list[tuple[float, float, float]],
                  markers_px: np.ndarray):
    """Fill colour from the part of the dot not under anything drawn on top:
    other dots (by geometry) and the ball marker / selection ring (by colour,
    since the ball's ring is dashed and dots show through its gaps)."""
    xs, ys = c.x + _FILL_PTS[:, 0], c.y + _FILL_PTS[:, 1]
    keep = np.ones(len(xs), bool)
    for cx, cy, r in covers:
        keep &= (xs - cx) ** 2 + (ys - cy) ** 2 >= r ** 2
    h, w = markers_px.shape
    ix = np.clip(np.rint(xs).astype(int), 0, w - 1)
    iy = np.clip(np.rint(ys).astype(int), 0, h - 1)
    keep &= ~markers_px[iy, ix]
    if keep.sum() < MIN_FILL_SAMPLES:
        return None
    bgr = _sample(crop_bgr.astype(np.float32) / 255.0, xs[keep], ys[keep])
    lab = cv2.cvtColor(bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2Lab).reshape(-1, 3)
    return np.median(lab, axis=0)


# The ball marker is a solid yellow disc (r <= ~2 px) inside a dashed yellow
# ring (r ~4-5 px). The gap between them (r ~3 px) shows the dot of the player
# carrying the ball, or the panel when the ball is loose.
_CARRIER_PTS = np.array([(r * np.cos(a), r * np.sin(a)) for r in (2.75, 3.25)
                         for a in np.linspace(0, 2 * np.pi, 16, endpoint=False)], np.float32)
CARRIER_MIN_SAMPLES = 6


def panel_lab(crop_bgr: np.ndarray) -> np.ndarray:
    """Median colour of the radar panel (dots are a small share of it)."""
    x0, y0, x1, y1 = PANEL
    sub = crop_bgr[y0:y1:3, x0:x1:3].astype(np.float32) / 255.0
    return np.median(cv2.cvtColor(sub, cv2.COLOR_BGR2Lab).reshape(-1, 3), axis=0)


def carrier_fill(crop_bgr: np.ndarray, ball: Dot, markers_px: np.ndarray) -> np.ndarray | None:
    """Colours seen through the ball marker's gap (Lab per sample), None if too little shows."""
    xs, ys = ball.x + _CARRIER_PTS[:, 0], ball.y + _CARRIER_PTS[:, 1]
    h, w = markers_px.shape
    ix = np.clip(np.rint(xs).astype(int), 0, w - 1)
    iy = np.clip(np.rint(ys).astype(int), 0, h - 1)
    keep = ~markers_px[iy, ix]
    if keep.sum() < CARRIER_MIN_SAMPLES:
        return None
    bgr = _sample(crop_bgr.astype(np.float32) / 255.0, xs[keep], ys[keep])
    return cv2.cvtColor(bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2Lab).reshape(-1, 3)


def _lens_rim(gray: np.ndarray, c: Candidate, o: Candidate) -> float | None:
    """Share of c's rim that shows where it runs inside o's disc (None: no overlap)."""
    xs, ys = c.x + RIM_R_IN * _COS, c.y + RIM_R_IN * _SIN
    inside = (xs - o.x) ** 2 + (ys - o.y) ** 2 < RIM_R_IN ** 2
    if not inside.any():
        return None
    steps = _rim_steps(gray, np.array([c.x], np.float32), np.array([c.y], np.float32))[0]
    return float((steps[inside] > RIM_MIN_STEP).mean())


def _on_top(gray: np.ndarray, o: Candidate, c: Candidate) -> bool:
    """Is o drawn over c? The dot on top keeps its rim where the two discs
    overlap; the one below loses it there. Ties go to the fuller rim."""
    so, sc = _lens_rim(gray, o, c), _lens_rim(gray, c, o)
    if so is None or sc is None or so == sc:
        return o.frac > c.frac
    return so > sc


def detect(crop_bgr: np.ndarray, palette) -> list[Dot]:
    """Team dots and markers of one radar crop. `palette` is a `palette.Palette`."""
    selected, ball = markers(crop_bgr)
    cands = candidates(crop_bgr, RIM_WEAK_FRAC)
    # Strong candidates first; weak ones by rim score after them.
    cands.sort(key=lambda c: (c.frac < RIM_MIN_FRAC, -c.contrast))
    dots: list[Dot] = []
    count = {t: 0 for t in TEAMS}
    if selected is not None:
        count[palette.ring_team or "a"] += 1
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    markers_px = _marker_pixels(hsv)
    for c in cands:
        if ball is not None and _near(c, ball.x, ball.y, BALL_EXCLUDE):
            continue
        if c.frac < RIM_MIN_FRAC and c.contrast < WEAK_MIN_CONTRAST:
            continue
        if selected is not None and _near(c, selected.x, selected.y, SELECTED_RADIUS):
            continue
        # A dot with a fuller rim overlapping this one is drawn on top of it.
        covers = [(o.x, o.y, COVER_R) for o in cands
                  if o is not c and _near(o, c.x, c.y, 2 * COVER_R) and _on_top(gray, o, c)]
        fill = _visible_fill(crop_bgr, c, covers, markers_px)
        team = palette.classify(fill) if fill is not None else None
        if team is None:
            continue
        if c.frac < RIM_MIN_FRAC:
            # A real weak dot is weak because something touches it.
            near = [m for m in (selected, ball) if m is not None] + dots
            if count[team] >= PLAYERS_PER_TEAM or not any(_near(o, c.x, c.y, CROWD_R) for o in near):
                continue
        count[team] += 1
        dots.append(Dot(team, c.x, c.y, c.frac))
    if selected is not None:
        # The ring stands in for the rim of the controlled player's dot, which
        # can also hide under the ball marker: the ring centre is that player,
        # of the team the ring belongs to for the whole match.
        dots += [Dot(palette.ring_team or "a", selected.x, selected.y), selected]
    if ball is not None:
        team = _carrier(crop_bgr, ball, palette, markers_px, dots, count)
        if team is not None:
            dots.append(Dot(team, ball.x, ball.y, CARRIER_SCORE))
        dots.append(ball)
    return dots


CARRIER_PANEL_DIST = 40.0   # Lab: the colour in the marker's gap must be this far from the panel
CARRIER_ALL_ROUND = 0.9     # share of the gap samples that must show it
CARRIER_AGREE = 0.75        # share of the gap samples whose nearest colour is that team's
CARRIER_CLEAR_R = 6.0       # px: no carrier when a dot or the ring is this close to the ball
CARRIER_SCORE = 0.5


def _carrier(crop_bgr, ball: Dot, palette, markers_px, dots: list[Dot], count) -> str | None:
    """Team of the player under the ball marker, whose dot the marker hides.

    Only when no dot (or the selection ring) is near the ball: a dot 3-4 px
    off the ball puts its light rim across the gap, which reads as a white
    kit. Then the gap must show one colour all round (a dot centred under
    the ball), away from the panel, and that colour must be a team's. Dark
    kits look like the panel, so their carrier is missed (tracking keeps him
    where he was last seen).
    """
    if any(_near(d, ball.x, ball.y, CARRIER_CLEAR_R) for d in dots):
        return None
    samples = carrier_fill(crop_bgr, ball, markers_px)
    if samples is None:
        return None
    panel = panel_lab(crop_bgr)
    # A dot right under the ball fills the whole gap; a neighbour's edge only one side.
    far = np.linalg.norm(samples - panel, axis=1) >= CARRIER_PANEL_DIST
    if far.mean() < CARRIER_ALL_ROUND:
        return None
    fill = np.median(samples[far], axis=0)
    d_panel = float(np.linalg.norm(fill - panel))
    dist = {t: float(np.linalg.norm(fill - np.asarray(c))) for t, c in palette.centres.items()}
    team = min(dist, key=dist.get)
    if dist[team] >= d_panel or count[team] >= PLAYERS_PER_TEAM:
        return None
    # Each sample's nearest colour (teams or panel): a rim or a second dot in the gap disagrees.
    refs = np.array([*palette.centres.values(), panel])
    nearest = np.argmin(np.linalg.norm(samples[:, None] - refs[None], axis=2), axis=1)
    if (nearest == list(palette.centres).index(team)).mean() < CARRIER_AGREE:
        return None
    return team


def to_metres(x: float, y: float) -> tuple[float, float]:
    x0, y0, x1, y1 = PITCH
    return ((x - x0) / (x1 - x0) * PITCH_M[0], (y - y0) / (y1 - y0) * PITCH_M[1])


# --- drawing -----------------------------------------------------------------

COLORS = {"a": (255, 255, 0), "b": (255, 0, 255), "ball": (0, 255, 255),
          "selected": (255, 255, 255)}
RADII = {"ball": 3, "selected": 7}


def draw(crop_bgr: np.ndarray, dots: list[Dot], scale: int = 4) -> np.ndarray:
    """Upscaled crop with detections drawn, for visual checks."""
    img = cv2.resize(crop_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    for d in dots:
        c = (int((d.x + 0.5) * scale), int((d.y + 0.5) * scale))
        r = int(RADII.get(d.kind, 4.5) * scale)
        cv2.circle(img, c, r, (0, 0, 0), 3)
        cv2.circle(img, c, r, COLORS[d.kind], 1)
    return img
