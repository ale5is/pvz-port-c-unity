#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 4 ]]; then
  echo "Uso: $0 <upstream-root> <profile-root> <game-folder> <prod.keys>" >&2
  exit 2
fi

UPSTREAM_ROOT="$(cd "$1" && pwd)"
PROFILE_ROOT="$(cd "$2" && pwd)"
GAME_FOLDER="$(cd "$3" && pwd)"
PROD_KEYS="$(cd "$(dirname "$4")" && pwd)/$(basename "$4")"
TITLE_ID="0100D1B006744000"

test -f "$PROFILE_ROOT/$TITLE_ID/game.tsv" || {
  echo "No existe el perfil provisional. Ejecuta prepare_provisional_profile.py primero." >&2
  exit 1
}
test -f "$PROD_KEYS"

export DM_GAMES_DIR="$PROFILE_ROOT"
export DM_GAMES_FIRST=1

cd "$UPSTREAM_ROOT"
python3 scripts/build_android_from_nsp.py "$GAME_FOLDER" -k "$PROD_KEYS" --no-push
