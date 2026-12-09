"""efb-match: from radar positions to the match report in data/efb.sqlite."""

import argparse
import json
import os
import sys
import time
from contextlib import closing
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from . import (
    cards,
    devdb,
    events_check,
    gamestats,
    hud,
    lineup,
    lineup_roles,
    lineup_video,
    meta,
    radar,
    recordings,
    report,
    shots,
    store,
    track,
)
from . import cli as radar_cli
from . import palette as pal
from .video import probe_fps, read_frames


def _paths(rec_id: str) -> dict[str, Path]:
    # The recordings can live on another disk than data/ (EFB_RAW_DIR, set by the dashboard's queue).
    raw = Path(os.environ.get("EFB_RAW_DIR", "data/raw"))
    return {"video": raw / f"{rec_id}.mp4",
            "positions": Path(f"data/positions/{rec_id}.parquet"),
            "tracks": Path(f"data/tracks/{rec_id}.parquet"),
            "ball": Path(f"data/tracks/{rec_id}.ball.parquet")}


NO_MATCH = 3          # exit status of `process` for a recording without a match
MIN_RADAR_S = 60.0    # less radar than this is menus or a clip, not a match


def stage(name: str) -> None:
    """Progress for the dashboard's queue, which reads the lines starting with "@"."""
    print(f"@stage {name}", flush=True)


def build(args: argparse.Namespace) -> None:
    p = _paths(args.id)
    have_video = p["video"].exists()
    fps = probe_fps(str(p["video"])) if have_video else 60.0
    stage("tracking")
    t0 = time.monotonic()
    positions = pd.read_parquet(args.positions or p["positions"])
    tr = track.track(positions, fps)
    p["tracks"].parent.mkdir(parents=True, exist_ok=True)
    tr.players.to_parquet(p["tracks"], index=False)
    tr.ball.to_parquet(p["ball"], index=False)
    t1 = time.monotonic()
    duration = float(positions["t"].max() - positions["t"].min()) if len(positions) else 0.0
    kickoff = _kickoff(positions, fps)
    # The screens and the HUD say whether the match went to extra time, which the report needs.
    stage("telas")
    timings, all_screens = {}, []
    if not args.no_game_stats and have_video:
        t2 = time.monotonic()
        all_screens = gamestats.for_video(str(p["video"]), refresh=args.refresh_game_stats)
        timings["game_stats_s"] = time.monotonic() - t2
    screens = gamestats.pick(all_screens)
    det = None
    if not args.no_lineups and have_video:
        t3 = time.monotonic()
        det = lineup.detect(lineup_video.read(str(p["video"]), refresh=args.refresh_lineups), kickoff)
        timings["lineups_s"] = time.monotonic() - t3
    reads: list[hud.Read] = []
    if not args.no_hud and have_video:
        t4 = time.monotonic()
        reads = hud.clean(hud.read(str(p["video"]), refresh=args.refresh_hud))
        timings["hud_s"] = time.monotonic() - t4
    found = _recording(args.id, screens, det, p["video"] if have_video else None, kickoff,
                       float(positions["t"].max()) if len(positions) else 0.0)
    rec = meta.apply(found.recording, meta.load_overrides(args.meta))
    for note in found.notes + _score_notes(screens, reads):
        print("@note", note, flush=True)
    goals = hud.goals(reads) if reads else []
    team_of = {tm.side: k for k, tm in rec.teams.items()}
    scored = [(_goal_moment(tr.ball, g.t), team_of[g.side]) for g in goals]
    stage("analise")
    t5 = time.monotonic()
    rep = report.build(tr, fps, extra_from(all_screens, reads), scored)
    rep.quality.update(timings, tracking_s=t1 - t0, analysis_s=time.monotonic() - t5)
    rep.quality.update(_possession_check(rec, rep, screens))
    rep.events = pd.concat([rep.events, _goal_events(rec, rep, goals, tr.ball)], ignore_index=True)
    rep.quality.update(_hud_check(reads, goals, screens, rep))
    rep.quality.update(_passes_check(rec, rep, screens))
    rep.quality.update(shots.check(rec, rep, screens))
    seen = _lineups(rec, rep, screens, det, p["video"], Path(args.media)) if det is not None else None
    stage("gravando")
    with closing(store.connect(Path(args.db))) as con:
        store.save(con, rec, rep, duration, screens, det, reads, seen)
    for s in screens:
        print(f"game {s.moment} screen at {s.t:.0f}s: {s.home_goals}-{s.away_goals},",
              f"possession {s.value(gamestats.POSSESSION)}, {len(s.stats)} stats, coaches {s.coaches}")
    for t in (det.teams.values() if det else ()):
        print(f"lineup {t.team}: {t.coach} · {t.style} · {t.formations}{' fluid' if t.fluid else ''} · "
              f"{len(t.cards)} cards,",
              f"{sum(c.role is not None for c in t.cards)} matched to roles")
    if det and det.slots:
        print("instructions:", ", ".join(f"{s.slot}={s.instruction}" + (f" ({s.player})" if s.player else "")
                                         for s in det.slots))
    for c in (det.changes if det else ()):
        print(f"change at {c.t:.0f}s: team {c.team} {c.what} -> {c.value}")
    print(json.dumps({k: round(v, 3) for k, v in rep.quality.items()}, indent=1))
    print("half 2 starts at", rep.half2_start_s, "· extra time at", rep.extra_start_s)
    names = {k: f"{t.code} ({t.side})" for k, t in rec.teams.items()}
    print(rep.possession.to_string(index=False))
    f = rep.phases[["team", "half", "phase", "label", "seconds", "line_height", "length", "width", "area"]]
    print(f.assign(team=f["team"].map(names)).round(1).to_string(index=False))
    print("->", args.db)


