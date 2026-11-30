#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 4 ]]; then
  echo "Uso: $0 <upstream-root> <game-folder> <prod.keys> <glslc_capture-folder>" >&2
  exit 2
fi

UPSTREAM_ROOT="$(cd "$1" && pwd)"
GAME_FOLDER="$(cd "$2" && pwd)"
PROD_KEYS="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
CAPTURE_FOLDER="$(cd "$4" && pwd)"

test -f "$PROD_KEYS"
test -s "$CAPTURE_FOLDER/5bd75993ec1facc2.glslc"
test -s "$CAPTURE_FOLDER/88e276f8d34c2fbc.glslc"

unset DM_GAMES_DIR DM_GAMES_FIRST
export DM_GLSLC_CAPTURE="$CAPTURE_FOLDER"

cd "$UPSTREAM_ROOT"
python3 scripts/build_android_from_nsp.py "$GAME_FOLDER" -k "$PROD_KEYS" --no-push
