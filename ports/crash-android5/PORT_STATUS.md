# Port status — Crash trilogy / Android 5.1

Last updated: 2026-12-21

## Target

- Android 5.1 / API 22
- `armeabi-v7a` (32-bit ARM)
- Mali-450
- OpenGL ES 2.0 / GLSL ES 1.00
- 1 GiB device class; no minimum RAM claim until measured

## Implemented in this branch

- NDK CMake target constrained to `armeabi-v7a` and API 22+.
- Minimal GLES2 color shader/triangle probe.
- PS1 1024x512 VRAM texture presenter.
- PS1 1:5:5:5 to GLES2 RGB565 conversion; green is expanded to 6 bits and STP is discarded.
- CPU upload staging buffer is 1 MiB (1024x512 x 16-bit); GLES2 texture upload uses a 16-bit RGB565 format. Actual GPU allocation size is implementation-dependent.
- Host-side C test covers black, red, green, blue, white, STP-only conversion, and a strided 2x2 VRAM sub-rectangle.
- Presenter converts and uploads only the selected display rectangle, rather than converting/uploading all 512K VRAM pixels every frame; the full 1 MiB staging allocation and 16-bit texture capacity remain reserved for maximum-size display regions.
- 4:3 viewport fitting preserves PS1 aspect on portrait and landscape surfaces, with host tests for 800x600, 1080x2400, and 2400x1080.
- Android JNI bridge exposes initialization, resize, clear, VRAM presentation, shutdown, and EGL context-loss reset.
- Minimal Java `GLSurfaceView` app requests GLES2 and displays a synthetic PS1 VRAM color-bar pattern; it is a renderer probe, not a game.
- Gradle app is configured for minSdk 22, targetSdk 28, and `armeabi-v7a` only.
- GitHub Actions workflow configures NDK 27.2.12479018 + CMake 3.22.1, builds the shared library, compiles a C++20 smoke object for ARMv7/API22, builds a debug APK, checks the packaged ARMv7 `.so`, and publishes the APK artifact.
- Research records and upstream commit/license pins are committed under `docs/`.

## Validation evidence

- **PASS:** host C11 conversion/viewport test compiled with `cc -std=c11 -Wall -Wextra -Werror`; six pixel-color assertions, a strided 2x2 rectangle, and portrait/landscape 4:3 viewport cases are covered.
- **PASS:** GitHub Actions host pixel conversion test passed on the first probe workflow; the latest workflow also passes its host test, NDK configure, ARMv7 native build and symbol check.
- **FAIL / FIXED IN FOLLOW-UP:** first APK attempt found one remaining `JavaVersion.VERSION_8` enum in `targetCompatibility`; both source/target are now `VERSION_1_8`, and a fresh APK workflow run is pending.
- **FAIL / FIXED IN FOLLOW-UP:** first NDK workflow attempt failed because `setup-android@v3` requested the removed SDK `tools` package; upgraded to `@v4`.
- **FAIL / FIXED IN FOLLOW-UP:** second attempt exposed that `CMAKE_SYSTEM_VERSION` is `1` in this NDK toolchain rather than the API level; CMake now parses `ANDROID_PLATFORM`/`CMAKE_ANDROID_API` instead.
- **PASS:** GitHub Actions NDK configure and `armeabi-v7a` shared-library compile passed on workflow runs 28, 30, 32 and 44.
- **PASS:** C++20 smoke source compiled for `armv7a-linux-androideabi22` in run 44; this validates the NDK's C++20 headers/compiler, not the full PS1Recomp runtime.
- **PASS:** Gradle assembled a debug APK and the workflow verified `lib/armeabi-v7a/libcrash_android5_gles2.so` inside it (run 32, commit `53472f4`). The artifact is an earlier probe build, before the later RGB565 and 4:3 viewport refinements; the current branch's updated APK is being rebuilt.
- **PASS:** workflow artifact `crash-android5-api22-armv7-probe` (artifact ID `17486549320`, expires 2027-01-04) contains `app-debug.apk`; inspected ZIP contents show `classes.dex`, `AndroidManifest.xml`, and `lib/armeabi-v7a/libcrash_android5_gles2.so` (11,964 bytes). This is a probe app, not a game.
- **NOT RUN:** EGL shader compile/link on a real device.
- **NOT RUN:** Mali-450 device validation, frame pacing, CPU/RSS measurement, audio, controller, and real context-loss behavior.
- **NOT IMPLEMENTED:** complete game runtime, full game launcher, disc reader integration, audio backend, touch UI, and gamepad mapping. The Java Activity is only the GLES2 probe.

## Current base decision

- Prototype the Crash 1 runtime path against **PS1Recomp/ps1-recomp** (GPLv3) after confirming ARMv7 compilation of generated Crash 1 C++ and runtime.
- Its CPU software rasterizer writes a PS1 VRAM image; the new GLES2 presenter is intended to display that image.
- Keep C1 as read-only research until license permission is explicit.
- Crash 2 Recomp remains read-only until its own licensing is clarified. Crash 3's game project has an MIT `LICENCE`, but the shared PSXRecomp framework is PolyForm Noncommercial 1.0.0; the combined project is not MIT-only.
- The newer PSXRecomp software renderer + SDL2 streaming-texture present path is a promising separate Crash 2/3 Android route, but its desktop GL source is still compiled and must be stubbed/guarded for an API22 GLES2-only build. Its shared framework license is PolyForm Noncommercial 1.0.0.
- The MIT CrashBandicoot-Launcher Android host is a useful lifecycle/audio/input reference but targets API 26, ES3+, and .NET 10/CoreCLR, so it is not directly suitable for this target.

## Immediate next engineering gates

1. Get the latest RGB565/4:3 build workflow green and publish its updated API22 ARMv7 probe APK.
2. Install the probe APK on Android 5.1/Mali-450 and validate EGL ES2 shader compile/link and display orientation.
3. Replace the synthetic color bars with an actual PS1Recomp VRAM snapshot only after cross-compiling the runtime.
4. Cross-compile PS1Recomp's generated Crash 1 C++ and runtime for ARMv7; isolate x86-only `REG_RIP`/`REG_EFL` write-guard code.
5. Port PS1Recomp's SDL2/OpenGL 3.3 window/output path to Android SDL2 + GLES2.
6. Only after these gates pass, generate and run Crash 1 using the user's own disc; then evaluate Crash 2 and Crash 3 against the same runtime.
