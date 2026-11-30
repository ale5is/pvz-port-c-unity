#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Uso: $0 <droidplay-core-checkout> <android-sdk-root>" >&2
  exit 2
fi
ROOT="$(cd "$1" && pwd)"
SDK="$(cd "$2" && pwd)"
JAR="$SDK/platforms/android-35/android.jar"
test -f "$JAR"

PATCH_DIR="$(cd "$(dirname "$0")/../patches/droidplay-f9c4792" && pwd)"
python3 "$PATCH_DIR/apply_patch.py" "$ROOT"

OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
mapfile -d '' SOURCES < <(find "$ROOT/dm/android/java" -type f -name '*.java' -print0)
if [[ ${#SOURCES[@]} -eq 0 ]]; then
  echo "No Java sources found" >&2
  exit 1
fi
javac -source 8 -target 8 -Xlint:-options -encoding UTF-8 \
  -bootclasspath "$JAR" -d "$OUT" "${SOURCES[@]}"
echo "Java compilation passed for pinned DroidPlay Core + Crash SAF patch."
