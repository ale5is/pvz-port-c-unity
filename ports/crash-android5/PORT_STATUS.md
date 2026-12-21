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
- Host-side C test covers black, red, green, blue, white, STP-only conversion, a strided 2x2 VRAM sub-rectangle, ARGB8888 BGRA byte layout, and PS1 GPUSTAT display-mode widths (256/320/368/512/640) plus 240/480-line modes.
- Presenter converts and uploads only the selected display rectangle, rather than converting/uploading all 512K VRAM pixels every frame; the full 1 MiB staging allocation and 16-bit texture capacity remain reserved for maximum-size display regions.
- 4:3 viewport fitting preserves PS1 aspect on portrait and landscape surfaces, with host tests for 800x600, 1080x2400, and 2400x1080.
- PS1 GPUSTAT display-mode helper mirrors the upstream width/height mapping, including 256/320/368/512/640 and 240/480-line modes.
- A pinned PS1Recomp ABI compile test asserts `sizeof(Color16)==2`, `offsetof(raw)==0`, and compiles a call to the new packed-rectangle GLES2 presenter.
- GLES2 API exposes full-VRAM RGB565, tightly packed display-rectangle RGB565, and tightly packed ARGB8888 frame presentation. The rectangle path is intended for a mutex-protected PS1Recomp snapshot copy; ARGB8888 is intended for PSXRecomp's CPU software renderer and swaps little-endian BGRA bytes in the fragment shader.
- Android JNI bridge exposes initialization, resize, clear, RGB565 VRAM presentation, ARGB8888 frame presentation, shutdown, and EGL context-loss reset.
- Minimal Java `GLSurfaceView` app requests GLES2 and toggles between a synthetic PS1 RGB565 VRAM pattern and a synthetic PSXRecomp-style ARGB8888 software frame; it is a renderer probe, not a game.
- Gradle app is configured for minSdk 22, targetSdk 28, and `armeabi-v7a` only.
- GitHub Actions workflow configures NDK 27.2.12479018 + CMake 3.22.1, builds the shared library, compiles C++20 smoke and a real adapter against pinned PS1Recomp `Color16` headers for ARMv7/API22, checks all C API exports, builds a debug APK, checks the packaged ARMv7 `.so`, and publishes the APK artifact.
- Research records and upstream commit/license pins are committed under `docs/`.

## Validation evidence

- **PASS:** host C11 conversion/viewport test compiled with `cc -std=c11 -Wall -Wextra -Werror`; six pixel-color assertions, a strided 2x2 rectangle, and portrait/landscape 4:3 viewport cases are covered.
- **PASS:** Workflow run 44 passed the host conversion/viewport test, NDK API22 configure, ARMv7 native build, C++20 ARMv7 compile, symbol check, Gradle APK build, APK ABI verification and artifact upload. Follow-up CI now checks the stricter ELF header assertions, GPUSTAT dimension cases, packed-rectangle export, and the actual pinned PS1Recomp `Color16` ABI adapter.
- **FAIL / FIXED IN FOLLOW-UP:** first APK attempt found one remaining `JavaVersion.VERSION_8` enum in `targetCompatibility`; both source/target are now `VERSION_1_8`, and a fresh APK workflow run is pending.
- **FAIL / FIXED IN FOLLOW-UP:** first NDK workflow attempt failed because `setup-android@v3` requested the removed SDK `tools` package; upgraded to `@v4`.
- **FAIL / FIXED IN FOLLOW-UP:** second attempt exposed that `CMAKE_SYSTEM_VERSION` is `1` in this NDK toolchain rather than the API level; CMake now parses `ANDROID_PLATFORM`/`CMAKE_ANDROID_API` instead.
- **PASS:** GitHub Actions NDK configure and `armeabi-v7a` shared-library compile passed on workflow runs 28, 30, 32 and 44.
- **PASS:** C++20 smoke source compiled for `armv7a-linux-androideabi22` in run 44; this validates the NDK's C++20 headers/compiler, not the full PS1Recomp runtime.
- **PASS:** Latest APK artifact `crash-android5-api22-armv7-probe` (workflow run 77, artifact ID `17490395202`, expires 2027-01-04) contains `app-debug.apk` built from commit `fe929fd`. Package includes `classes.dex`, `AndroidManifest.xml`, and `lib/armeabi-v7a/libcrash_android5_gles2.so` (15,448 bytes). The Activity toggles between RGB565 VRAM and ARGB8888 software-frame patterns.
- **PASS:** Extracted native library reports `ELF32`, `Machine: ARM`, EABI5, Android API 22. Dynamic dependencies are only Android system libraries (`libGLESv2.so`, `liblog.so`, `libm.so`, `libdl.so`, `libc.so`); no desktop GL library is required. All seven JNI bridge methods and nine public GLES2 C API functions are exported. APK SHA-256: `a4f802f661721d4064827c2e655ef973a66e0ce582356397ed258336c0055f55`. This is a renderer probe app, not a game.
- **NOT RUN:** EGL shader compile/link on a real device.
- **NOT RUN:** Mali-450 device validation, frame pacing, CPU/RSS measurement, audio, controller, and real EGL context-loss behavior.
- **NOT IMPLEMENTED:** complete game runtime, full game launcher, disc reader integration, audio backend, touch UI, and gamepad mapping. The Java Activity is only the GLES2 probe.

## Current base decision

- Prototype the Crash 1 runtime path against **PS1Recomp/ps1-recomp** (GPLv3) after confirming ARMv7 compilation of generated Crash 1 C++ and runtime.
- Its CPU software rasterizer writes a PS1 VRAM image; the new GLES2 presenter is intended to display that image.
- Keep C1 as read-only research until license permission is explicit.
- Crash 2 Recomp remains read-only until its own licensing is clarified. Crash 3's game project has an MIT `LICENCE`, but the shared PSXRecomp framework is PolyForm Noncommercial 1.0.0; the combined project is not MIT-only.
- The existing dguillot PSXRecomp Android framework is now the strongest common Android host candidate: it has SDL3/Java Android integration and a CPU software renderer, but its published app/overlay pipeline is arm64-only. Its software frame is ARGB8888, now supported by this GLES2 presenter. A proposed patch set for the ARMv7 runtime ABI, overlay compiler target, Gradle ABI filters/cache path and software-renderer game config is saved under `ports/crash-android5/patches/`; it has not been applied to upstream or full-build validated. Its license is PolyForm Noncommercial 1.0.0.
- The MIT CrashBandicoot-Launcher Android host is a useful lifecycle/audio/input reference but targets API 26, ES3+, and .NET 10/CoreCLR, so it is not directly suitable for this target.

## Immediate next engineering gates

1. Install the current probe APK on Android 5.1/Mali-450 and validate both RGB565 VRAM and ARGB8888 frame modes, orientation and context recreation.
2. Port the dguillot PSXRecomp Android framework's arm64-only ABI and AOT overlay paths to armeabi-v7a/API22, initially with AOT overlays disabled if necessary.
3. Bring up the CPU software renderer through `crash5_gles2_present_argb8888()` and profile it on the target device.
4. Test Crash 2/3 game projects from the user's own discs; evaluate Crash 1 in the same framework against the PS1Recomp-specific path.
4. Cross-compile PS1Recomp's generated Crash 1 C++ and runtime for ARMv7; isolate x86-only `REG_RIP`/`REG_EFL` write-guard code.
5. Port PS1Recomp's SDL2/OpenGL 3.3 window/output path to Android SDL2 + GLES2.
6. Only after these gates pass, generate and run Crash 1 using the user's own disc; then evaluate Crash 2 and Crash 3 against the same runtime.
