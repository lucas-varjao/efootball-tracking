# AGENTS.md

Tactical tracking of Lucas's eFootball matches, built from screen recordings.
See `README.md` (Portuguese) for the approach and roadmap.

## Ground rules

- Data comes only from recorded video and in-game screens. Never read or write
  game memory, inject code, or touch game files: the game has anti-cheat and
  Lucas's account is at stake.
- Recordings and derived data (`*.mp4`, `data/`) are never committed.
- Capture happens on `cachyos` (where the game runs, monitor DP-1, 1920x1080).
  Processing, builds and tests run on `devbox`.
- Every recording is listed in `recordings.toml` (teams, radar colours, who
  played, what it contains). Add an entry when a new recording comes in.

## Layout

- `obs/`: OBS profile (`profile/`) and scene collection (`scenes/`) for
  recording; `obs/install.sh` installs them into `~/.config/obs-studio` and
  activates them. Change OBS settings here, then reinstall with `--force`
  (OBS must be closed).
- `src/efootball_tracking/`: Python pipeline (uv project, `uv run efb-radar`).
  - `video.py`: frames through ffmpeg, cropped at decode time.
  - `radar.py`: radar geometry (1920x1080), radar-on-screen test, dot
    detection, markers (ball, selection ring), pixel-to-metre mapping.
  - `palette.py`: team colours of one recording, learned from its own radar
    and cached in `data/palettes/<id>.json`.
  - `assets/radar_lines.png`: the radar's pitch drawing (from the median of
    many frames), used to tell whether the radar is on screen.
  - `cli.py`: `efb-radar extract` (Parquet of every dot per frame, optional
    debug video), `snap` (one frame to PNG), `calibrate` (relearn colours).
  - `groundtruth.py`, `gt_cli.py`: labels and evaluation (`efb-gt`).
- On devbox the repo is `~/dev/pessoal/efootball-tracking`; recordings go to
  `data/raw/<id>.mp4`, outputs to `data/positions/` and `data/debug/`.

## Radar detection notes

- Dot colours come from the kits and change every match. Dots are found by
  shape: each has a light rim (~165-200 grey at r 4-4.5 px) over a dark panel
  (~65-80 at r >= 6), whatever its fill. The fill colour then picks the team
  from the recording's palette (2 clusters). Team "a" is the one with the
  selection ring; with no ring it is arbitrary.
- The panel is translucent: the 3D scene (white pitch lines, players, banners)
  shows through it and causes most false positives.
- Fixed markers: ball (saturated yellow, S and V >= 220: gold kit dots stay
  below) and the cyan selection ring (its centre is the controlled player even
  when the ball hides his dot).
- A dot under another one: its fill is read only from the part not covered.
  Which of two overlapping dots is on top: the one whose rim shows inside the
  other's disc. Ball marker and selection ring pixels are left out by colour
  (the ball's ring is dashed, dots show through it).
- Dots touching others lose rim and are accepted with a weaker rim only next
  to another dot, with a clear mean rim step, and while their team has fewer
  than 11. Corner takers stand outside the panel: dots are also searched
  within 12 px of each corner flag.
- What still fails (see the test baseline): 3D scene through the panel that
  looks like a dot (name banners, a light shirt), team swaps inside piles, and
  dots whose rim is almost all covered.
- Missing dots are mostly occlusion; recovering them is tracking's job.

## Ground truth (`groundtruth/radar/`, `efb-gt`)

- One JSON per recording, committed; the recordings are not, so the test
  (`uv run pytest`) skips files whose video is missing. Frame crops and review
  images are cached in `data/groundtruth/<id>/`.
- Every detector change is judged with `uv run efb-gt eval` (false positives,
  visible dots missed, radar on/off, position error of unoccluded dots).
  Occluded dots missed are reported but not failures. `tests/` keeps a
  per-recording baseline: a change may not make any number worse; lower the
  baseline when it improves.
- Teams are "a"/"b" (the file's `teams` says which); evaluation picks the a/b
  mapping that fits each recording.
- Label rules: every dot with any part visible is listed at the centre of the
  full disc; `occluded: true` when less than about half of its fill shows;
  fully hidden dots only count in `hidden`, so each team adds up to 11. The
  controlled player has a `selected` entry and a team entry at the ring
  centre, never marked occluded (the ring keeps it visible).
- New labels: `efb-gt sample` (pre-labels with the detector), review each frame
  with `efb-gt render` / `efb-gt zoom` (neighbouring frames separate stacked
  dots), write corrections in the `efb-gt apply` format, then `efb-gt check`.
  Labels pre-filled by the detector bias the position error toward it.
- Coordinates: pixel (x, y) has its centre at integer (x, y) of the crop.