def extra_from(screens: list[gamestats.Screen], reads: list[hud.Read]) -> float | None:
    """A recording time between the end of normal time and extra time's kickoff,
    None when the match had no extra time: the HUD clock's restart at 90:00,
    else the first of two "Fim de jogo" screens."""
    t = hud.normal_time_end(reads)
    return t if t is not None else gamestats.normal_time_end(screens)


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


GOAL_LOOKBACK_S = 30.0


def _goal_moment(ball: pd.DataFrame, t: float) -> float:
    """When the goal went in: the HUD shows the new score only after the
    replay, and the game cuts the radar the moment the ball crosses the line, so
    it is the end of the last radar segment before the read (on the matches
    recorded so far the ball is on the goal line there, inside the posts)."""
    ends = ball.groupby("segment")["t"].max()
    before = ends[ends < t]
    if len(before) and t - before.iloc[-1] <= GOAL_LOOKBACK_S:
        return float(before.iloc[-1])
    return t


def _goal_events(rec: recordings.Recording, rep: report.Report, goals: list[hud.Goal],
                 ball: pd.DataFrame) -> pd.DataFrame:
    """Goals read on the HUD as events of the scoring radar team (no position)."""
    team_of = {tm.side: k for k, tm in rec.teams.items()}
    rows = []
    for g in goals:
        t = _goal_moment(ball, g.t)
        rows.append({"t_s": t, "half": rep.half_at(t), "seq": pd.NA,
                     "team": team_of[g.side], "type": "goal", "role": pd.NA, "to_role": pd.NA,
                     "x": np.nan, "y": np.nan, "end_x": np.nan, "end_y": np.nan})
    return pd.DataFrame(rows, columns=rep.events.columns)


HUD_SCORE_FROM = 45 * 60     # the dashboard's store.HUDScoreFrom: a last HUD read in the 2nd half


def _score_notes(screens: list[gamestats.Screen], reads: list[hud.Read]) -> list[str]:
    """Without a full-time score the dashboard shows the last HUD read's (from the 2nd half)."""
    if any(s.moment == "full" and s.home_goals is not None and s.away_goals is not None for s in screens):
        return []
    last = next((r for r in reversed(reads) if r.game_s is not None and r.home is not None), None)
    if last is None or last.game_s < HUD_SCORE_FROM:
        return ["Sem placar final: a gravação não tem a tela de fim de jogo."]
    note = (f"Sem a tela de fim de jogo (desistência ou gravação cortada): placar do HUD aos "
            f"{int(last.game_s) // 60}', {last.home} x {last.away}. Numa desistência o placar "
            "oficial pode ser outro (3 x 0).")
    return [note]


