"""Player and ball detection on the eFootball HUD radar (minimap).

The radar is a translucent panel at the bottom centre of the screen. Players
are opaque discs with a white rim, cyan for one team and magenta for the
other; the ball is a yellow dot inside a dashed yellow ring. All geometry
below is for a 1920x1080 capture.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from .video import Crop

# Region read from each frame; a few pixels of margin around the panel.
RADAR_CROP = Crop(x=815, y=860, w=290, h=180)
# Radar panel inside the crop (x0, y0, x1, y1): detections outside are ignored,
# the 3D scene shows at full brightness there.
PANEL = (10, 10, 280, 172)
# Pitch touchlines/goal lines inside the crop, in pixels (x0, y0, x1, y1).
PITCH = (13.0, 13.0, 276.5, 168.0)
PITCH_M = (105.0, 68.0)

# OpenCV HSV ranges (H 0-179). Measured on the 2026-12-05 recording.
TEAM_HSV = {
    "cyan": [((95, 110, 120), (106, 255, 255))],
    "magenta": [((158, 110, 100), (179, 255, 255)), ((0, 110, 100), (6, 255, 255))],
}
# Ring around the player Lucas controls: a lighter, greener cyan than the dots.
SELECTED_HSV = [((85, 170, 190), (94, 255, 255))]
BALL_HSV = [((18, 140, 150), (34, 255, 255))]

MIN_DOT_AREA = 6       # px; smaller blobs are rim fragments or noise
PEAK_MIN_DIST = 2.5    # px from the blob edge for a disc centre (fill radius ~3.5)
PEAK_MIN_SEP = 6       # px between two disc centres in one blob
MERGE_DIST = 4         # px; same-team detections closer than this are one disc
# Every dot has a white rim; the 3D scene seen through the panel does not.
RIM_RADII = (4.0, 5.5)
RIM_MIN_WHITE = 0.12   # real dots 0.5-0.7 (occluded ~0.2), scene blobs ~0
SELECTED_RADIUS = 4.5  # px; cyan blobs this close to the ring centre are its dot
SELECTED_RING_RADIUS = 5.5  # px, measured on labelled frames (ring spans ~4-6.5)


@dataclass(frozen=True)
class Dot:
    kind: str          # "cyan", "magenta", "ball" or "selected"
    x: float           # crop pixels
    y: float
    area: int
    merged: int = 1    # >1 when a blob was split into several dots


def _mask(hsv: np.ndarray, ranges) -> np.ndarray:
    m = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in ranges:
        m |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    x0, y0, x1, y1 = PANEL
    outside = np.ones_like(m, bool)
    outside[y0:y1, x0:x1] = False
    m[outside] = 0
    return m


def _peaks(component: np.ndarray) -> list[tuple[int, int]]:
    """Disc centres in one blob: maxima of the distance to the blob edge.

    A thick blob holds one peak per disc; thin shapes (the selected-player
    ring, a crescent left by an occluding dot) hold none.
    """
    dt = cv2.distanceTransform(component, cv2.DIST_L2, 3)
    local_max = (dt == cv2.dilate(dt, np.ones((5, 5), np.uint8))) & (dt >= PEAK_MIN_DIST)
    ys, xs = np.nonzero(local_max)
    order = np.argsort(-dt[ys, xs])
    kept: list[tuple[int, int]] = []
    for x, y in zip(xs[order], ys[order]):
        if all((x - kx) ** 2 + (y - ky) ** 2 >= PEAK_MIN_SEP ** 2 for kx, ky in kept):
            kept.append((int(x), int(y)))
    return kept


def _team_dots(hsv: np.ndarray, kind: str) -> list[Dot]:
    m = _mask(hsv, TEAM_HSV[kind])
    n, labels, stats, cents = cv2.connectedComponentsWithStats(m, connectivity=8)
    dots: list[Dot] = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < MIN_DOT_AREA:
            continue
        x, y, w, h = stats[i, :4]
        comp = (labels[y:y + h, x:x + w] == i).astype(np.uint8)
        peaks = _peaks(comp)
        if len(peaks) <= 1:
            dots.append(Dot(kind, float(cents[i][0]), float(cents[i][1]), area))
            continue
        # Several discs touching: assign each pixel to the nearest peak.
        ys, xs = np.nonzero(comp)
        p = np.array(peaks, np.float32)
        nearest = np.argmin((xs[:, None] - p[:, 0]) ** 2 + (ys[:, None] - p[:, 1]) ** 2, axis=1)
        for j in range(len(peaks)):
            sel = nearest == j
            dots.append(Dot(kind, float(x + xs[sel].mean()), float(y + ys[sel].mean()),
                            int(sel.sum()), len(peaks)))
    return _merge_close(dots)


def _merge_close(dots: list[Dot]) -> list[Dot]:
    """Fold detections of the same disc (a ring and the dot it surrounds)."""
    out: list[Dot] = []
    for d in sorted(dots, key=lambda d: -d.area):
        for j, o in enumerate(out):
            if (d.x - o.x) ** 2 + (d.y - o.y) ** 2 < MERGE_DIST ** 2:
                a = o.area + d.area
                out[j] = Dot(o.kind, (o.x * o.area + d.x * d.area) / a,
                             (o.y * o.area + d.y * d.area) / a, a, o.merged)
                break
        else:
            out.append(d)
    return out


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
    return Dot(kind, cx, cy, len(xs))


def _fit_centre(xs, ys, cx, cy, radius, search=4.0, step=0.25, tol=1.25):
    """Centre near (cx, cy) with the most ring pixels at `radius` from it."""
    offs = np.arange(-search, search + step / 2, step)
    gx, gy = np.meshgrid(cx + offs, cy + offs)
    d = np.hypot(xs[None, None, :] - gx[..., None], ys[None, None, :] - gy[..., None])
    score = (np.abs(d - radius) <= tol).sum(axis=2).astype(float)
    score -= 1e-3 * np.hypot(gx - cx, gy - cy)  # ties: stay near the centroid
    iy, ix = np.unravel_index(np.argmax(score), score.shape)
    return float(gx[iy, ix]), float(gy[iy, ix])


_dist = np.hypot(*np.mgrid[-6:7, -6:7])
_RIM_DY, _RIM_DX = np.nonzero((_dist >= RIM_RADII[0]) & (_dist <= RIM_RADII[1]))
_RIM_DY, _RIM_DX = _RIM_DY - 6, _RIM_DX - 6


def _rim_white(hsv: np.ndarray, x: float, y: float) -> float:
    """Fraction of the annulus around (x, y) that is white, like a dot's rim."""
    h, w = hsv.shape[:2]
    ys, xs = _RIM_DY + round(y), _RIM_DX + round(x)
    ok = (ys >= 0) & (ys < h) & (xs >= 0) & (xs < w)
    px = hsv[ys[ok], xs[ok]]
    return float(((px[:, 1] < 90) & (px[:, 2] > 170)).mean()) if len(px) else 0.0


