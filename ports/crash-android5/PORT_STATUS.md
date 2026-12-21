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
- PS1 1:5:5:5 to GLES2 RGBA 5:5:5:1 conversion; output alpha is forced opaque because PS1 STP is not display alpha.
- CPU upload staging buffer is 1 MiB (1024x512 x 16-bit); GLES2 texture is 1 MiB at the same packed format.
- Host-side C test covers black, red, green, blue, white, and STP-only pixel conversions.
- GitHub Actions workflow configures NDK 27.2.12479018, `armeabi-v7a`, API 22, builds the shared library, and checks exported symbols.
- Research records and upstream commit/license pins are committed under `docs/`.

## Validation evidence

- **PASS:** host C11 pixel-packing test compiled with `cc -std=c11 -Wall -Wextra -Werror` and all 6 assertions passed.
- **NOT RUN:** Android NDK CMake build. No successful workflow run was returned during this session.
- **NOT RUN:** EGL shader compile/link on a real device.
- **NOT RUN:** Mali-450 device validation, frame pacing, CPU/RSS measurement, audio, controller, lifecycle, APK packaging.
- **NOT IMPLEMENTED:** complete game runtime, launcher/activity, disc reader integration, audio backend, touch UI, gamepad mapping.

## Current base decision

- Prototype the Crash 1 runtime path against **PS1Recomp/ps1-recomp** (GPLv3) after confirming ARMv7 compilation of generated Crash 1 C++ and runtime.
- Its CPU software rasterizer writes a PS1 VRAM image; the new GLES2 presenter is intended to display that image.
- Keep C1 as read-only research until license permission is explicit.
- Treat Crash 2 Recomp as read-only until licensing is clarified. Audit the MIT-licensed c3-recomp and its PSXRecomp runtime separately.
- The MIT CrashBandicoot-Launcher Android host is a useful lifecycle/audio/input reference but targets API 26, ES3+, and .NET 10/CoreCLR, so it is not directly suitable for this target.

## Immediate next engineering gates

1. Get the NDK workflow to return a green ARMv7/API22 build; resolve any compiler/linker errors.
2. Add a small Android host that creates an EGL ES2 context and calls the presenter.
3. Validate the PS1 packed pixel conversion and display rectangle orientation with a deterministic test image on device.
4. Cross-compile PS1Recomp's generated Crash 1 C++ and runtime for ARMv7; isolate x86-only `REG_RIP`/`REG_EFL` write-guard code.
5. Port PS1Recomp's SDL2/OpenGL 3.3 window/output path to Android SDL2 + GLES2.
6. Only after these gates pass, generate and run Crash 1 using the user's own disc; then evaluate Crash 2 and Crash 3 against the same runtime.
