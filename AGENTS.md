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
