"""Hand-checked radar labels (ground truth) and detector evaluation.

One JSON file per recording in `groundtruth/radar/`. Each labelled frame lists
every player dot with at least part of it visible, plus how many dots of each
team are fully hidden, so each team always adds up to 11. Frames without the
radar on screen are labelled `"radar": false`.

Teams are "a" and "b"; the file's `teams` entry says which is which. The
detector's "a" is Lucas's team when the selection ring is on screen, otherwise
arbitrary, so evaluation picks the a/b mapping that fits each recording best.
"""

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import palette as pal
from . import radar
from .video import read_frames

GT_DIR = Path("groundtruth/radar")
CACHE_DIR = Path("data/groundtruth")
TEAMS = radar.TEAMS
KINDS = TEAMS + ("ball", "selected")
PLAYERS_PER_TEAM = 11
MATCH_DIST = 3.0  # px: a detection this close to a label is the same dot


def label_path(stem: str) -> Path:
    return GT_DIR / f"{stem}.json"


def load(stem: str) -> dict:
    return json.loads(label_path(stem).read_text())


def save(stem: str, gt: dict) -> None:
    """Write with one dot per line, so hand edits and diffs stay small."""
    lines = ["{"] + [f"  {json.dumps(k)}: {json.dumps(v)}," for k, v in gt.items() if k != "frames"]
    lines.append('  "frames": [')
    frames = sorted(gt["frames"], key=lambda f: f["frame"])
    for i, f in enumerate(frames):
        head = {k: v for k, v in f.items() if k != "dots"}
        lines.append(f"    {json.dumps(head)[:-1]}, \"dots\": [")
        dots = f.get("dots", [])
        for j, d in enumerate(dots):
            lines.append(f"      {json.dumps(d)}{',' if j < len(dots) - 1 else ''}")
        lines.append(f"    ]}}{',' if i < len(frames) - 1 else ''}")
    lines += ["  ]", "}", ""]
    label_path(stem).parent.mkdir(parents=True, exist_ok=True)
    label_path(stem).write_text("\n".join(lines))


def grab(video: str, fps: float, frame: int, stem: str) -> np.ndarray:
    """Radar crop of one frame, cached as a lossless PNG."""
    path = CACHE_DIR / stem / f"{frame:06d}.png"
    if path.exists():
        return cv2.imread(str(path))
    img = next(read_frames(video, radar.RADAR_CROP, frame / fps, 1 / fps))
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)
    return img


def probe_frame_count(video: str) -> int:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=nb_frames", "-of", "csv=p=0", video],
        check=True, capture_output=True, text=True).stdout
    return int(out.strip())


def pre_label(img: np.ndarray, palette: pal.Palette) -> dict:
    """Detector output as a starting point for a frame's labels."""
    visible = radar.radar_visible(img)
    dots = radar.detect(img, palette) if visible else []
    entry: dict = {"radar": visible, "reviewed": False, "notes": ""}
    if not visible:
        entry["dots"] = []
        return entry
    entry["hidden"] = {t: 0 for t in TEAMS}
    entry["dots"] = [{"kind": d.kind, "x": round(d.x, 1), "y": round(d.y, 1), "occluded": False}
                     for d in dots]
    return entry


def check(gt: dict, reviewed_only: bool = True) -> list[str]:
    """Consistency problems in the labels (team totals, unknown kinds)."""
    problems = []
    for f in gt["frames"]:
        if reviewed_only and not f["reviewed"]:
            continue
        n = f["frame"]
        if any(d["kind"] not in KINDS for d in f["dots"]):
            problems.append(f"{n}: unknown kind")
        if not f["radar"]:
            if f["dots"]:
                problems.append(f"{n}: dots on a frame without radar")
            continue
        for t in TEAMS:
            total = sum(d["kind"] == t for d in f["dots"]) + f["hidden"][t]
            if total != PLAYERS_PER_TEAM:
                problems.append(f"{n}: {t} adds up to {total}")
        for k in ("ball", "selected"):
            if sum(d["kind"] == k for d in f["dots"]) > 1:
                problems.append(f"{n}: more than one {k}")
    return problems


# --- review images -----------------------------------------------------------

