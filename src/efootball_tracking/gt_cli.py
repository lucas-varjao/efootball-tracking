"""efb-gt: build and use the radar ground truth."""

import argparse
import itertools
import random
import sys
from pathlib import Path

import cv2
import pandas as pd

from . import groundtruth as gt
from . import palette as pal
from . import radar
from .video import probe_fps, read_frames


def _segments(frames: list[int]) -> list[tuple[int, int]]:
    segs, start = [], frames[0]
    for a, b in itertools.pairwise(frames):
        if b != a + 1:
            segs.append((start, a))
            start = b
    segs.append((start, frames[-1]))
    return segs


def pick_frames(positions: pd.DataFrame, total: int, fps: float, args, rng) -> dict[int, str]:
    """Frames to label, each with the reason it was picked."""
    teams = positions[positions.kind.isin(gt.TEAMS)]
    counts = teams.pivot_table(index="frame", columns="kind", values="x_px", aggfunc="count")
    counts = counts.reindex(columns=list(gt.TEAMS)).fillna(0)
    visible = sorted(int(f) for f in positions.frame.unique())
    vis_set = set(visible)
    picks: dict[int, str] = {}

    def add(frames, n, reason):
        pool = [f for f in frames if f not in picks]
        for f in rng.sample(pool, min(n, len(pool))):
            picks[f] = reason

    add(visible, args.uniform, "uniform")
    odd = counts[(counts[gt.TEAMS[0]] != gt.PLAYERS_PER_TEAM)
                 | (counts[gt.TEAMS[1]] != gt.PLAYERS_PER_TEAM)]
    add([int(f) for f in odd.index], args.odd, "count!=11")
    add([f for f in range(total) if f not in vis_set], args.no_radar, "no radar")
    window = round(fps / 2)
    edges = [f for s, e in _segments(visible) for edge in (s, e)
             for f in range(edge - window, edge + window + 1) if 0 <= f < total]
    add(edges, args.edges, "radar edge")
    return picks


def cmd_sample(args) -> None:
    stem = Path(args.video).stem
    fps = probe_fps(args.video)
    positions = pd.read_parquet(args.positions)
    rng = random.Random(args.seed)
    picks = pick_frames(positions, gt.probe_frame_count(args.video), fps, args, rng)
    path = gt.label_path(stem)
    data = gt.load(stem) if path.exists() else {
        "video": args.video, "fps": fps,
        "teams": {"a": "? (colour, team; Lucas's if he plays)", "b": "?"}, "frames": []}
    have = {f["frame"] for f in data["frames"]}
    palette = pal.for_video(args.video)
    for frame, reason in sorted(picks.items()):
        if frame in have:
            continue
        img = gt.grab(args.video, fps, frame, stem)
        data["frames"].append({"frame": frame, "t": round(frame / fps, 3), "reason": reason,
                               **gt.pre_label(img, palette)})
    gt.save(stem, data)
    print(f"{len(data['frames'])} frames in {path} ({len(picks)} picked now)")


def cmd_render(args) -> None:
    data = gt.load(args.stem)
    want = set(args.frame or [])
    for f in data["frames"]:
        if want and f["frame"] not in want:
            continue
        if not want and f["reviewed"] and not args.all:
            continue
        img = gt.grab(data["video"], data["fps"], f["frame"], args.stem)
        out = gt.CACHE_DIR / args.stem / f"review_{f['frame']:06d}.png"
        cv2.imwrite(str(out), gt.render(img, f["dots"]))
        print(out, f["reason"], "radar" if f["radar"] else "no radar")


def cmd_zoom(args) -> None:
    data = gt.load(args.stem)
    offsets = [int(o) for o in args.offsets.split(",")]
    crops = [(f"{o:+d}", gt.grab(data["video"], data["fps"], args.frame + o, args.stem))
             for o in offsets]
    out = gt.CACHE_DIR / args.stem / f"zoom_{args.frame:06d}_{args.x}_{args.y}.png"
    cv2.imwrite(str(out), gt.zoom(crops, args.x, args.y, args.r))
    print(out)


def cmd_track(args) -> None:
    """Detections around (x, y) in FRAME-span .. FRAME+span: one zoomed tile per
    step with the detector's dots drawn, plus a text table. A dot hidden under
    another one in FRAME usually shows up separated a few frames away."""
    data = gt.load(args.stem)
    palette = pal.for_video(data["video"])
    first = max(args.frame - args.span, 0)
    count = (args.frame + args.span - first) // args.step + 1
    frames = read_frames(data["video"], radar.RADAR_CROP, first / data["fps"],
                         every=args.step, count=count)
    tiles = []
    for i, img in enumerate(frames):
        offset = first + i * args.step - args.frame
        dots = [d for d in radar.detect(img, palette)
                if abs(d.x - args.x) <= args.r and abs(d.y - args.y) <= args.r]
        print(f"{offset:+4d}: " + "  ".join(f"{d.kind}@{d.x:.1f},{d.y:.1f}" for d in dots))
        tiles.append(gt.zoom_dots(f"{offset:+d}", img, dots, args.x, args.y, args.r))
    out = gt.CACHE_DIR / args.stem / f"track_{args.frame:06d}_{args.x}_{args.y}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), gt.grid(tiles, columns=7))
    print(out)


