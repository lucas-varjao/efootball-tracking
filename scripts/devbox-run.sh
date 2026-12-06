#!/usr/bin/env bash
# Runs a command on devbox against this checkout and the real recordings.
#
#   scripts/devbox-run.sh <name> '<command>'
#   scripts/devbox-run.sh --clean <name>
#
# Copies this checkout (no .git, no data/) to devbox:~/scratch/efb/<name>/ and
# runs <command> there with bash, from the copy's root. Its data/ is a scratch
# copy of the dev repo's (~/dev/pessoal/efootball-tracking/data): raw/ and
# positions/ are links (never write there); stats/, lineups/, palettes/,
# tracks/ and hud/ are copied on first use; whatever the command writes
# (efb.sqlite, media/, caches) stays in the scratch dir. Use one name per
# checkout or worker; --clean removes it (each copy has its own .venv, ~0.8 GB).
set -euo pipefail

if [ "${1:-}" = "--clean" ]; then
  ssh devbox "rm -rf ~/scratch/efb/${2:?name}"
  exit
fi
name=${1:?usage: devbox-run.sh <name> '<command>'}
cmd=${2:?usage: devbox-run.sh <name> '<command>'}
root=$(git rev-parse --show-toplevel)

ssh devbox "mkdir -p ~/scratch/efb/$name"
rsync -a --delete --exclude .git --exclude .venv --exclude web/node_modules --exclude data \
  --exclude bin --exclude __pycache__ --exclude .pytest_cache --exclude .ruff_cache \
  "$root"/ "devbox:scratch/efb/$name/"
ssh devbox bash -s -- "$name" <<EOF
set -euo pipefail
src=\$HOME/dev/pessoal/efootball-tracking/data
cd "\$HOME/scratch/efb/\$1"
if [ ! -d data ]; then
  mkdir -p data/media
  ln -s "\$src/raw" data/raw
  ln -s "\$src/positions" data/positions
  for d in stats lineups palettes tracks hud; do
    if [ -d "\$src/\$d" ]; then cp -r "\$src/\$d" data/; fi
  done
fi
$cmd
EOF
