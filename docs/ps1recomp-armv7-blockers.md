# PS1Recomp ARMv7 / Android 5.1 blockers

Audit date: 2026-12-21  
Upstream: [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp)  
Pinned source: `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`  
Target: Android 5.1/API 22, armeabi-v7a, Mali-450, GLES2.

This is a source audit, not a successful runtime port. No generated Crash executable or proprietary game data is included.

## 1. Build blockers confirmed in source

### 1.1 x86-64-only write-guard registers

`ps1Runtime/src/main_host.cpp` includes `ucontext.h` and its write-guard signal handlers access:
- `uc_mcontext.gregs[REG_RIP]` to read the faulting instruction address.
- `uc_mcontext.gregs[REG_EFL]` to toggle x86 trap-flag single stepping.

The write guard is opt-in at runtime through `PS1_WRITE_GUARD`, but its handler code is compiled unconditionally. Turning the environment variable off does not remove the ARMv7 compile failure.

**First-port policy:** make this diagnostic feature compile-time optional and compile it out on non-x86 targets. Keep no-op `installWriteGuard`, `armWriteGuard`, and `dumpWriteGuard` hooks plus the state used by the VBlank callback, or move the feature into a separate x86-only translation unit. Do not pretend ARM's signal context has x86 `REG_RIP/REG_EFL` semantics. A real ARM single-step implementation is not needed for normal gameplay.

**Patch application evidence:** the x86 write-guard isolation patch applies cleanly to the pinned PS1Recomp source in the Crash 1 ARMv7 patch-audit workflow (run `50926250358`). This validates patch context only; it does not compile the complete PS1Recomp runtime or prove Android lifecycle/rendering.

### 1.2 Desktop OpenGL 3.3 is mandatory in current CMake

At the pinned source:
- `ps1Runtime/CMakeLists.txt` calls `find_package(OpenGL REQUIRED)`.
- It always compiles `src/gpu/renderer_opengl.cpp` into `ps1Runtime_lib`.
- The executable links `OpenGL::GL`.
- The renderer requests a 3.3 core context and embeds `#version 330 core` shaders.
- It uses VAOs, `GL_UNSIGNED_INT` element indices, and desktop `GL_UNSIGNED_SHORT_1_5_5_5_REV` texture uploads.

Mali-450 only provides GLES2 for this target. Selecting a different runtime config cannot fix a translation unit that is still compiled and linked.

**First-port policy:** introduce an Android renderer source selected by CMake; do not compile or link `renderer_opengl.cpp` on Android. Use the existing independent `crash5_gles2` presenter as the first display adapter. Keep the CPU PS1 rasterizer and PS1 display-mode logic unchanged. The Android host still needs an SDL2 Android Activity/lifecycle path (or a Java/EGL host with JNI); the desktop `main_host.cpp` window/event loop is not that path.

### 1.2.1 The current PS1Recomp host has no software-presenter fallback

The pinned `ps1Runtime/src/main_host.cpp` constructs `RendererOpenGL renderer(gpu)` unconditionally, requires `renderer.init()` to succeed, and calls `renderer.processEvents()`, `renderFrame()` and `destroy()` on that same object. There is no renderer selection/fallback in the host. The pinned `ps1Runtime/CMakeLists.txt` always requires OpenGL, compiles `src/gpu/renderer_opengl.cpp`, and links `OpenGL::GL`. The header includes `GLES3/gl3.h`; the renderer's GL path uses ES3/desktop-GL facilities. Thus the ARM write-guard patch alone cannot produce a GLES2-capable Crash 1 app.