def render(img: np.ndarray, dots: list[dict], scale: int = 5) -> np.ndarray:
    """Enlarged crop with a 10 px grid and numbered labels, for review."""
    pad = 30
    big = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    out = cv2.copyMakeBorder(big, pad, 0, pad, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    h, w = img.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    for x in range(0, w, 10):
        X = pad + x * scale
        cv2.line(out, (X, pad), (X, out.shape[0]), (90, 90, 90), 1)
        cv2.putText(out, str(x), (X - 8, 20), font, 0.4, (200, 200, 200), 1)
    for y in range(0, h, 10):
        Y = pad + y * scale
        cv2.line(out, (pad, Y), (out.shape[1], Y), (90, 90, 90), 1)
        cv2.putText(out, str(y), (2, Y + 4), font, 0.4, (200, 200, 200), 1)
    for i, d in enumerate(dots):
        # Pixel (x, y) spans [x, x+1) in the enlarged image: its centre is x + 0.5.
        c = (pad + int((d["x"] + 0.5) * scale), pad + int((d["y"] + 0.5) * scale))
        r = int(radar.RADII.get(d["kind"], 4.5) * scale)
        color = radar.COLORS[d["kind"]]
        cv2.circle(out, c, r, (0, 0, 0), 3)
        cv2.circle(out, c, r, color, 1 if not d.get("occluded") else 2)
        cv2.drawMarker(out, c, color, cv2.MARKER_CROSS, 8, 1)
        if d["kind"] in TEAMS:
            cv2.putText(out, str(i), (c[0] + r - 4, c[1] - r + 2), font, 0.5, (0, 0, 0), 3)
            cv2.putText(out, str(i), (c[0] + r - 4, c[1] - r + 2), font, 0.5, (255, 255, 255), 1)
    return out


def zoom(crops: list[tuple[str, np.ndarray]], cx: int, cy: int, r: int = 16,
         scale: int = 12) -> np.ndarray:
    """Side-by-side close-ups of one region in several frames, 5 px grid."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    tiles = []
    for title, img in crops:
        h, w = img.shape[:2]
        x0, y0 = max(cx - r, 0), max(cy - r, 0)
        x1, y1 = min(cx + r, w), min(cy + r, h)
        big = cv2.resize(img[y0:y1, x0:x1], None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_NEAREST)
        for x in range(x0 - x0 % 5 + 5, x1, 5):
            X = (x - x0) * scale
            cv2.line(big, (X, 0), (X, big.shape[0]), (90, 90, 90), 1)
            cv2.putText(big, str(x), (X + 2, 12), font, 0.4, (255, 255, 255), 1)
        for y in range(y0 - y0 % 5 + 5, y1, 5):
            Y = (y - y0) * scale
            cv2.line(big, (0, Y), (big.shape[1], Y), (90, 90, 90), 1)
            cv2.putText(big, str(y), (2, Y - 2), font, 0.4, (255, 255, 255), 1)
        tile = cv2.copyMakeBorder(big, 24, 4, 4, 4, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        cv2.putText(tile, title, (6, 17), font, 0.5, (255, 255, 255), 1)
        tiles.append(tile)
    hmax = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, hmax - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    return np.hstack(tiles)


def zoom_dots(title: str, img: np.ndarray, dots, cx: int, cy: int, r: int = 16,
              scale: int = 12) -> np.ndarray:
    """One `zoom` tile with detector dots (radar.Dot) drawn: circle at the
    dot's disc, cross at its centre, kind and score as text."""
    tile = zoom([(title, img)], cx, cy, r, scale)
    x0, y0 = max(cx - r, 0), max(cy - r, 0)
    for d in dots:
        # zoom pads 4 px left and 24 px top; pixel x spans [x, x + 1).
        c = (4 + int((d.x - x0 + 0.5) * scale), 24 + int((d.y - y0 + 0.5) * scale))
        rad = int(radar.RADII.get(d.kind, 4.5) * scale)
        color = radar.COLORS[d.kind]
        cv2.circle(tile, c, rad, (0, 0, 0), 3)
        cv2.circle(tile, c, rad, color, 2)
        cv2.drawMarker(tile, c, color, cv2.MARKER_CROSS, 10, 2)
        label = d.kind if d.kind not in TEAMS else f"{d.kind} {d.score:.2f}"
        cv2.putText(tile, label, (c[0] - rad, max(c[1] - rad - 4, 40)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, color, 1)
    # The title last, on its own strip, so dot labels never hide it.
    cv2.rectangle(tile, (0, 0), (tile.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(tile, title, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return tile


def grid(tiles: list[np.ndarray], columns: int) -> np.ndarray:
    """Tiles of equal height in rows of `columns` (the last row padded)."""
    h = max(t.shape[0] for t in tiles)
    w = max(t.shape[1] for t in tiles)
    pad = [cv2.copyMakeBorder(t, 0, h - t.shape[0], 0, w - t.shape[1], cv2.BORDER_CONSTANT)
           for t in tiles]
    pad += [np.zeros_like(pad[0])] * (-len(pad) % columns)
    return np.vstack([np.hstack(pad[i:i + columns]) for i in range(0, len(pad), columns)])


# --- evaluation --------------------------------------------------------------

@dataclass
class FrameResult:
    frame: int
    radar_ok: bool
    fp: list[str] = field(default_factory=list)          # detections with no label
    fn_visible: list[str] = field(default_factory=list)  # visible labels not found
    fn_occluded: list[str] = field(default_factory=list)
    errors: list[float] = field(default_factory=list)    # px, matched team dots


def _match(labels: list[dict], preds: list[radar.Dot]) -> tuple[list, list, list[float]]:
    """Greedy nearest matching. Position errors only for unoccluded labels:
    an occluded dot's visible part is off its centre by design."""
    pairs = sorted(((np.hypot(l["x"] - p.x, l["y"] - p.y), i, j)
                    for i, l in enumerate(labels) for j, p in enumerate(preds)),
                   key=lambda t: t[0])
    used_l, used_p, errs = set(), set(), []
    for dist, i, j in pairs:
        if dist > MATCH_DIST or i in used_l or j in used_p:
            continue
        used_l.add(i)
        used_p.add(j)
        if not labels[i].get("occluded"):
            errs.append(float(dist))
    return ([l for i, l in enumerate(labels) if i not in used_l],
            [p for j, p in enumerate(preds) if j not in used_p], errs)


_SWAP = {"a": "b", "b": "a"}


def evaluate_frame(entry: dict, visible: bool, dots: list[radar.Dot],
                   swap: bool = False) -> FrameResult:
    """Compare one frame's detections with its labels (`swap`: detector a = label b)."""
    res = FrameResult(entry["frame"], visible == entry["radar"])
    if not (visible and entry["radar"]):
        return res
    if swap:
        dots = [radar.Dot(_SWAP.get(d.kind, d.kind), d.x, d.y, d.score) for d in dots]
    for kind in KINDS:
        labels = [d for d in entry["dots"] if d["kind"] == kind]
        preds = [d for d in dots if d.kind == kind]
        missed, extra, errs = _match(labels, preds)
        if kind in TEAMS:
            res.errors += errs
        res.fp += [f"{kind}@{p.x:.0f},{p.y:.0f}" for p in extra]
        for m in missed:
            bucket = res.fn_occluded if m.get("occluded") else res.fn_visible
            bucket.append(f"{kind}@{m['x']:.0f},{m['y']:.0f}")
    return res


def _cost(results: list[FrameResult]) -> int:
    return sum(len(r.fp) + len(r.fn_visible) for r in results)


def evaluate(stem: str, reviewed_only: bool = True) -> list[FrameResult]:
    """Detector against a recording's labels, with the a/b mapping that fits best."""
    gt = load(stem)
    palette = pal.for_video(gt["video"])
    runs = []
    for f in gt["frames"]:
        if not (f["reviewed"] or not reviewed_only):
            continue
        img = grab(gt["video"], gt["fps"], f["frame"], stem)
        visible = radar.radar_visible(img)
        runs.append((f, visible, radar.detect(img, palette) if visible else []))
    straight = [evaluate_frame(f, v, d) for f, v, d in runs]
    swapped = [evaluate_frame(f, v, d, swap=True) for f, v, d in runs]
    return swapped if _cost(swapped) < _cost(straight) else straight


def summarize(results: list[FrameResult]) -> dict:
    errs = [e for r in results for e in r.errors]
    return {
        "frames": len(results),
        "radar_wrong": sum(not r.radar_ok for r in results),
        "false_positives": sum(len(r.fp) for r in results),
        "missed_visible": sum(len(r.fn_visible) for r in results),
        "missed_occluded": sum(len(r.fn_occluded) for r in results),
        "matched": len(errs),
        "err_mean_px": round(float(np.mean(errs)), 2) if errs else None,
        "err_max_px": round(float(np.max(errs)), 2) if errs else None,
    }
