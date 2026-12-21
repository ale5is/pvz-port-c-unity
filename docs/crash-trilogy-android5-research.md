# Crash Bandicoot 1–3: Android 5.1 / ARMv7 research

Audit date: 2026-12-21  
Target device class: Philips QM152E, Android 5.1 (API 22), ARMv7 / `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM.  
Scope: public source projects and architecture feasibility. No proprietary game data is included.

## Executive decision

Use **Crash 1 C1 as the first native-port feasibility base**, but do not copy its source into this repository until its licensing is clarified. Its public README reports 95% functionality, C11/C++17, and a strict 32-bit pointer-layout requirement. ARMv7 is also 32-bit, so the pointer-width constraint is compatible in principle. Its current PC platform layer is not GLES2-compatible: it uses desktop OpenGL fixed-function calls and SDL2/FluidSynth. The renderer needs a dedicated GLES2 backend rather than a simple build-flag change.

Treat **Crash 2 Recompiled** and **Crash 3 PSXRecomp** as separate recompilation/runtime research tracks. Their published build instructions do not establish Android API 22, ARMv7, or GLES2 support. Do not assume that a desktop recompilation can be cross-compiled unchanged.

PCSX-ReARMed is the performance/compatibility baseline: it explicitly contains optimizations for ARM-based CPUs. Successful PS1 emulation on the target device is strong evidence that the original games' workload is feasible, but it does not prove that a specific native renderer or recompilation will fit without adaptation.

## 1. Crash Bandicoot 1 — wurlyfox/c1

Repository: https://github.com/wurlyfox/c1  
Files inspected: `README.md`, `CMakeLists.txt`, `Makefile`, `src/main.c`, `src/gfx.c`, `src/pc/gfx/gl.c`, `src/pc/gfx/gl.h`, `src/pc/gfx/tex.c`, `src/pc/gfx/tex.h`, `src/pc/init.c`, `src/pc/time.c`, `src/pc/time.h`, `src/pc/pad.c`, `src/pad.c`, `src/pc/sound/audio.c`, `src/pc/sound/midi.c`, `src/common.h`, `doc/issues.md`, `doc/coding.md`, `doc/changelog.md`.

### Current state observed

- README reports **Code 100% ported / Functionality 95%** and describes the game as mostly playable.
- The 2026-12-19 changelog records an asset importer, level-warp view, April 1996 prototype-level support, PS1 build support, and audio fixes.
- PC builds are deliberately **32-bit only** because the game engine depends on 32-bit pointer layouts/arithmetic.
- The code is split between common game code and platform-specific `src/pc` / `src/psx` implementations.
- PC build dependencies include CMake 3.20+, C11/C++17, SDL2, desktop OpenGL 2.0+, and FluidSynth.
- The source has a PS1 build path requiring Psy-Q and a retail disc image; that path is not an Android port.

### Android compatibility blockers

1. **Renderer:** `src/pc/gfx/gl.c` includes desktop `GL/gl.h` / `SDL_opengl.h`. It uses fixed-function calls such as `glBegin/glEnd`, `glColor*`, `glVertex*`, `glTexEnv*`, `glEnableClientState`, `glVertexPointer`, `glColorPointer`, `glTexCoordPointer`, `glPolygonMode`, and `glBlendEquation`. GLES2 removes the fixed-function pipeline and client-state API. This requires a shader/VBO or client-array GLES2 backend, explicit per-primitive state handling, and shader equivalents for texture/color/blend behavior.
2. **Texture behavior:** the game converts PS1 5:5:5:1 and paletted texture data into RGBA texture atlases. Preserve nearest filtering and CLUT semantics. GLES2 texture-size/format limits must be queried at runtime; do not assume desktop texture limits.
3. **Memory:** `GLSetupPrims` allocates an 8 MiB primitive arena (`0x800000`). `src/pc/sound/audio.c` also has a 512 KiB PCM conversion buffer (`pcm_buf[0x80000]`), per-voice sample allocations, and mixer scratch buffers. These are concrete baseline allocations to include in the 1 GiB memory budget; the total working set still needs measurement.
4. **Audio:** SFX use SDL2 audio callbacks and a software sampler/mixer. MIDI uses FluidSynth and converts PSX VAB/SEQ data through an in-memory SF2 path. SDL2 Android audio is plausible, but FluidSynth must be built/tested for armeabi-v7a and its CPU/RAM cost measured. Do not silently drop music.
5. **Input:** current `src/pc/pad.c` maps keyboard keys only. Add SDL_GameController/joystick mapping and Android touch controls. Preserve PS1 button bit layout and tapped/held semantics in common `src/pad.c`.
6. **Timing:** `src/pc/time.c` uses `CLOCK_MONOTONIC_RAW` on Linux. Android timing should use a verified API-22-supported monotonic clock and preserve the original tick scale.
7. **Build system:** current CMake adds `-m32` on desktop Linux and calls `find_package(OpenGL REQUIRED)`. Android NDK already selects 32-bit ARM when `armeabi-v7a` is selected; remove desktop `-m32` flags for Android and link EGL/GLESv2 instead of desktop OpenGL. Keep CMake's Android toolchain in charge of ABI/sysroot.
8. **Extensions:** `CFLAGS_EXTENSIONS` defaults ON and brings ImGui/desktop GUI paths. First Android build should disable optional desktop extensions and keep the game runtime, then selectively port useful in-game tools only if needed.

### Licensing gate

No root `LICENSE` file was found in the inspected public C1 repository (GitHub contents lookup returned 404). Treat C1 source as **not cleared for copying, vendoring, or derivative redistribution** until the upstream owner provides an explicit license or permission. Continue public-source analysis and write an independently authored GLES2 backend/probe, but do not paste C1 game code into this repository yet.

## 2. Crash Bandicoot 2 — Zumbo06/Crash2Recomp

Repository: https://github.com/Zumbo06/Crash2Recomp

README findings:
- It translates Crash 2 to native code and runs it directly rather than emulating the game.
- The project labels itself work in progress, but says it is completable from start to finish with remaining minor sound/graphics issues.
- Published supported setup is Windows 64-bit, Windows 10 or later, and North American disc serial `SCUS-94154`.
- The launcher locally generates code from the user's disc image; no game data is distributed. It includes OpenBIOS, so its documented workflow does not require a PS1 BIOS.
- Direct developer build instructions use Python 3.11+, PySide6, and a bundled/retrieved PSXRecomp toolchain. The runtime includes SDL3 and OpenGL / Direct3D 12 options.
- Its `tuning/NOTES.md` documents that the supplied PSXRecomp CLI toolchain targets `x86_64-w64-windows-gnu` (MinGW-w64 + Clang), and that the project has Windows-specific bring-up work.

Decision: excellent reference for recompilation, overlays, timing, save states, and performance instrumentation. **Not an Android 5.1 build base yet.** Need separately audit PSXRecomp's compiler target, runtime platform abstractions, SDL3 Android support, generated C ABI assumptions, thread/audio/video dependencies, and whether an ARMv7 code-generation backend exists. Do not equate a cross-platform SDL runtime with a working ARMv7 recompilation toolchain.

## 3. Crash Bandicoot 3 — Purplesmaug96/c3-recomp

Repository: https://github.com/Purplesmaug96/c3-recomp

Files inspected: `README.md`, `CMakeLists.txt`, `game.toml`, `build.sh`.

Observed:
- It is a PSXRecomp-generated local build from the user's own disc and BIOS.
- Build uses CMake 3.20+, Ninja, a C/C++ compiler, and SDL3 fetched automatically.
- SDL3 is the default backend; SDL2 is an optional CMake selection.
- CMake sets C99/C++17, disables the PSXRecomp UI, uses BIOS stem SCPH1001, and selects OpenGL as the default renderer.
- `game.toml` identifies North American Crash 3 as `SCUS-94244`, with executable `SCUS_942.44`, load address `0x80010000`, and entry PC `0x800489F8`.
- The repo's README says input/generated/BIOS-generated directories contain data derived from user-supplied copyrighted files and must not be redistributed.

Decision: early reference for Crash 3 recompilation, not a validated Android port. Its current build script does not specify Android, ARMv7, API 22, GLES2, or memory constraints. Audit generated code size and PSXRecomp runtime before choosing it as the long-term Crash 3 path.

## 4. PS1 emulation baseline — PCSX-ReARMed

Documentation: https://docs.libretro.com/library/pcsx_rearmed/

PCSX-ReARMed is a PCSX Reloaded fork with special optimizations for ARM-based CPUs. It is the right baseline to compare frame time, game compatibility, audio behavior, and memory pressure on the QM152E. It is not the intended final architecture: the project goal remains native ports/recompilation.

## 5. Proposed architecture

### Phase A — prove the platform first

- Build a minimal NDK shared library for `armeabi-v7a`, `android-22`.
- Compile and run an ES2 shader/triangle probe on an EGL context supplied by the Android app.
- Add textured triangles, nearest filtering, alpha, and the PS1 semi-transparency blend modes.
- Add a small instrumentation interface for GL vendor/renderer/version, max texture size, extensions, and frame timing.
- No game assets or copyrighted executable data in the repository.

### Phase B — Crash 1 native engine

- Resolve C1 license before copying or modifying its source.
- Create an Android platform layer (SDL2 Android or a minimal Java/EGL + JNI host) without changing common game logic.
- Implement GLES2 rendering for triangles, quads, image overlays, texture pages, CLUT conversion, fog, dithering, and PS1 blend modes.
- Port input to gamepad + touch while retaining the original pad bitfield contract.
- Port timing and audio; build FluidSynth for ARMv7 or implement a measured replacement that preserves VAB/SEQ playback.
- Disable desktop-only GUI extensions initially.
- Measure memory, CPU, GPU, frame pacing, load times, and level transitions on the actual Mali-450 device.

### Phase C — Crash 2 and Crash 3

- Audit PSXRecomp independently; build a host-side deterministic output first.
- Identify whether code generation can emit ARMv7 objects and whether runtime supports Android API 22.
- Port the runtime's platform layer to EGL/GLES2/OpenSL ES or SDL2/SDL3 Android, as licensing and API compatibility permit.
- Prefer a shared GLES2 backend and common Android lifecycle/input/audio shell, but keep each game's generated runtime isolated.
- Validate each game separately; do not claim trilogy support based on a boot screen.

## 6. Acceptance criteria

A device-level pass requires:
- Installs and launches on Android 5.1 / API 22, `armeabi-v7a`.
- GLES2 context creation succeeds on Mali-450; no Vulkan/GLES3 dependency.
- Main menu, level load, pause/resume, death/respawn, transitions, and save/load work.
- Gamepad hotplug works; touch controls are available and gamepad detection can hide touch controls if desired.
- SFX and music both work with correct timing.
- Stable frame pacing at the original game's intended cadence; 30 FPS is the initial target, with 60 FPS treated as optional and separately verified.
- Peak memory and sustained CPU/GPU load are measured on the QM152E; no arbitrary RAM minimum is claimed without measurement.
- No ISO, BIOS, copyrighted audio, textures, or generated proprietary game code is committed.

## 7. Immediate next steps

1. Ask C1 maintainer for an explicit license/permission; until then, keep the C1 audit separate and do not vendor it.
2. Build the new Android-22/ARMv7 GLES2 probe in `ports/crash-android5/`.
3. Add a real EGL host/activity and run on Mali-450.
4. Complete source-level inventory of C1 GL calls and texture/blend behavior.
5. Audit PSXRecomp's ARMv7 code-generation/runtime path for Crash 2 and Crash 3.
6. Establish repeatable baseline measurements using PCSX-ReARMed on the target device.
