"""efb-match: from radar positions to the match report in data/efb.sqlite."""

import argparse
import json
import sys
import time
from contextlib import closing
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from . import gamestats, lineup, radar, recordings, report, store, track
from .video import probe_fps, read_frames


def _paths(rec_id: str) -> dict[str, Path]:
    return {"video": Path(f"data/raw/{rec_id}.mp4"),
            "positions": Path(f"data/positions/{rec_id}.parquet"),
            "tracks": Path(f"data/tracks/{rec_id}.parquet"),
            "ball": Path(f"data/tracks/{rec_id}.ball.parquet")}


def build(args: argparse.Namespace) -> None:
    p = _paths(args.id)
    rec = recordings.load(args.id)
    fps = probe_fps(str(p["video"])) if p["video"].exists() else 60.0
    t0 = time.monotonic()
    positions = pd.read_parquet(args.positions or p["positions"])
    tr = track.track(positions, fps)
    p["tracks"].parent.mkdir(parents=True, exist_ok=True)
    tr.players.to_parquet(p["tracks"], index=False)
    tr.ball.to_parquet(p["ball"], index=False)
    t1 = time.monotonic()
    rep = report.build(tr, fps)
    rep.quality["tracking_s"] = t1 - t0
    rep.quality["analysis_s"] = time.monotonic() - t1
    duration = float(positions["t"].max() - positions["t"].min()) if len(positions) else 0.0
    screens = []
    if not args.no_game_stats and p["video"].exists():
        t2 = time.monotonic()
        screens = gamestats.for_video(str(p["video"]), refresh=args.refresh_game_stats)
        rep.quality["game_stats_s"] = time.monotonic() - t2
        rep.quality.update(_possession_check(rec, rep, screens))
    det = None
    if not args.no_lineups and p["video"].exists():
        t3 = time.monotonic()
        kickoff = _kickoff(positions, fps)
        det = _lineups(rec, rep, screens, p["video"], Path(args.media), args.refresh_lineups, kickoff)
        rep.quality["lineups_s"] = time.monotonic() - t3
    with closing(store.connect(Path(args.db))) as con:
        store.save(con, rec, rep, duration, screens, det)
    for s in screens:
        print(f"game {s.moment} screen at {s.t:.0f}s: {s.home_goals}-{s.away_goals},",
              f"possession {s.value(gamestats.POSSESSION)}, {len(s.stats)} stats, coaches {s.coaches}")
    for t in (det.teams.values() if det else ()):
        print(f"lineup {t.team}: {t.coach} · {t.style} · {t.formations} · {len(t.cards)} cards,",
              f"{sum(c.role is not None for c in t.cards)} matched to roles")
    if det and det.slots:
        print("instructions:", ", ".join(f"{s.slot}={s.instruction}" + (f" ({s.player})" if s.player else "")
                                         for s in det.slots))
    for c in (det.changes if det else ()):
        print(f"change at {c.t:.0f}s: team {c.team} {c.what} -> {c.value}")
    print(json.dumps({k: round(v, 3) for k, v in rep.quality.items()}, indent=1))
    print("half 2 starts at", rep.half2_start_s)
    names = {k: f"{t.code} ({t.side})" for k, t in rec.teams.items()}
    print(rep.possession.to_string(index=False))
    f = rep.phases[["team", "half", "phase", "label", "seconds", "line_height", "length", "width", "area"]]
    print(f.assign(team=f["team"].map(names)).round(1).to_string(index=False))
    print("->", args.db)


def _possession_check(rec: recordings.Recording, rep: report.Report,
                      screens: list[gamestats.Screen]) -> dict[str, float]:
    """Estimated minus game possession of team "a", in points: half-time screen
    vs half 1, full-time screen vs the whole match."""
    out = {}
    home_is_a = rec.teams["a"].side == "home"
    for s in screens:
        game = s.value(gamestats.POSSESSION)
        half = 1 if s.moment == "half" else 0
        row = rep.possession[rep.possession["half"] == half]
        if game is None or row.empty or not (known := row["a_s"].iloc[0] + row["b_s"].iloc[0]):
            continue
        game_a = (game[0] if home_is_a else game[1]) / sum(game)
        out[f"possession_error_{s.moment}"] = 100 * (row["a_s"].iloc[0] / known - game_a)
    return out


def _kickoff(positions: pd.DataFrame, fps: float, span: float = 10.0) -> float | None:
    """First second from which the radar stays on screen most of the next `span`
    seconds (a menu can pass the radar test for a frame or two)."""
    t = np.sort(positions["frame"].unique()) / fps
    if not len(t):
        return None
    later = np.searchsorted(t, t + span)
    ok = np.flatnonzero(later - np.arange(len(t)) >= 0.5 * span * fps)
    return float(t[ok[0]]) if len(ok) else float(t[0])


