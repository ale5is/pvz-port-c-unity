#!/usr/bin/env bash
set -euo pipefail

: "${ANDROID_HOME:?ANDROID_HOME must point to the Android SDK}"
: "${RUNNER_TEMP:?RUNNER_TEMP must be set by GitHub Actions}"

NDK="$ANDROID_HOME/ndk/28.2.13676358"
CLANG="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi22-clang"
SOURCE="$GITHUB_WORKSPACE/ports/crash-android5/tests/android_gles2_egl_smoke.c"
BINARY="$RUNNER_TEMP/pavo-android22-gles2-smoke"
REMOTE="/data/local/tmp/pavo-android22-gles2-smoke"

test -x "$CLANG"
test -s "$SOURCE"
"$CLANG" -std=c11 -O2 -Wall -Wextra -Werror -fPIE -pie \
  "$SOURCE" -o "$BINARY" -Wl,--no-undefined -lEGL -lGLESv2

adb wait-for-device
adb push "$BINARY" "$REMOTE"
adb shell chmod 0755 "$REMOTE"
adb shell "$REMOTE" | tee "$RUNNER_TEMP/crash1-android22-gles2-smoke.log"
grep -Fq 'EGL_GLES2_OK' "$RUNNER_TEMP/crash1-android22-gles2-smoke.log"
