#!/usr/bin/env bash
# Installs the "eFootball" OBS profile and scene collection and makes them active.
# Usage: obs/install.sh [--force]
#   --force  overwrite an existing eFootball profile/collection
# Env: REC_DIR (default: ~/Vídeos/efootball)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/obs-studio"
rec_dir="${REC_DIR:-$HOME/Vídeos/efootball}"
force=false
[[ "${1:-}" == "--force" ]] && force=true

if pgrep -x obs >/dev/null; then
  echo "OBS is running; close it first (it rewrites its config on exit)." >&2
  exit 1
fi
if [[ ! -f "$cfg/user.ini" ]]; then
  echo "No $cfg/user.ini; open and close OBS once first." >&2
  exit 1
fi

profile_dir="$cfg/basic/profiles/eFootball"
scene_file="$cfg/basic/scenes/eFootball.json"
if ! $force && { [[ -e "$profile_dir" ]] || [[ -e "$scene_file" ]]; }; then
  echo "eFootball profile or collection already exists; rerun with --force to overwrite." >&2
  exit 1
fi

mkdir -p "$profile_dir" "$cfg/basic/scenes" "$rec_dir"
sed "s|@REC_DIR@|$rec_dir|" "$here/profile/basic.ini" > "$profile_dir/basic.ini"
cp "$here/profile/recordEncoder.json" "$profile_dir/recordEncoder.json"
cp "$here/scenes/eFootball.json" "$scene_file"

# Activate profile and collection.
cp "$cfg/user.ini" "$cfg/user.ini.bak"
sed -i \
  -e 's|^Profile=.*|Profile=eFootball|' \
  -e 's|^ProfileDir=.*|ProfileDir=eFootball|' \
  -e 's|^SceneCollection=.*|SceneCollection=eFootball|' \
  -e 's|^SceneCollectionFile=.*|SceneCollectionFile=eFootball.json|' \
  "$cfg/user.ini"

echo "Installed. Recordings go to $rec_dir."
echo "On first start OBS asks which screen to share: pick DP-1."