**Required host/presenter change:** replace the Android presentation implementation behind the existing renderer interface with an SDL2 Android path that requests GLES2 (or uses SDL2's GLES2-backed `SDL_Renderer`) and presents the CPU GPU's current display rectangle. Keep the PS1 CPU rasterizer, GPU command semantics, and game execution unchanged. Do not compile/link the desktop OpenGL renderer on Android.

The standalone `crash5_gles2` library in this branch already proves the NDK can compile GLES2 texture upload and the PS1 1:5:5:5-to-RGB565 conversion, but it is not wired to `main_host.cpp` or the PS1 GPU. The `Color16` adapter CI test proves only the pinned struct layout; it does not prove correct game display, orientation or frame pacing.

The renderer currently reads `GPU::getDisplayVRAM()` as an unlocked pointer while the VBlank thread can update `displayVram_` in `snapshotDisplayBuffer()`. Add a locked copy API for the selected display rectangle (or a full private snapshot), release the mutex before SDL texture upload, and test the producer/consumer overlap. Never hold the GPU display mutex across SDL/GL calls.

### 1.3 Existing display snapshot pointer is not a reader lock

`GPU::snapshotDisplayBuffer()` takes `displayMutex_` while copying live VRAM into `displayVram_`. But inline `GPU::getDisplayVRAM()` returns `displayVram_.data()` without acquiring or holding that mutex. The header describes a game thread and a separate render thread. A caller that uploads directly from this pointer can overlap a later VBlank snapshot write.

The current probe's PS1Recomp adapter test verifies the `Color16` binary layout and that the GLES2 API compiles; it does not prove safe concurrent snapshot consumption.

**Required integration change:** add a bounded `GPU::copyDisplayVRAM(Color16 *dst, size_t count) const` (or equivalent locked-copy API) that takes `displayMutex_` while copying the snapshot. The Android render thread copies into its own staging buffer, releases the mutex, then converts/uploads that private buffer. Do not hold the GPU mutex across GL calls.

### 1.4 Analyzer/recompiler and generated-code ABI remain unproven

The host-side `ps1Analyzer` and `ps1Recomp` tools can remain desktop tools. The generated Crash 1 C++ and all runtime objects must compile for ARMv7. The existing workflow only compiles a small C++20 smoke file and a tiny adapter against the real `Color16` header; it does not compile the complete runtime or generated Crash 1 code.

The first meaningful cross-build should use `PS1RECOMP_USE_STUB=ON` (or equivalent stub generated output) to compile all runtime translation units without requiring a disc. Then generate code locally from the user's own SCUS-94900 disc and compile that generated translation separately. Never commit generated game C++.

## 2. Suggested CMake split

The current runtime library mixes the CPU GPU command/rasterizer with the desktop presentation class. Split the renderer boundary:

- Common: `gpu.cpp`, SPU, CD-ROM, BIOS/HLE, DMA, input, timers, save state, overlay manager and the CPU rasterizer.
- Desktop only: `renderer_opengl.cpp`, `find_package(OpenGL)`, `OpenGL::GL`.
- Android: GLES2 presenter adapter, `EGL` / `GLESv2` linkage, Android SDL2 or Java Activity/JNI host, pause/resume and context recreation.
- The GLES2 presenter should receive a private, locked VRAM snapshot and the current display rectangle/dimensions. The existing API's RGB565 conversion path is a starting point; validate PS1 semi-transparency/display semantics before treating it as a finished game renderer.

Do not link the desktop renderer and hope the Android linker ignores it: it is currently a source in the runtime static library and OpenGL is a required package.

## 3. Evidence versus unverified work

| Item | Evidence |
|---|---|
| ARMv7 C++20 toolchain | PASS: small NDK C++20 smoke object in workflow run 77 |
| PS1Recomp Color16 layout | PASS: pinned header adapter compiles; size/offset assertions are in the test |
| GLES2 presenter | PASS: standalone ARMv7/API22 library and probe APK build in workflow run 77 |
| Complete PS1Recomp runtime | NOT BUILT |
| ARMv7 Crash 1 generated C++ | NOT BUILT |
| Android SDL2 host/lifecycle | NOT IMPLEMENTED |
| Real Mali-450 GLES2 device run | NOT TESTED |
| Locked VRAM snapshot integration | NOT IMPLEMENTED |

## 4. First concrete build sequence

1. Add compile-time architecture guards for the optional x86 write-guard code.
2. Add the locked VRAM-copy API and a host concurrency test.
3. Split CMake so Android does not compile/link desktop OpenGL.
4. Build the complete runtime with stub generated output for `armeabi-v7a` / API22.
5. Add an Android Activity/SDL2 host and connect the locked VRAM copy to `crash5_gles2_present_rect()`.
6. Generate Crash 1 C++ locally from the user's own disc and cross-compile it.
7. Only then measure boot, levels, audio, frame pacing and peak RSS on the actual device.

## 5. License

PS1Recomp/ps1-recomp declares GPLv3. Preserve its notices and assess GPL obligations before distributing a linked port. This document contains analysis only and does not vendor upstream source.