def _hud_check(reads: list[hud.Read], goals: list[hud.Goal], screens: list[gamestats.Screen],
               rep: report.Report) -> dict[str, float]:
    """Share of the analysed time with a game clock, and whether the HUD's goals
    add up to each stats screen's score (1 yes, 0 no)."""
    out = {"clock_share": 0.0}
    if len(rep.frames):
        game = hud.game_time(reads, rep.frames["t_s"].to_numpy()) if reads else np.full(len(rep.frames), np.nan)
        out["clock_share"] = float(np.isfinite(game).mean())
    for s in screens:
        if s.home_goals is None or s.away_goals is None:
            continue
        before = [g for g in goals if g.t <= s.t]
        score = (before[-1].home, before[-1].away) if before else (0, 0)
        out[f"hud_goals_ok_{s.moment}"] = float(score == (s.home_goals, s.away_goals))
    return out


PASSES = ("passes",)
PASSES_OK = ("passes certos",)


def _passes_check(rec: recordings.Recording, rep: report.Report,
                  screens: list[gamestats.Screen]) -> dict[str, float]:
    """Detected minus game passes (attempted and completed) per radar team, in
    percent of the game's: half-time screen vs half 1, full-time vs the match."""
    out = {}
    ev = rep.events
    for s in screens:
        half = ev["half"] == 1 if s.moment == "half" else np.ones(len(ev), bool)
        for names, types, key in ((PASSES, ("pass", "pass_lost"), "passes"), (PASSES_OK, ("pass",), "passes_ok")):
            game = s.value(names)
            if game is None:
                continue
            for k, tm in rec.teams.items():
                g = game[0] if tm.side == "home" else game[1]
                n = int((half & (ev["team"] == k) & ev["type"].isin(types)).sum())
                if g:
                    out[f"{key}_error_{s.moment}_{k}"] = 100 * (n - g) / g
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


def _recording(rec_id: str, screens: list[gamestats.Screen], det: lineup.Detected | None,
               video: Path | None, kickoff: float | None, end: float) -> meta.Found:
    """The catalogue's entry when it lists the recording, else what the recording shows."""
    if recordings.listed(rec_id):
        return meta.Found(recordings.load(rec_id))
    codes, colours = {}, {}
    if video is not None:
        reader = gamestats.Reader()
        codes = meta.hud_codes([reader.boxes(gamestats._frame(str(video), t))
                                for t in meta.hud_times(kickoff, end)])
        colours = {k: meta.radar_hex(v) for k, v in pal.for_video(str(video)).centres.items()}
    return meta.infer(rec_id, screens, det, codes, colours)


def process(args: argparse.Namespace) -> None:
    """A new recording end to end: radar positions (unless already extracted),
    then build. Exits with NO_MATCH when the radar barely shows."""
    p = _paths(args.id)
    if args.refresh or not p["positions"].exists():
        stage("radar")
        try:
            radar_cli.extract(argparse.Namespace(
                video=str(p["video"]), output=str(p["positions"]), start=0.0, duration=None, every=1,
                recalibrate=args.refresh, jobs=args.jobs, debug_video=None))
        except pal.NoRadar as e:
            print("no match:", e, flush=True)
            sys.exit(NO_MATCH)
    fps = probe_fps(str(p["video"]))
    frames = pd.read_parquet(p["positions"], columns=["frame"])["frame"].nunique()
    if frames < MIN_RADAR_S * fps:
        print(f"no match: the radar shows for {frames / fps:.0f} s", flush=True)
        sys.exit(NO_MATCH)
    args.positions = None
    args.refresh_game_stats = args.refresh_lineups = args.refresh_hud = args.refresh
    args.no_game_stats = args.no_lineups = args.no_hud = False
    build(args)