def _lineups(rec: recordings.Recording, rep: report.Report, screens: list[gamestats.Screen],
             video: Path, media: Path, refresh: bool, kickoff: float | None) -> lineup.Detected:
    """Lineup screens -> cards (with crops and report roles), coaches, instructions."""
    det = lineup.detect(lineup.read(str(video), refresh=refresh), kickoff)
    lineup.save_images(str(video), det, media, rec.id)
    # Coaches' names also sit under the stats table (home, away).
    coaches = next((s.coaches for s in screens if len(s.coaches) == 2), [])
    for k, tm in rec.teams.items():
        if coaches:
            t = det.teams.setdefault(k, lineup.TeamLineup(k))
            t.coach = t.coach or coaches[0 if tm.side == "home" else 1]
    for k, t in det.teams.items():
        r = rep.roles[(rep.roles["team"] == k) & (rep.roles["half"] == 0)
                      & (rep.roles["phase"] == lineup.LAYOUT_PHASE[t.tab])]
        for i, role in lineup.match_roles(t.cards, {int(x.role): (x.x, x.y) for x in r.itertuples()}).items():
            t.cards[i].role = role
    return det


def render(args: argparse.Namespace) -> None:
    """Tracks drawn over the radar: slot number, filled when seen, hollow when filled in."""
    p = _paths(args.id)
    fps = probe_fps(str(p["video"]))
    tracks = pd.read_parquet(p["tracks"]).set_index("frame").sort_index()
    ball = pd.read_parquet(p["ball"]).set_index("frame")
    scale = 4
    crop = radar.RADAR_CROP
    out = cv2.VideoWriter(args.output, cv2.VideoWriter.fourcc(*"mp4v"), fps,
                          (crop.w * scale, crop.h * scale))
    first = round(args.start * fps)
    x0, y0, x1, y1 = radar.PITCH
    sx, sy = (x1 - x0) / radar.PITCH_M[0], (y1 - y0) / radar.PITCH_M[1]

    def px(x, y):
        return (int(((x0 + x * sx) + 0.5) * scale), int(((y0 + y * sy) + 0.5) * scale))

    colours = {"a": (255, 255, 0), "b": (255, 0, 255)}
    for i, img in enumerate(read_frames(str(p["video"]), crop, args.start, args.duration)):
        frame = first + i
        big = cv2.resize(img, (crop.w * scale, crop.h * scale), interpolation=cv2.INTER_NEAREST)
        if frame in tracks.index:
            for r in tracks.loc[[frame]].itertuples():
                c = px(r.x, r.y)
                cv2.circle(big, c, 14, colours[r.team], -1 if r.observed else 2)
                cv2.putText(big, str(r.slot), (c[0] - 8, c[1] + 6), cv2.FONT_HERSHEY_SIMPLEX,
                            0.5, (0, 0, 0) if r.observed else colours[r.team], 1)
        if frame in ball.index and not np.isnan(ball.at[frame, "x"]):
            cv2.circle(big, px(ball.at[frame, "x"], ball.at[frame, "y"]), 8, (0, 215, 255),
                       -1 if ball.at[frame, "observed"] else 2)
        cv2.putText(big, f"{frame / fps:7.2f}s", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (255, 255, 255), 2)
        out.write(big)
    out.release()
    print("->", args.output)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="efb-match", description=__doc__)
    sub = ap.add_subparsers(required=True)

    b = sub.add_parser("build", help="track, analyse and store one recording")
    b.add_argument("id", help="recording id (recordings.toml)")
    b.add_argument("--positions", help="default data/positions/<id>.parquet")
    b.add_argument("--db", default=str(store.DB))
    b.add_argument("--no-game-stats", action="store_true",
                   help="skip reading the game's stats screens (OCR, ~45 s, cached)")
    b.add_argument("--refresh-game-stats", action="store_true", help="read them again")
    b.add_argument("--no-lineups", action="store_true",
                   help="skip reading the lineup / instructions screens (OCR, cached)")
    b.add_argument("--refresh-lineups", action="store_true", help="read them again")
    b.add_argument("--media", default="data/media", help="card and coach images go here")
    b.set_defaults(func=build)

    r = sub.add_parser("render", help="debug video of the tracks over the radar")
    r.add_argument("id")
    r.add_argument("--start", type=float, default=0.0)
    r.add_argument("--duration", type=float, default=20.0)
    r.add_argument("-o", "--output", required=True)
    r.set_defaults(func=render)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
