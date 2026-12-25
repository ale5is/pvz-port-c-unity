#!/usr/bin/env bash
set -euo pipefail

: "${ANDROID_HOME:?ANDROID_HOME must point to the Android SDK}"
: "${GITHUB_WORKSPACE:?GITHUB_WORKSPACE must point to the checkout}"
: "${RUNNER_TEMP:?RUNNER_TEMP must be set}"
: "${CRASH1_EMULATOR:?QEMU1-capable emulator launcher is missing}"
: "${CRASH1_EMULATOR_LIBS:?Emulator shared-library path is missing}"
: "${CRASH1_LEGACY_QT_ROOT:?Legacy Qt plugin path is missing}"
: "${CACHE_HIT:?CACHE_HIT input is missing}"
: "${CACHE_REPAIRED:?CACHE_REPAIRED input is missing}"
: "${CACHE_KEY:?CACHE_KEY input is missing}"
: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is missing}"
: "${GITHUB_REF:?GITHUB_REF is missing}"
: "${GH_TOKEN:?GH_TOKEN is missing}"
: "${GITHUB_OUTPUT:?GITHUB_OUTPUT is missing}"

AVD_NAME="crash1-api22-armv7"
AVD_DIR="$HOME/.android/avd/$AVD_NAME.avd"
GLES_SMOKE="$GITHUB_WORKSPACE/ports/crash-android5/scripts/run_android_gles2_smoke.sh"
GPU_MODE_FILE="$AVD_DIR/.gpu-mode"
EMU_PID=""

clean_locks() {
  find "$AVD_DIR" -maxdepth 1 -type f -name '*.lock' -delete 2>/dev/null || true
  rm -f "$HOME/.android/avd/$AVD_NAME.ini.lock"
}

stop_emulator() {
  if [ -n "$EMU_PID" ]; then
    timeout 5 adb -s emulator-5554 emu kill >/dev/null 2>&1 || true
    pkill -TERM -f '[e]mulator64-arm' 2>/dev/null || true
    kill -TERM "$EMU_PID" 2>/dev/null || true
    sleep 2
    pkill -KILL -f '[e]mulator64-arm' 2>/dev/null || true
    kill -KILL "$EMU_PID" 2>/dev/null || true
    wait "$EMU_PID" 2>/dev/null || true
    EMU_PID=""
  fi
  timeout 5 adb kill-server >/dev/null 2>&1 || true
  clean_locks
}
trap stop_emulator EXIT

WIPE_DATA=()
if [ "$CACHE_HIT" != "true" ] || [ "$CACHE_REPAIRED" = "true" ]; then
  WIPE_DATA=(-wipe-data)
fi

PREFERRED_GPU=""
if [ -s "$GPU_MODE_FILE" ]; then
  read -r PREFERRED_GPU < "$GPU_MODE_FILE"
fi
GPU_MODES=()
case "$PREFERRED_GPU" in
  swiftshader|swiftshader_indirect|host)
    GPU_MODES+=("$PREFERRED_GPU")
    ;;
esac
for mode in swiftshader_indirect swiftshader host; do
  if [[ ! " ${GPU_MODES[*]} " == *" $mode "* ]]; then
    GPU_MODES+=("$mode")
  fi
done

