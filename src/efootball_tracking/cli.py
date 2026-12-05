"""efb-radar: extract per-frame radar positions from a recording."""

import argparse
import collections
import sys
from pathlib import Path

import cv2
import pandas as pd

from . import radar
from .video import probe_fps, read_frames


def extract(args: argparse.Namespace) -> None:
    fps = probe_fps(args.video)
    writer = None
    if args.debug_video:
        crop = radar.RADAR_CROP
        writer = cv2.VideoWriter(args.debug_video, cv2.VideoWriter.fourcc(*"mp4v"),
                                 fps / args.every, (crop.w * 4, crop.h * 4))
    rows = []
    counts: collections.Counter[tuple[int, int]] = collections.Counter()
    frames = visible = 0
    first = round(args.start * fps)
    for i, img in enumerate(read_frames(args.video, radar.RADAR_CROP, args.start, args.duration)):
        frames += 1
        if i % args.every:
            continue
        frame = first + i
        dots = radar.detect(img)
        ok = radar.radar_visible(img, dots)
        if writer is not None:
            writer.write(radar.draw(img, dots if ok else []))
        if not ok:
            continue
        visible += 1
        counts[(sum(d.kind == "cyan" for d in dots), sum(d.kind == "magenta" for d in dots))] += 1
        for d in dots:
            xm, ym = radar.to_metres(d.x, d.y)
            rows.append((frame, frame / fps, d.kind, d.x, d.y, xm, ym, d.area, d.merged))
    if writer is not None:
        writer.release()

    df = pd.DataFrame(rows, columns=["frame", "t", "kind", "x_px", "y_px", "x_m", "y_m",
                                     "area", "merged"])
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)

    sampled = (frames + args.every - 1) // args.every
    print(f"frames read {frames}, sampled {sampled}, radar visible {visible}")
    print("(cyan, magenta) dots per visible frame:")
    for (c, m), n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {c:2d} {m:2d}  {n:6d}  {n / max(visible, 1):6.1%}")
    print(f"rows {len(df)} -> {out}")


def snap(args: argparse.Namespace) -> None:
    img = next(read_frames(args.video, radar.RADAR_CROP, args.at, 1 / 60))
    dots = radar.detect(img)
    cv2.imwrite(args.output, radar.draw(img, dots))
    for d in dots:
        print(d)
    print("visible:", radar.radar_visible(img, dots),
          "cyan:", sum(d.kind == "cyan" for d in dots),
          "magenta:", sum(d.kind == "magenta" for d in dots),
          "ball:", sum(d.kind == "ball" for d in dots))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="efb-radar", description=__doc__)
    sub = p.add_subparsers(required=True)

    e = sub.add_parser("extract", help="positions of every radar dot, per frame, to Parquet")
    e.add_argument("video")
    e.add_argument("-o", "--output", required=True)
    e.add_argument("--start", type=float, default=0.0, help="seconds")
    e.add_argument("--duration", type=float, default=None, help="seconds")
    e.add_argument("--every", type=int, default=1, help="process one frame in N")
    e.add_argument("--debug-video", help="write an upscaled radar video with detections")
    e.set_defaults(func=extract)

    s = sub.add_parser("snap", help="detections on one frame, drawn to a PNG")
    s.add_argument("video")
    s.add_argument("--at", type=float, required=True, help="seconds")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(func=snap)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