def apply_corrections(data: dict, text: str) -> list[int]:
    """Apply a review in the reviewers' format; returns the frames touched.

    frame N: ok | frame N: then lines `drop i`, `move i -> x,y`, `occluded i`,
    `visible i`, `add <kind> x,y occluded=<bool>`, `hidden a=K b=K`,
    `radar true|false`, `kind i -> <kind>`, `note: ...`. Indices refer to the frame's dot list before any change.
    """
    frames = {f["frame"]: f for f in data["frames"]}
    touched: list[int] = []
    cur = None
    drops: set[int] = set()
    adds: list[dict] = []

    def flush():
        if cur is not None:
            cur["dots"] = [d for i, d in enumerate(cur["dots"]) if i not in drops] + adds
            cur["reviewed"] = True

    for raw in text.splitlines():
        line = raw.split("(")[0].strip() if not raw.strip().startswith("note:") else raw.strip()
        if not line:
            continue
        if line.startswith("frame "):
            flush()
            n = int(line.split()[1].rstrip(":"))
            cur, drops, adds = frames[n], set(), []
            touched.append(n)
            continue
        assert cur is not None, f"line outside a frame: {raw!r}"
        word, _, rest = line.partition(" ")
        dots = cur["dots"]
        if word == "drop":
            drops.add(int(rest))
        elif word == "move":
            i, xy = rest.split("->")
            x, y = (float(v) for v in xy.split(","))
            dots[int(i)].update(x=x, y=y)
        elif word == "kind":
            i, kind = rest.split("->")
            dots[int(i)]["kind"] = kind.strip()
        elif word in ("occluded", "visible"):
            dots[int(rest)]["occluded"] = word == "occluded"
        elif word == "add":
            kind, xy, occ = rest.split()
            x, y = (float(v) for v in xy.split(","))
            adds.append({"kind": kind, "x": x, "y": y, "occluded": occ.split("=")[1] == "true"})
        elif word == "radar":
            cur["radar"] = rest == "true"
            if cur["radar"]:
                cur.setdefault("hidden", {t: 0 for t in gt.TEAMS})
            else:
                cur.pop("hidden", None)
                drops.update(range(len(dots)))
        elif word == "hidden":
            cur["hidden"] = {k: int(v) for k, v in (p.split("=") for p in rest.split())}
        elif word == "note:":
            cur["notes"] = (cur["notes"] + " " + rest).strip()
        else:
            raise ValueError(f"unknown correction: {raw!r}")
    flush()
    return touched


def cmd_apply(args) -> None:
    data = gt.load(args.stem)
    touched = apply_corrections(data, Path(args.corrections).read_text())
    gt.save(args.stem, data)
    print(f"applied to {len(touched)} frames")


def cmd_check(args) -> None:
    problems = gt.check(gt.load(args.stem))
    print("\n".join(problems) or "ok")
    sys.exit(1 if problems else 0)


def cmd_eval(args) -> None:
    stems = args.stem or sorted(p.stem for p in gt.GT_DIR.glob("*.json"))
    total = []
    for stem in stems:
        results = gt.evaluate(stem, reviewed_only=not args.unreviewed)
        total += results
        print(f"== {stem}: {gt.summarize(results)}")
        for r in results:
            if not r.radar_ok or r.fp or r.fn_visible or (args.verbose and r.fn_occluded):
                print(f"  frame {r.frame}: radar_ok={r.radar_ok} fp={r.fp} "
                      f"missed={r.fn_visible} occluded_missed={r.fn_occluded}")
    if len(stems) > 1:
        print(f"== total: {gt.summarize(total)}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="efb-gt", description=__doc__)
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("sample", help="pick frames and pre-label them with the detector")
    s.add_argument("video")
    s.add_argument("--positions", required=True, help="Parquet from efb-radar extract")
    s.add_argument("--uniform", type=int, default=12)
    s.add_argument("--odd", type=int, default=10, help="frames where a team count is not 11")
    s.add_argument("--no-radar", type=int, default=4)
    s.add_argument("--edges", type=int, default=4, help="frames near the radar appearing/leaving")
    s.add_argument("--seed", type=int, default=1)
    s.set_defaults(func=cmd_sample)

    r = sub.add_parser("render", help="review images (unreviewed frames by default)")
    r.add_argument("stem")
    r.add_argument("--frame", type=int, action="append")
    r.add_argument("--all", action="store_true")
    r.set_defaults(func=cmd_render)

    z = sub.add_parser("zoom", help="close-up of a region in a frame and its neighbours")
    z.add_argument("stem")
    z.add_argument("frame", type=int)
    z.add_argument("x", type=int)
    z.add_argument("y", type=int)
    z.add_argument("--r", type=int, default=16, help="half-size of the region, px")
    z.add_argument("--offsets", default="-30,-10,0,10,30", help="frames relative to FRAME")
    z.set_defaults(func=cmd_zoom)

    t = sub.add_parser("track", help="detector on one region over neighbouring frames "
                       "(separates stacked dots)")
    t.add_argument("stem")
    t.add_argument("frame", type=int)
    t.add_argument("x", type=int)
    t.add_argument("y", type=int)
    t.add_argument("--r", type=int, default=16, help="half-size of the region, px")
    t.add_argument("--span", type=int, default=30, help="frames before and after FRAME")
    t.add_argument("--step", type=int, default=5, help="frames between tiles")
    t.set_defaults(func=cmd_track)

    a = sub.add_parser("apply", help="apply a review (corrections file) and mark frames reviewed")
    a.add_argument("stem")
    a.add_argument("corrections")
    a.set_defaults(func=cmd_apply)

    c = sub.add_parser("check", help="label consistency (each team adds up to 11)")
    c.add_argument("stem")
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("eval", help="detector against the labels")
    e.add_argument("stem", nargs="*")
    e.add_argument("--unreviewed", action="store_true", help="include unreviewed frames")
    e.add_argument("-v", "--verbose", action="store_true")
    e.set_defaults(func=cmd_eval)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