BOOTED_MODE=""
for gpu_mode in "${GPU_MODES[@]}"; do
  EMU_LOG="$RUNNER_TEMP/crash1-api22-avd-warm-$gpu_mode.log"
  GLES_LOG="$RUNNER_TEMP/crash1-android22-gles2-smoke-$gpu_mode.log"
  rm -f "$EMU_LOG" "$GLES_LOG"
  echo "Trying API22 ARMv7 QEMU1 with GPU mode: $gpu_mode"

  adb kill-server >/dev/null 2>&1 || true
  timeout 15 adb start-server
  env LD_LIBRARY_PATH="$CRASH1_EMULATOR_LIBS" \
    ANDROID_QT_LIB_PATH="$CRASH1_LEGACY_QT_ROOT" \
    QT_QPA_PLATFORM_PLUGIN_PATH="$CRASH1_LEGACY_QT_ROOT/plugins" \
    QT_QPA_PLATFORM=offscreen \
    "$CRASH1_EMULATOR" \
    -engine classic -avd "$AVD_NAME" -port 5554 \
    -verbose -no-window -no-audio -no-boot-anim "${WIPE_DATA[@]}" \
    -no-snapshot-load -no-snapshot-save -gpu "$gpu_mode" \
    -qemu -cpu cortex-a8 > "$EMU_LOG" 2>&1 &
  EMU_PID=$!

  READY=0
  BOOTED=0
  for attempt in $(seq 1 60); do
    if adb devices | grep -q 'emulator-5554.*device'; then
      READY=1
      break
    fi
    if ! kill -0 "$EMU_PID" 2>/dev/null; then break; fi
    if grep -Fq "hanging thread 'QEMU1 main loop'" "$EMU_LOG" 2>/dev/null; then
      echo "QEMU1 main loop watchdog fired before ADB became available for $gpu_mode."
      break
    fi
    sleep 5
  done

  if [ "$READY" = 1 ]; then
    for attempt in $(seq 1 120); do
      if [ "$(timeout 10 adb -s emulator-5554 shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; then
        BOOTED=1
        break
      fi
      if ! kill -0 "$EMU_PID" 2>/dev/null; then break; fi
      if grep -Fq "hanging thread 'QEMU1 main loop'" "$EMU_LOG" 2>/dev/null; then
        echo "QEMU1 main loop watchdog fired before Android completed boot for $gpu_mode."
        break
      fi
      sleep 5
    done
  fi

  if [ "$BOOTED" = 1 ]; then
    SDK_VERSION="$(timeout 10 adb -s emulator-5554 shell getprop ro.build.version.sdk 2>/dev/null | tr -d '\r' || true)"
    ABI="$(timeout 10 adb -s emulator-5554 shell getprop ro.product.cpu.abi 2>/dev/null | tr -d '\r' || true)"
    GLES_VERSION="$(timeout 10 adb -s emulator-5554 shell getprop ro.opengles.version 2>/dev/null | tr -d '\r' || true)"
    CPUINFO="$(timeout 10 adb -s emulator-5554 shell cat /proc/cpuinfo 2>/dev/null | tr -d '\r' || true)"
    if [ "$SDK_VERSION" = "22" ] && [ "$ABI" = "armeabi-v7a" ] \
      && [[ "$GLES_VERSION" =~ ^[0-9]+$ ]] && [ "$GLES_VERSION" -ge 131072 ] \
      && echo "$CPUINFO" | grep -qi 'Features.*neon'; then
      if GLES_SMOKE_LOG="$GLES_LOG" bash "$GLES_SMOKE"; then
        BOOTED_MODE="$gpu_mode"
        break
      fi
    else
      echo "Guest validation failed: sdk=$SDK_VERSION abi=$ABI gles=$GLES_VERSION"
    fi
  fi

  echo "QEMU1/GLES2 validation failed for GPU mode: $gpu_mode"
  tail -n 250 "$EMU_LOG" || true
  stop_emulator
done

if [ -z "$BOOTED_MODE" ]; then
  echo "No tested QEMU1 GPU mode produced a working API22 ARMv7 GLES2 context." >&2
  exit 1
fi

printf '%s\n' "$BOOTED_MODE" > "$GPU_MODE_FILE"
sed -i "s/^hw.gpu.mode=.*/hw.gpu.mode=$BOOTED_MODE/" "$AVD_DIR/config.ini"
timeout 10 adb -s emulator-5554 shell settings put global device_provisioned 1
timeout 10 adb -s emulator-5554 shell settings put secure user_setup_complete 1
adb -s emulator-5554 shell getprop ro.opengles.version
stop_emulator

test -s "$AVD_DIR/userdata-qemu.img"
test "$(cat "$GPU_MODE_FILE")" = "$BOOTED_MODE"

if [ "$CACHE_HIT" = "true" ] && [ "$CACHE_REPAIRED" != "true" ] \
  && [ "$PREFERRED_GPU" != "$BOOTED_MODE" ]; then
  gh api --method DELETE "repos/$GITHUB_REPOSITORY/actions/caches?key=$CACHE_KEY&ref=$GITHUB_REF"
  echo "cache-repaired=true" >> "$GITHUB_OUTPUT"
else
  echo "cache-repaired=false" >> "$GITHUB_OUTPUT"
fi
echo "gpu-mode=$BOOTED_MODE" >> "$GITHUB_OUTPUT"
echo "CRASH1_API22_ARMV7_QEMU1_GLES2_AVD_WARMED gpu=$BOOTED_MODE"
