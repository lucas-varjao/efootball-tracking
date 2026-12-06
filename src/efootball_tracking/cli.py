"""efb-radar: extract per-frame radar positions from a recording."""

import argparse
import collections
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import pandas as pd

from . import palette as pal
from . import radar
from .video import probe_fps, probe_frames, read_frames

CHUNK_S = 60.0     # seconds of video per parallel job


@dataclass
class _Chunk:
    rows: list = field(default_factory=list)
    counts: collections.Counter = field(default_factory=collections.Counter)
    sampled: int = 0
    visible: int = 0


def _extract_chunk(video: str, palette, fps: float, first: int, n: int | None, every: int,
                   debug_video: str | None = None) -> _Chunk:
    """Frames first, first + every, ... (n of them, or to the end when None)."""
    out = _Chunk()
    writer = None
    if debug_video:
        crop = radar.RADAR_CROP
        writer = cv2.VideoWriter(debug_video, cv2.VideoWriter.fourcc(*"mp4v"),
                                 fps / every, (crop.w * 4, crop.h * 4))
    for i, img in enumerate(read_frames(video, radar.RADAR_CROP, first / fps, every=every, count=n)):
        out.sampled += 1
        frame = first + i * every
        if not radar.radar_visible(img):
            if writer is not None:
                writer.write(radar.draw(img, []))
            continue
        dots = radar.detect(img, palette)
        if writer is not None:
            writer.write(radar.draw(img, dots))
        out.visible += 1
        out.counts[(sum(d.kind == "a" for d in dots), sum(d.kind == "b" for d in dots))] += 1
        for d in dots:
            xm, ym = radar.to_metres(d.x, d.y)
            out.rows.append((frame, frame / fps, d.kind, d.x, d.y, xm, ym, d.score))
    if writer is not None:
        writer.release()
    return out


def extract(args: argparse.Namespace) -> None:
    fps = probe_fps(args.video)
    palette = pal.for_video(args.video, refresh=args.recalibrate)
    print("palette:", palette.centres)
    first = round(args.start * fps)
    end = probe_frames(args.video) if args.duration is None else first + round(args.duration * fps)
    if args.debug_video or args.jobs == 1:
        n = None if args.duration is None else -(-(end - first) // args.every)
        parts = [_extract_chunk(args.video, palette, fps, first, n, args.every, args.debug_video)]
    else:
        step = round(CHUNK_S * fps) // args.every * args.every
        starts = range(first, end, step)
        with ProcessPoolExecutor(args.jobs) as pool:
            jobs = [pool.submit(_extract_chunk, args.video, palette, fps, s,
                                -(-(min(s + step, end) - s) // args.every), args.every)
                    for s in starts]
            parts = [j.result() for j in jobs]
    rows = [r for p in parts for r in p.rows]
    counts = sum((p.counts for p in parts), collections.Counter())
    sampled, visible = sum(p.sampled for p in parts), sum(p.visible for p in parts)

    df = pd.DataFrame(rows, columns=["frame", "t", "kind", "x_px", "y_px", "x_m", "y_m", "score"])
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)

    print(f"frames sampled {sampled}, radar visible {visible}")
    print("(a, b) dots per visible frame:")
    for (a, b), n in sorted(counts.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {a:2d} {b:2d}  {n:6d}  {n / max(visible, 1):6.1%}")
    print(f"rows {len(df)} -> {out}")


def snap(args: argparse.Namespace) -> None:
    img = next(read_frames(args.video, radar.RADAR_CROP, args.at, 1 / 60))
    palette = pal.for_video(args.video)
    dots = radar.detect(img, palette)
    cv2.imwrite(args.output, radar.draw(img, dots))
    for d in dots:
        print(d)
    print("visible:", radar.radar_visible(img), f"(line score {radar.line_score(img):.1f})",
          "a:", sum(d.kind == "a" for d in dots), "b:", sum(d.kind == "b" for d in dots),
          "ball:", sum(d.kind == "ball" for d in dots))


def calibrate(args: argparse.Namespace) -> None:
    p = pal.for_video(args.video, refresh=True)
    print(p.centres, p.max_dist)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="efb-radar", description=__doc__)
    sub = p.add_subparsers(required=True)

    e = sub.add_parser("extract", help="positions of every radar dot, per frame, to Parquet")
    e.add_argument("video")
    e.add_argument("-o", "--output", required=True)
    e.add_argument("--start", type=float, default=0.0, help="seconds")
    e.add_argument("--duration", type=float, default=None, help="seconds")
    e.add_argument("--every", type=int, default=1, help="process one frame in N")
    e.add_argument("--recalibrate", action="store_true", help="relearn the team colours")
    e.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                   help="parallel processes, one per minute of video (default: half the CPUs)")
    e.add_argument("--debug-video", help="write an upscaled radar video with detections")
    e.set_defaults(func=extract)

    s = sub.add_parser("snap", help="detections on one frame, drawn to a PNG")
    s.add_argument("video")
    s.add_argument("--at", type=float, required=True, help="seconds")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(func=snap)

    c = sub.add_parser("calibrate", help="learn the team colours of a recording")
    c.add_argument("video")
    c.set_defaults(func=calibrate)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