def _lineups(rec: recordings.Recording, rep: report.Report, screens: list[gamestats.Screen],
             det: lineup.Detected, video: Path, media: Path) -> dict[tuple[str, int], cards.Seen]:
    """Card art, crops, report roles and coaches for the lineups read on the screens."""
    frame = lineup_video.Frames(str(video))
    seen = cards.read(frame, det.teams)
    lineup_video.save_images(frame, det, media, rec.id, {k: s.crop for k, s in seen.items()})
    # Coaches' names also sit under the stats table (home, away).
    coaches = next((s.coaches for s in screens if len(s.coaches) == 2), [])
    for k, tm in rec.teams.items():
        if coaches:
            t = det.teams.setdefault(k, lineup.TeamLineup(k))
            t.coach = t.coach or coaches[0 if tm.side == "home" else 1]
    for k, t in det.teams.items():
        r = rep.roles[(rep.roles["team"] == k) & (rep.roles["half"] == 0)
                      & (rep.roles["phase"] == lineup_roles.LAYOUT_PHASE[t.tab])]
        for i, role in lineup_roles.match_roles(t.cards, {int(x.role): (x.x, x.y) for x in r.itertuples()}).items():
            t.cards[i].role = role
    return seen


def lineups(args: argparse.Namespace) -> None:
    """What the lineup screens give, without building the report: the merged
    lineups, slots and changes; per-frame reads with --frames / --at; a test
    fixture of chosen frames with --fixture."""
    p = _paths(args.id)
    frames = lineup_video.read(str(p["video"]), refresh=args.refresh)
    if args.fixture:
        times = {float(t) for t in args.times.split(",")}
        # The performance overlay (FPS, CPU, GPU) runs along the top edge, above any game text.
        keep = [{"t": t, "boxes": [[round(b.x0), round(b.y0), round(b.x1), round(b.y1), b.text]
                                   for b in bx if b.y1 > 32]}
                for t, bx in frames if t in times]
        missing = times - {f["t"] for f in keep}
        if missing:
            raise SystemExit(f"no OCR'd keyframe at {sorted(missing)}; see --frames")
        Path(args.fixture).write_text(json.dumps(keep, ensure_ascii=False, indent=0) + "\n")
        print(f"{len(keep)} frames -> {args.fixture}")
        return
    kickoff = args.kickoff
    if kickoff is None and p["positions"].exists():
        fps = probe_fps(str(p["video"])) if p["video"].exists() else 60.0
        kickoff = _kickoff(pd.read_parquet(p["positions"], columns=["frame"]), fps)
    print(f"{len(frames)} keyframes read, kickoff at {kickoff}")
    for t, boxes in frames:
        if not args.frames and (args.at is None or abs(t - args.at) > 0.5):
            continue
        s = lineup.parse_screen(boxes, t)
        extra = [f"starters {len(rows)}" for rows in [lineup.parse_starters(boxes)] if rows]
        extra += [f"slots {slots}" for slots in [lineup.parse_slots(boxes)] if slots]
        extra += [f"detail {d}" for d in [lineup.parse_detail(boxes)] if d]
        head = (f"team {s.team} tab {s.tab or '-'} {s.formation or '-'} · {s.style} · {s.coach} · "
                f"{len(s.cards)} cards") if s else "no lineup"
        print(f"{t:7.2f}s {head}", *extra, sep=" | ")
        if s and args.at is not None:
            for c in s.cards:
                print(f"         {c.position or '?':4} {c.name:26} {c.rating or '':>4} ({c.x:.0f}, {c.y:.0f})")
    det = lineup.detect(frames, kickoff)
    for t in det.teams.values():
        print(f"\nteam {t.team} ({t.tab or 'single'} layout from {t.photo_t}s): {t.coach} · {t.style} · "
              f"{t.formations}{' · fluid formation' if t.fluid else ''}")
        for i, c in enumerate(t.cards):
            at = "".join(f" {k[:3]} ({x:.0f}, {y:.0f})" for k, (x, y) in sorted(c.at.items()))
            print(f"  {i + 1:2} {c.position or '?':4} {c.number or '':>3} {c.name or '—':26} {c.rating or '':>4}"
                  f"  ({c.x:.0f}, {c.y:.0f}) from {c.t}s{at}")
    for s in det.slots:
        print(f"slot {s.slot}: {s.instruction}" + (f" -> {s.player}" if s.player else ""))
    for c in det.changes:
        print(f"change at {c.t:.0f}s: team {c.team} {c.what} -> {c.value}")


