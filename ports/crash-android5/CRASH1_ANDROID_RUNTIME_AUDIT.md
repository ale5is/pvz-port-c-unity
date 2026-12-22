# Crash 1 Android 5.1 / ARMv7 runtime audit

Updated 2026-12-22. This is a separate runtime port from Crash 2 and Crash 3; do not assume their PSXRecomp frameworks or SDL major versions are interchangeable.

## Pinned source and game pipeline

- Runtime/recompiler: [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp), audited at `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`.
- Game: Crash Bandicoot 1 USA, serial `SCUS-94900`.
- The upstream README documents this title as validated on desktop and describes the pipeline as user-owned disc image → `ps1Analyzer` → `ps1Recomp` → generated `recompiled_out.cpp` → native runtime.
- The example config is `configs/examples/crash.toml`; it references a user-supplied CUE/BIN pair and `exe_path`. The generator script `tools/regen_crash.sh --recomp` requires that disc locally and emits game-specific C++.
- The runtime implements BIOS HLE; this Crash 1 path does not require shipping a retail BIOS image.
- The repository contains the stub runtime source, not a generated Crash 1 `recompiled_out.cpp`. A CI stub build is not a playable Crash 1 build.

## Confirmed Android blockers

1. `ps1Runtime/CMakeLists.txt` unconditionally requires SDL2 and desktop OpenGL, and always links `OpenGL::GL`.
2. `renderer_opengl.cpp` uses GLSL `#version 330 core`, desktop `SDL_opengl.h`, VAOs, 32-bit element indices, and `GL_UNSIGNED_SHORT_1_5_5_5_REV`. This cannot run as-is on Mali-450 GLES2 / GLSL ES 1.00.
3. `ps1Runtime` is currently an executable, not an Android JNI shared library named `libmain.so`.
4. The host uses SDL2. The Android app uses the matching SDL2 Java `SDLActivity` template and loads `libSDL2.so` before `libmain.so`; do not reuse the SDL3 Crash 3 Activity or native library.
5. The x86-64 Linux write guard in `main_host.cpp` uses `REG_RIP`/`REG_EFL`, `ucontext`, `mprotect`, and `execinfo`. These diagnostics must remain desktop-only; the Android build must compile harmless no-op guard functions.
6. Runtime startup reads `[disc].exe_path`, `[disc].cue_path`, optional `[paths]`, `[memory_init]`, `[bss_mirrors]`, and `[timing]` from `game.toml`. The Crash 1 SDL2 bootstrap copies the user's CUE, every referenced track, and matching `.boot.exe` into app-private storage. `prepare_android_game_config.py` rewrites only the two `[disc]` paths in the full analyzer-generated TOML, preserving all other runtime configuration. The generated Crash 1 C++ and `.boot.exe` must come from the same user-owned disc before a playable APK can be packaged.

## ARMv7 write-guard patch

The `ps1recomp-armv7-write-guard.patch` isolates the x86-only guard implementation and supplies no-op functions on other targets. Review found that the original patch left `execinfo.h` unguarded and included it twice, and that a separate `PS1_STALL_SAMPLE` watchdog also called `backtrace()`/`backtrace_symbols()` outside the guard. The corrected patch places the sole `execinfo.h`, `sys/mman.h`, and `ucontext.h` includes inside `#if defined(__x86_64__) && defined(__linux__)`, removes the duplicate include, and guards both write-watch and stall-sampler diagnostics. The audit workflow asserts that all architecture-specific headers and calls remain inside the x86-64 Linux guard.

This fixes the architecture-specific compile blocker. The GLES2 renderer and Android shared-library CMake changes are in the second patch; the first NDK compile completed but its output was later invalidated by incorrect zero-context hunk placement, so only the corrected contextual patch may be accepted.

## Recommended port sequence

