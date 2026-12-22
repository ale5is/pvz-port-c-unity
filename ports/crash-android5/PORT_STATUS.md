# Port status — Crash trilogy / Android 5.1

Last updated: 2026-12-21

## Target device

- Android 5.1 / API 22
- `armeabi-v7a` (32-bit ARM)
- Mali-450 / GLES2 / GLSL ES 1.00
- 1 GiB device class; no minimum-RAM or FPS claim until measured on hardware

## Current branch implementation

- Standalone Android NDK CMake target for `armeabi-v7a`, API22.
- Minimal GLES2 shader/triangle probe.
- PS1 1024x512 VRAM presenter with PS1 1:5:5:5 to GLES2 RGB565 conversion; STP is discarded for display output.
- Packed display-rectangle presenter to avoid converting/uploading the full VRAM every frame.
- ARGB8888 presenter for the CPU software renderer output used by PSXRecomp; little-endian BGRA bytes are restored to RGB in a GLSL ES 1.00 shader.
- 4:3 viewport fit and PS1 GPUSTAT display-mode dimension mapping.
- JNI bridge for initialize, resize, clear, RGB565 presentation, ARGB8888 presentation, context loss and shutdown.
- Minimal Java `GLSurfaceView` probe app toggles synthetic RGB565 VRAM and ARGB8888 frame patterns. This is a graphics probe, not a game launcher or game port.
- GitHub Actions builds the API22 ARMv7 shared library and APK, compiles a C++20 smoke object and the pinned PS1Recomp `Color16` adapter.

## Validation evidence

### Workflow run 77

[Run 77](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50920173153) completed successfully for commit `fe929fdd51a593c6c7363a9617a385cac0349a90`.

- **PASS:** host C pixel/viewport test, including ARGB8888 little-endian byte-layout assertion.
- **PASS:** NDK API22 configure and ARMv7 native GLES2 shared-library build.
- **PASS:** C++20 ARMv7 smoke object compile.
- **PASS:** pinned PS1Recomp `Color16` adapter compile.
- **PASS:** Gradle debug APK build and ARMv7 library packaging.
- **PASS:** downloaded APK inspection previously confirmed ELF32 / ARM / EABI5 and Android API22; dynamic dependencies were Android system libraries including GLESv2, with no desktop GL dependency.
- **LIMITATION:** the run-77 workflow's symbol loop checked the eight pre-ARGB C exports. It did not check `present_argb8888` or the seven JNI exports. The artifact contains the ARGB presenter implementation, but those exports were not independently asserted by run 77.
- **ARTIFACT:** `crash-android5-api22-armv7-probe`, artifact ID `17490395202`, APK SHA-256 `a4f802f661721d4064827c2e655ef973a66e0ce582356397ed258336c0055f55`. The artifact is a probe APK, not a game.

### New CI checks — not yet validated by a run

The current branch workflow now checks all nine C API exports and all seven JNI exports, extracts the library from the packaged APK, verifies ELF32/ARM, requires `libGLESv2.so`, and rejects desktop GL/GLES3 dynamic dependencies. These additional checks have been committed but **no successful workflow run for this updated workflow has been observed yet**.

## Crash 2 ARMv7 runtime build — PASS (2026-12-21)

[GitHub Actions run 50927085701](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50927085701) completed successfully.

- ARMv7 fiber backend patch applied to the pinned PSXRecomp framework.
- QEMU ARMv7 context-switch test passed: repeated yields/resumes, VFP d8-d15 preservation, FPSCR rounding-mode preservation, stack alignment and current-fiber handle.
- Pinned OpenBIOS generated successfully with the host emitter.
- Full Android runtime CMake configure passed for `armeabi-v7a`, API22, SDL3, Vulkan disabled and software renderer forced.
- Full runtime compiled through **388/388** build steps; `libmain.so` linked successfully. The follow-up run [50928991720](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50928991720) also passed with the explicit SDL `opengles2` renderer hint and all current ARMv7 renderer/fiber patch checks.
- `llvm-readelf` verified `libmain.so` is ELF32 / ARM.

**Scope:** this is a stub-backed PSXRecomp runtime, not Crash 2 generated game code. It does not yet prove the Gradle APK, on-device TinyCC, disc import, gameplay, audio, frame pacing or Mali-450 behavior. The next gate is the complete patched Android build-tools + TinyCC + Gradle APK pipeline.

### TinyCC ARMv7 atomic ABI correction (2026-12-21)

The first full APK workflow reached the native toolchain build after the API22/ARMv7 app patch, framework runtime build and OpenBIOS generation had passed. TinyCC failed in `lib/stdatomic.c:103`: Clang's 32-bit ARM builtin signature for `__atomic_is_lock_free` takes `unsigned int`, while the pinned TinyCC source declared `unsigned long`.

The patch `ports/crash-android5/patches/tinycc-armv7-atomic-size.patch` changes the function and alias declarations to `__SIZE_TYPE__`. The Android project patch stages it as `tuning/patches/0203-armv7-atomic-size.patch`, and pinned `fetch-framework.sh` applies it idempotently before building TinyCC. Corrected full workflow `50929798881` has passed patch staging, upstream fetch/patch application, ARMv7 renderer/fiber patch application, QEMU fiber smoke and OpenBIOS generation. The complete Android toolchain build is running; APK assembly and verification have not yet run.

The corrected toolchain build passed, but the first Gradle APK attempt stopped at `:app:configureCMakeDebug[armeabi-v7a]`: the pinned Android app requested CMake `4.4.3`, which is not published in the runner's Android SDK package index. The app's CMake project has a `3.20` minimum, so the API22/ARMv7 port patch now pins Gradle to the available `3.22.1` SDK CMake already used by the native build-tools script. The failed run `50929798881` did **not** produce an APK; the new workflow re-checks the full pipeline with this consistent version.