def cards_check(args: argparse.Namespace) -> None:
    """Card ids stored in the report database against groundtruth/cards/; exit 1 on any merge or split."""
    truth = {f.stem: json.loads(f.read_text()) for f in sorted(Path(args.truth).glob("*.json"))}
    with closing(store.connect(Path(args.db))) as con:
        merges, splits, found = cards.check(con, truth)
        d = [r[0] for r in con.execute("SELECT distance FROM lineup_cards WHERE distance IS NOT NULL")]
    labelled = sum(len(cs) for doc in truth.values() for cs in doc["teams"].values())
    print(f"{found} of {labelled} labelled cards stored; {len(set(merges))} merges, {len(splits)} splits")
    if d:
        print(f"distance to the known card: max {max(d):.2f} % (same card below {cards.MATCH} %)")
    for line in merges + splits:
        print("  ", line)
    if merges or splits:
        raise SystemExit(1)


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

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("id", help="recording id: data/raw/<id>.mp4")
        sp.add_argument("--db", default=str(store.DB))
        sp.add_argument("--media", default="data/media", help="card and coach images go here")
        sp.add_argument("--meta", help="JSON of corrections typed in the dashboard (see meta.apply)")

    b = sub.add_parser("build", help="track, analyse and store one recording (positions extracted)")
    common(b)
    b.add_argument("--positions", help="default data/positions/<id>.parquet")
    b.add_argument("--no-game-stats", action="store_true",
                   help="skip reading the game's stats screens (OCR, ~45 s, cached)")
    b.add_argument("--refresh-game-stats", action="store_true", help="read them again")
    b.add_argument("--no-lineups", action="store_true",
                   help="skip reading the lineup / instructions screens (OCR, cached)")
    b.add_argument("--refresh-lineups", action="store_true", help="read them again")
    b.add_argument("--no-hud", action="store_true", help="skip reading the HUD clock and score (OCR, cached)")
    b.add_argument("--refresh-hud", action="store_true", help="read it again")
    b.set_defaults(func=build)

    pr = sub.add_parser("process", help="a new recording end to end: radar, analysis, screens")
    common(pr)
    pr.add_argument("--refresh", action="store_true", help="extract and read everything again")
    pr.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                    help="parallel radar processes (default: half the CPUs)")
    pr.set_defaults(func=process)

    i = sub.add_parser("init", help="create the report database, or upgrade an older one in place")
    i.add_argument("--db", default=str(store.DB))
    i.set_defaults(func=lambda a: store.connect(Path(a.db)).close())

    dv = sub.add_parser("devdb", help="a report database of made-up matches, for the dashboard")
    dv.add_argument("--db", default="data/dev/efb.sqlite", help="rewritten from scratch")
    dv.add_argument("--matches", type=int, default=300)
    dv.add_argument("--seed", type=int, default=1)
    dv.set_defaults(func=lambda a: (devdb.generate(Path(a.db), a.matches, a.seed),
                                    print(f"{a.matches} partidas em {a.db}")))

    ec = sub.add_parser("events-check", help="detected passes and possession vs the game's stats screens")
    ec.add_argument("id", help="match id in the report database")
    ec.add_argument("--db", default=str(store.DB))
    ec.set_defaults(func=events_check.run)

    lu = sub.add_parser("lineup",help="print what the lineup screens give (no report, no images)")
    lu.add_argument("id")
    lu.add_argument("--refresh", action="store_true", help="OCR the keyframes again (else the cache)")
    lu.add_argument("--kickoff", type=float, help="seconds; default from the radar positions")
    lu.add_argument("--frames", action="store_true", help="one line per OCR'd keyframe")
    lu.add_argument("--at", type=float, help="the cards read on the keyframe at this second")
    lu.add_argument("--fixture", help="write the OCR boxes of --times to this JSON (test fixture)")
    lu.add_argument("--times", default="", help="comma-separated keyframe seconds for --fixture")
    lu.set_defaults(func=lineups)

    cc = sub.add_parser("cards-check", help="stored card identities vs groundtruth/cards/")
    cc.add_argument("--db", default=str(store.DB))
    cc.add_argument("--truth", default="groundtruth/cards")
    cc.set_defaults(func=cards_check)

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
