#!/usr/bin/env bash
# Sends OBS recordings from cachyos to the dashboard's processing queue, waits
# for them and prints what each match came out as.
#
#   scripts/send-recordings.sh [--delete] [--no-wait] [--src DIR] [ID...]
#
# 1. Every OBS recording in --src (default ~/Vídeos/efootball) whose id
#    ("efootball 2026-12-06 22-41-29.mp4" -> 2026-12-06_22-41-29, as the
#    worker names it) is not on the devbox yet is copied into the inbox as a
#    hidden ".part" file, compared byte for byte, then renamed: the queue only
#    takes a finished, verified copy. A file OBS wrote to in the last minute is
#    left alone (still recording).
# 2. Waits (waitfor) until each sent recording's job ends (done, failed,
#    no_match). --no-wait stops after the copy.
# 3. Prints, for the sent recordings (or the IDs given), the job state and
#    notes, the teams with Lucas's side, the score and where it came from, the
#    result, and the checks against the game's stats screens.
# 4. --delete removes from --src every recording whose job is done and whose
#    copy in raw/ is identical (cmp). The devbox copy has no backup.
#
# Env: EFB_URL (https://ef.lvarjao.dev), EFB_INBOX and EFB_RAW (the NFS mounts
# of the cluster's /recordings: /mnt/hdd/efootball/entrada and .../raw).
set -euo pipefail

url=${EFB_URL:-https://ef.lvarjao.dev}
inbox=${EFB_INBOX:-/mnt/hdd/efootball/entrada}
raw=${EFB_RAW:-/mnt/hdd/efootball/raw}
src="$HOME/Vídeos/efootball"
delete=0 wait=1 ids=()
while [ $# -gt 0 ]; do
  case $1 in
    --delete) delete=1 ;;
    --no-wait) wait=0 ;;
    --src) src=${2:?--src DIR}; shift ;;
    -h|--help) sed -n '2,/^set -e/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit ;;
    -*) echo "opção desconhecida: $1" >&2; exit 64 ;;
    *) ids+=("$1") ;;
  esac
  shift
done
for d in "$inbox" "$raw"; do
  [ -d "$d" ] || { echo "$d não está acessível (NFS da devbox montado?)" >&2; exit 1; }
done

# id of an OBS file name, empty for other names (the worker would use the file time).
id_of() {
  [[ $1 =~ ([0-9]{4}-[0-9]{2}-[0-9]{2})[\ _T]([0-9]{2})[-:.]([0-9]{2})[-:.]([0-9]{2}) ]] || return 0
  echo "${BASH_REMATCH[1]}_${BASH_REMATCH[2]}-${BASH_REMATCH[3]}-${BASH_REMATCH[4]}"
}

jobs_json() { curl -fsS "$url/api/jobs"; }

# --- 1. send -----------------------------------------------------------------
sent=()
shopt -s nullglob
for f in "$src"/*.mp4 "$src"/*.mkv; do
  name=$(basename "$f")
  id=$(id_of "$name")
  if [ -z "$id" ]; then
    echo "ignorado (nome fora do padrão do OBS): $name"
    continue
  fi
  if [ -e "$raw/$id.mp4" ] || [ -e "$inbox/$name" ]; then
    continue                                    # already sent
  fi
  if [ $(( $(date +%s) - $(stat -c %Y "$f") )) -lt 60 ]; then
    echo "ignorado (o OBS ainda está gravando?): $name"
    continue
  fi
  part="$inbox/.$name.part"
  echo "copiando $name ..."
  cp -- "$f" "$part"
  if ! cmp -s -- "$f" "$part"; then
    rm -f -- "$part"
    echo "a cópia de $name difere do original; nada foi enviado" >&2
    exit 1
  fi
  mv -- "$part" "$inbox/$name"
  sent+=("$id")
done
[ ${#ids[@]} -gt 0 ] || ids=("${sent[@]}")
if [ ${#sent[@]} -gt 0 ]; then
  echo "enviadas: ${sent[*]}"
else
  echo "nenhuma gravação nova em $src"
fi

# --- 2. wait -----------------------------------------------------------------
if [ $wait = 1 ] && [ ${#ids[@]} -gt 0 ]; then
  list=$(printf '%s\n' "${ids[@]}" | jq -R . | jq -sc .)
  # About 8 min of processing per recording, one at a time, plus the 30 s the
  # worker waits for a copy to settle.
  timeout=$(( ${#ids[@]} * 12 + 3 ))m
  echo "esperando a fila (até $timeout) ..."
  waitfor --timeout "$timeout" --every 30s --until 'pendentes=0' -c "curl -fsS '$url/api/jobs' | jq -r --argjson ids '$list' '
    [.[] | select(.match_id as \$m | \$ids | index(\$m))] as \$js
    | \"pendentes=\(\$ids | length - ([\$js[] | select(.state | test(\"done|failed|no_match\"))] | length)) \"
      + (\$js | map(.match_id + \":\" + .state + (if .stage != \"\" and .state == \"running\" then \"/\" + .stage else \"\" end)) | join(\" \"))'"
fi

# --- 3. summary (of what was waited for, or of the IDs given) -----------------
if [ ${#ids[@]} -gt 0 ] && { [ $wait = 1 ] || [ ${#sent[@]} -eq 0 ]; }; then
  jobs=$(jobs_json)
  matches=$(curl -fsS "$url/api/matches")
  for id in "${ids[@]}"; do
    echo
    echo "== $id"
    jq -e --arg id "$id" 'any(.[]; .match_id == $id)' <<<"$jobs" >/dev/null || { echo "ainda não está na fila"; continue; }
    jq -r --arg id "$id" '.[] | select(.match_id == $id)
      | "job: \(.state)" + (if (.notes | length) > 0 then "\n" + (.notes | map("  aviso: " + .) | join("\n")) else "" end)' <<<"$jobs"
    jq -r --arg id "$id" '.[] | select(.id == $id)
      | (.teams | map("\(.code) \(.name) (\(if .side == "home" then "mandante" else "visitante" end), \(.played_by))") | join("  x  ")),
        "placar: " + (if .home_goals == null then "não lido"
          else "\(.home_goals) x \(.away_goals) (mandante x visitante, " + (if .score_source == "hud" then "do HUD: sem tela de fim de jogo" else "tela do jogo" end) + ")" end)
          + " · resultado: " + ({"win": "vitória", "draw": "empate", "loss": "derrota"}[.result // ""] // "—")' <<<"$matches"
    curl -fsS "$url/api/matches/$id" 2>/dev/null | jq -r '.quality // {}
      | [to_entries[] | select(.key | test("^(possession_error|passes_error)_(half|full)|^hud_goals_ok"))
         | "\(.key)=\(.value * 10 | round / 10)"] | if length > 0 then "checagens: " + join(" ") else empty end' || true
  done
fi

# --- 4. delete ---------------------------------------------------------------
if [ $delete = 1 ]; then
  jobs=$(jobs_json)
  echo
  for f in "$src"/*.mp4 "$src"/*.mkv; do
    id=$(id_of "$(basename "$f")")
    [ -n "$id" ] || continue
    state=$(jq -r --arg id "$id" '.[] | select(.match_id == $id) | .state' <<<"$jobs")
    if [ "$state" != "done" ]; then
      [ -z "$state" ] || echo "mantido ($state): $(basename "$f")"
      continue
    fi
    if cmp -s -- "$f" "$raw/$id.mp4"; then
      rm -- "$f"
      echo "apagado: $(basename "$f")"
    else
      echo "mantido (difere da cópia em raw/): $(basename "$f")"
    fi
  done
fi