## Full APK pipeline status

The first complete `build-tools.sh` attempt passed framework patches, QEMU fiber validation and OpenBIOS generation, then exposed a TinyCC ARM32 builtin-signature conflict in `lib/stdatomic.c`. A proposed patch changes the `__atomic_is_lock_free` parameter type from `unsigned long` to `size_t`, matching Clang's ARMv7 builtin signature; it is now staged by `fetch-framework.sh` as patch 0203 and included in the build stamp.

The corrected full APK workflow is running at [run 50929000619](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50929000619). **No Crash 2 APK has been produced yet.**

### GLES3 link dependency found by independent APK inspection

The first full APK passed its CI checks, but independent `readelf -d` inspection found `libmain.so` still had `NEEDED libGLESv3.so`. The runtime template's Android link line hard-coded `GLESv3` even when the ARMv7 build forced the software renderer and SDL presenter to GLES2. The APK had only GLES2 GL entry points, but retaining a GLES3 loader dependency is an unnecessary compatibility risk for Mali-450/API22.

The ARMv7 renderer patch now changes that direct dependency to `GLESv2`. CI asserts the patched runtime CMake links GLESv2 (and not GLESv3), and the APK verification rejects `libGLESv3.so` in `libmain.so` dynamic dependencies. The earlier APK is a successful build artifact but is **not** the final Mali-450 candidate until the corrected APK passes this stricter audit.

## Research conclusions

### Crash 1

Preferred technical candidate: [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp), pinned in the audit at `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`. GPLv3. The CPU PS1 rasterizer is a good match for a GLES2 framebuffer presenter, but the full runtime is not yet ARMv7/Android-ready.

Confirmed blockers are documented in [PS1Recomp ARMv7 blockers](../../docs/ps1recomp-armv7-blockers.md):
- x86-only `REG_RIP` / `REG_EFL` write-guard code is compiled unconditionally even though the feature is opt-in.
- Runtime CMake requires desktop OpenGL and always compiles a GL3.3 renderer.
- The exposed display snapshot pointer has no reader lock; add a locked-copy API before using it across the game/render threads.
- Complete runtime and generated Crash 1 C++ have not been cross-compiled for ARMv7.

### Crash 2

[Crash2Recomp-Android](https://github.com/chromirked/Crash2Recomp-Android) is a real Android-specific project, but its published requirements are Android 9/API28+, ARM64 only. Its Gradle configuration uses `minSdk 28`, `arm64-v8a`, and `aarch64-linux-android28-clang`. It builds game code/tools on-device and documents about 3 GB temporary build space. It is **not compatible with this API22/ARMv7 target as published**. Lowering minSdk alone is insufficient.

### Crash 3

[alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp](https://github.com/alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp) is a PSXRecomp desktop project with Windows/Linux/macOS packages, Vulkan enabled and OpenGL game configuration. It is not an Android port. Its own project license is PolyForm Noncommercial 1.0.0; framework files retain their upstream license.

[Westseax/Crash3-Warped-Recompiled](https://github.com/Westseax/Crash3-Warped-Recompiled) is a separate RecompOne/MIT PC project, also not an Android port. Do not mix its runtime with PSXRecomp.

## Proposed patch set

- `ports/crash-android5/patches/psxrecomp-android-armv7.patch`: proposed ARMv7 overlay ABI and NDK target support.
- `ports/crash-android5/patches/psxrecomp-game-template-armv7.patch`: proposed API22 / armeabi-v7a Gradle configuration and default software renderer selection.
- `ports/crash-android5/patches/psxrecomp-armv7-force-software-renderer.patch`: proposed runtime guard against saved/CLI renderer overrides on ARMv7.

These are proposed patches only. They have not been applied to upstream or validated with a full Android framework build. The additional renderer guard is needed because the pinned Android runtime accepts renderer overrides from settings/launcher/CLI; `game.toml = software` alone does not prevent a saved OpenGL choice. The framework links GLESv3 and compiles its ES3-level GL renderer, while the Android manifest advertises GLES2 and the SDL software-present path. The proposed guard forces software on ARMv7 after settings/CLI parsing. The overlay compiler explicitly skips the host interpreter-architecture rejection for Android cross-builds because Android shards are checked on-device; do not add an unnecessary host-ctypes workaround.

## Not yet tested / implemented

- Real EGL/GLES2 shader compile/link on the Mali-450.
- APK install and launch on Android 5.1.
- Orientation, pause/resume and actual EGL context-loss recreation on device.
- CPU/RSS/frame-time/audio/controller measurements.
- Complete PS1Recomp runtime ARMv7 build.
- Generated Crash 1 C++ ARMv7 build.
- PSXRecomp Android framework port from ARM64/API28 to ARMv7/API22.
- Crash 2 or Crash 3 game boot on the target phone.
- Shared Android lifecycle, audio and touch/gamepad host.

## Next engineering gates

1. Install and validate the current probe APK on the actual Android 5.1/Mali-450 device.
2. Cross-compile the complete PS1Recomp runtime with stub generated output after guarding its x86 write-guard and splitting out desktop OpenGL.
3. Add a locked PS1 display-VRAM snapshot copy before connecting the real GPU frame.
4. In parallel, port the Crash2Recomp-Android / PSXRecomp Android build chain from API28/ARM64 to API22/ARMv7; verify overlays and runtime libraries, not just the Gradle ABI filter.
5. Bring up Crash 2 first, then Crash 3 using a matching PSXRecomp revision.
6. Generate Crash 1 from the user's own disc and validate it separately on PS1Recomp.