1. Pass the pinned upstream patch-application audit, including the x86-only header and `backtrace` call checks.
2. The Android GLES2 presenter is implemented in `psxrecomp-android5-gles2.patch`: Android selects an SDL2 `opengles2` accelerated renderer, converts only the active PS1 display rectangle from 5551 to RGBA32, and uploads at most 640x480. It uses nearest-neighbor scaling and the existing centered 4:3 viewport. The corrected context-bearing patch passes local apply/placement checks and the NDK API22/ARMv7 native build (run #50952961595); physical-device testing remains pending.
3. The same patch also gates the BIOS stack trace (`bios.cpp`), GPU GP0 trace (`gpu.cpp`), and generated dispatch stack trace (`ps1Recomp` emitter) so the real generated Crash 1 C++ will not reintroduce `execinfo.h` on ARM. The dispatch-emitter unit test now asserts that its generated host-stack call remains inside the x86-64 Linux guard, and the workflow statically checks all affected sites. It enables C for SDL2's C sources, fetches pinned SDL2 2.30.12 as a shared library, forces GLES support and disables Vulkan for API 22, omits desktop `find_package(OpenGL)` on Android, selects the GLES2 renderer source, and builds `libmain.so` as a shared target. Android startup now resolves `game.toml` from SDL's app-private Pavo/Crash1 directory because SDLActivity does not provide desktop command-line arguments. Desktop SDL2/OpenGL behavior remains in the non-Android branch.

**Corrected native build verified:** GitHub Actions run [#50952961595](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50952961595) on commit `acb6c18d` applied both patches, passed the new `main_host.cpp` placement assertions, and built `libmain.so` + `libSDL2.so` with NDK `28.2.13676358`, `armeabi-v7a`, API 22. Both libraries passed ELF32 / ARM / DYN checks; `libmain.so` depends on `libSDL2.so`. SDL2 links `libGLESv1_CM.so` and `libGLESv2.so` (the selected renderer is explicitly `opengles2`), OpenSLES, Android and log; no Vulkan, GLES3, desktop GL, or AAudio dependency is present. Corrected native artifact `crash1-android5-api22-armv7-native-stub` is 7,476,923 bytes (ZIP), SHA-256 `1892bf34e4d1ad739f34fa7c3fdc84a6253fa9b669c795dd3f7bcde610cfd95b`. The earlier run #50951252959 artifact remains superseded.
4. The SDL2 Android app shell is now in `crash1-sdl2-android/`: `BootstrapActivity` imports the user's CUE, all referenced tracks, and matching `.boot.exe` through SAF; `Crash1Activity` extends SDL2 `SDLActivity`; the manifest declares GLES2 and minSdk 22; and `game.toml` points into app-private `disc/`. It intentionally imports no BIOS because Crash 1 uses BIOS HLE.
5. The workflow packages the SDL2 Android project template with the ARMv7 native libraries and builds a stub-backed API22 APK. Corrected run [#50954648689](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50954648689) passed Gradle assembly and APK verification: package `com.pavo.crash1`, minSdk 22, targetSdk 28, GLES2 `0x20000`, ABI `armeabi-v7a`, and both `libSDL2.so` + `libmain.so` are present. The archive contains only the path-only `assets/game.toml`, not CUE/BIN/boot executable data. APK artifact `crash1-android5-api22-armv7-stub-debug-apk` is 1,311,473 bytes (ZIP), SHA-256 `deb1cef41b0ece93ab3130269e69f08760a1967a4497d1afb31dfa3d133c4213`. This is an installable **stub APK**, not a playable Crash 1 build; it has not been installed or tested on the Mali-450 device.
6. With the user's own Crash 1 disc, run `tools/regen_crash.sh --recomp` on a host, compile the resulting `recompiled_out.cpp` for ARMv7, and package its matching runtime config. Never commit the disc, generated proprietary game code, or extracted assets.
7. Install and validate on the Mali-450 device: boot, first level, controls, audio, saves/cards, frame pacing, RAM, and thermal behavior. Do not promise 60 FPS before measuring it.

## License and limits

PS1Recomp declares GPLv3. Preserve its notices and review obligations before redistribution. The target is Android 5.1/API22, ARMv7 `armeabi-v7a`, GLES2, Mali-450, and 1 GiB RAM. No physical-device validation has been performed for this runtime.