def detect(crop_bgr: np.ndarray) -> list[Dot]:
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    dots = [d for kind in TEAM_HSV for d in _team_dots(hsv, kind)
            if _rim_white(hsv, d.x, d.y) >= RIM_MIN_WHITE]
    selected = _ring(hsv, SELECTED_HSV, "selected", SELECTED_RING_RADIUS)
    if selected is not None:
        # The ring replaces the rim of the controlled player's dot, and the dot
        # can hide under the ball marker: the ring centre is the player.
        dots = [d for d in dots if d.kind != "cyan" or
                (d.x - selected.x) ** 2 + (d.y - selected.y) ** 2 >= SELECTED_RADIUS ** 2]
        dots += [Dot("cyan", selected.x, selected.y, 0), selected]
    ball = _ring(hsv, BALL_HSV, "ball")
    if ball is not None:
        dots.append(ball)
    return dots


def to_metres(x: float, y: float) -> tuple[float, float]:
    x0, y0, x1, y1 = PITCH
    return ((x - x0) / (x1 - x0) * PITCH_M[0], (y - y0) / (y1 - y0) * PITCH_M[1])


def radar_visible(crop_bgr: np.ndarray, dots: list[Dot]) -> bool:
    """Heuristic: enough player dots on a mostly green panel."""
    players = sum(d.kind in TEAM_HSV for d in dots)
    if players < 14:
        return False
    x0, y0, x1, y1 = PANEL
    hsv = cv2.cvtColor(crop_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, np.array((35, 60, 30), np.uint8), np.array((60, 255, 200), np.uint8))
    return bool(green.mean() / 255 > 0.6)


COLORS = {"cyan": (255, 255, 0), "magenta": (255, 0, 255), "ball": (0, 255, 255),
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
        if d.merged > 1:
            cv2.putText(img, str(d.merged), (c[0] + r, c[1] - r),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return img
