"""efb-radar: extract per-frame radar positions from a recording."""

import argparse
import collections
import sys
from pathlib import Path

import cv2
import pandas as pd

from . import palette as pal
from . import radar
from .video import probe_fps, read_frames


def extract(args: argparse.Namespace) -> None:
    fps = probe_fps(args.video)
    palette = pal.for_video(args.video, refresh=args.recalibrate)
    print("palette:", palette.centres)
    writer = None
    if args.debug_video:
        crop = radar.RADAR_CROP
        writer = cv2.VideoWriter(args.debug_video, cv2.VideoWriter.fourcc(*"mp4v"),
                                 fps / args.every, (crop.w * 4, crop.h * 4))
    rows = []
    counts: collections.Counter[tuple[int, int]] = collections.Counter()
    sampled = visible = 0
    first = round(args.start * fps)
    frames = read_frames(args.video, radar.RADAR_CROP, args.start, args.duration, args.every)
    for i, img in enumerate(frames):
        sampled += 1
        frame = first + i * args.every
        if not radar.radar_visible(img):
            if writer is not None:
                writer.write(radar.draw(img, []))
            continue
        dots = radar.detect(img, palette)
        if writer is not None:
            writer.write(radar.draw(img, dots))
        visible += 1
        counts[(sum(d.kind == "a" for d in dots), sum(d.kind == "b" for d in dots))] += 1
        for d in dots:
            xm, ym = radar.to_metres(d.x, d.y)
            rows.append((frame, frame / fps, d.kind, d.x, d.y, xm, ym, d.score))
    if writer is not None:
        writer.release()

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
