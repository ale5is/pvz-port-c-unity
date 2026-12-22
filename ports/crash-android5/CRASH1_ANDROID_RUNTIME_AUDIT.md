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
4. The host uses SDL2. The Android app must use the matching SDL2 Java `SDLActivity` template and load `libSDL2.so` before `libmain.so`; do not reuse the SDL3 Crash 3 Activity or native library.
5. The x86-64 Linux write guard in `main_host.cpp` uses `REG_RIP`/`REG_EFL`, `ucontext`, `mprotect`, and `execinfo`. These diagnostics must remain desktop-only; the Android build must compile harmless no-op guard functions.
6. Runtime startup reads a config path and its CUE/BIN paths. Android must copy the user-owned CUE/BIN into app-private storage and provide a config whose paths resolve there. The generated Crash 1 C++ must be produced from the same user-owned disc before packaging.

## ARMv7 write-guard patch

The `ps1recomp-armv7-write-guard.patch` isolates the x86-only guard implementation and supplies no-op functions on other targets. Review found that the original patch left `execinfo.h` unguarded and included it twice, and that a separate `PS1_STALL_SAMPLE` watchdog also called `backtrace()`/`backtrace_symbols()` outside the guard. The corrected patch places the sole `execinfo.h`, `sys/mman.h`, and `ucontext.h` includes inside `#if defined(__x86_64__) && defined(__linux__)`, removes the duplicate include, and guards both write-watch and stall-sampler diagnostics. The audit workflow asserts that all architecture-specific headers and calls remain inside the x86-64 Linux guard.

This fixes the architecture-specific compile blocker. The GLES2 renderer and Android shared-library CMake changes are now in the second patch, but neither patch has yet passed an Android NDK build.

## Recommended port sequence

1. Pass the pinned upstream patch-application audit, including the x86-only header and `backtrace` call checks.
2. The Android GLES2 presenter is implemented in `psxrecomp-android5-gles2.patch`: Android selects an SDL2 `opengles2` accelerated renderer, converts only the active PS1 display rectangle from 5551 to RGBA32, and uploads at most 640x480. It uses nearest-neighbor scaling and the existing centered 4:3 viewport. The corrected context-bearing patch now passes local apply and placement checks against the pinned upstream tree; a fresh NDK run and device test are pending.
3. The same patch also gates the BIOS stack trace (`bios.cpp`), GPU GP0 trace (`gpu.cpp`), and generated dispatch stack trace (`ps1Recomp` emitter) so the real generated Crash 1 C++ will not reintroduce `execinfo.h` on ARM. The dispatch-emitter unit test now asserts that its generated host-stack call remains inside the x86-64 Linux guard, and the workflow statically checks all affected sites. It enables C for SDL2's C sources, fetches pinned SDL2 2.30.12 as a shared library, forces GLES support and disables Vulkan for API 22, omits desktop `find_package(OpenGL)` on Android, selects the GLES2 renderer source, and builds `libmain.so` as a shared target. Android startup now resolves `game.toml` from SDL's app-private Pavo/Crash1 directory because SDLActivity does not provide desktop command-line arguments. Desktop SDL2/OpenGL behavior remains in the non-Android branch.

**Previous native build superseded:** GitHub Actions run [#50951252959](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50951252959) completed the NDK compile and ELF checks, producing `libmain.so` and `libSDL2.so` for `armeabi-v7a` / API 22. A subsequent source-level audit found that zero-context hunks in `main_host.cpp` could be placed inside the wrong function even though the build passed. Do not use that artifact as a valid Crash 1 runtime. The patch has been regenerated with context-bearing hunks for the Android entrypoint and SDL event handlers, and the workflow now checks that `SDL_GetPrefPath` is inside `main()`, the default `game.toml` assignment follows its declaration, and desktop-only `SDL_GL_GetCurrentWindow()` calls are guarded. A fresh NDK run is required before accepting the native artifact. The previous artifact digest was `030cbb40303f3e6275ccbaa4f651fb135ba7ac35db16a8fd20f2be1e4fd69caf` and is superseded.
4. Use SDL2's matching Android Java project template at a pinned SDL2 release; package only `armeabi-v7a`, API 22, and GLES2. Store configs, CUE/BIN, saves, and cards under SDL's writable Android internal-storage path, never beside `libmain.so`.
5. Build a stub-backed API22/ARMv7 APK first. Inspect `libmain.so`, `libSDL2.so`, ELF32/ARM dependencies, manifest SDK/GL declarations, and absence of OpenGL desktop/GLES3/Vulkan/AAudio requirements.
6. With the user's own Crash 1 disc, run `tools/regen_crash.sh --recomp` on a host, compile the resulting `recompiled_out.cpp` for ARMv7, and package its matching runtime config. Never commit the disc, generated proprietary game code, or extracted assets.
7. Install and validate on the Mali-450 device: boot, first level, controls, audio, saves/cards, frame pacing, RAM, and thermal behavior. Do not promise 60 FPS before measuring it.

## License and limits

PS1Recomp declares GPLv3. Preserve its notices and review obligations before redistribution. The target is Android 5.1/API22, ARMv7 `armeabi-v7a`, GLES2, Mali-450, and 1 GiB RAM. No physical-device validation has been performed for this runtime.
