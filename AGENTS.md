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

## Layout

- `obs/`: OBS profile (`profile/`) and scene collection (`scenes/`) for
  recording; `obs/install.sh` installs them into `~/.config/obs-studio` and
  activates them. Change OBS settings here, then reinstall with `--force`
  (OBS must be closed).
- `src/efootball_tracking/`: Python pipeline (uv project, `uv run efb-radar`).
  - `video.py`: frames through ffmpeg, cropped at decode time.
  - `radar.py`: radar geometry and colour constants (1920x1080), dot
    detection, pixel-to-metre mapping, debug drawing.
  - `cli.py`: `efb-radar extract` (Parquet of every dot per frame, optional
    debug video) and `efb-radar snap` (one frame to PNG).
- On devbox the repo is `~/dev/pessoal/efootball-tracking`; recordings go to
  `data/raw/`, outputs to `data/positions/` and `data/debug/`.

## Radar detection notes

- The panel is translucent: the 3D scene shows through it. A blob counts as a
  player only if it has the white rim every radar dot has.
- The controlled player (cyan team) has a lighter cyan ring instead of a rim;
  its centre is that player even when the ball marker hides the dot.
- Missing dots are occlusion (one dot drawn over another); recovering them is
  a tracking problem, not a detection one.
- Check detection changes visually with `efb-radar snap` on frames that were
  wrong, then rerun `extract` and compare the (cyan, magenta) count table.

## Ground truth (`groundtruth/radar/`, `efb-gt`)

- One JSON per recording, committed; the recordings are not, so the test
  (`uv run pytest`) skips files whose video is missing. Frame crops and review
  images are cached in `data/groundtruth/<stem>/`.
- Every detector change is judged with `uv run efb-gt eval` (false positives,
  visible dots missed, radar on/off, position error of unoccluded dots).
  Occluded dots missed are reported but not failures.
- Label rules: every dot with any part visible is listed at the centre of the
  full disc; `occluded: true` when less than about half of its fill shows;
  fully hidden dots only count in `hidden`, so each team adds up to 11. The
  controlled player has a `selected` entry and a cyan entry at the ring
  centre, never marked occluded (the ring keeps it visible).
- New labels: `efb-gt sample` (pre-labels with the detector), review each frame
  with `efb-gt render` / `efb-gt zoom` (neighbouring frames separate stacked
  dots), write corrections in the `efb-gt apply` format, then `efb-gt check`.
- Coordinates: pixel (x, y) has its centre at integer (x, y) of the crop.
