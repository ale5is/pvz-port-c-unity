# PS1Recomp → Android 5.1 integration map

Audit revision: PS1Recomp `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1` (2026-12-21).

This is an integration map, not a claim that PS1Recomp has been ported. No PS1Recomp source has been copied into this repository.

## Existing data contract

- `ps1::gpu::GPU::getDisplayVRAM()` returns a pointer to the VBlank display snapshot (`Color16* `).
- `GPU::snapshotDisplayBuffer()` copies the live 1024x512 VRAM into that snapshot before presentation.
- `GPU::getDisplayArea(x,y)` supplies the display origin.
- `GPU::readGPUSTAT()` plus `GPU::isDisplayModeSet()` determines display dimensions. The independent helper `crash5_ps1_display_dimensions()` now mirrors these rules and is covered by host tests:
  - before GP1(08h): 320x240 default;
  - after GP1(08h): 256/320/368/512/640 horizontal and 240/480 vertical according to GPUSTAT.
- `Color16` contains one `uint16_t raw` member. The GLES2 adapter should use `static_assert(sizeof(ps1::gpu::Color16) == sizeof(uint16_t))` and pass the snapshot as a read-only `uint16_t* ` only after VBlank snapshot completion.

The probe exposes both `crash5_gles2_present_vram()` (full 1024x512 snapshot) and `crash5_gles2_present_rect()` (tightly packed display rectangle). The rectangle API is the safe integration path once the snapshot is copied under the GPU's mutex.

## Snapshot concurrency blocker (must fix before wiring)

The pinned upstream source has a real reader/writer synchronization gap:
- `main_host.cpp:1332` calls `gpu.snapshotDisplayBuffer()` from the VBlank pump.
- `main_host.cpp:1474` calls `renderer.renderFrame()` from the SDL/render loop.
- `GPU::snapshotDisplayBuffer()` locks `displayMutex_` while writing `displayVram_` (`gpu.cpp:68-70`).
- But `GPU::getDisplayVRAM()` returns `displayVram_.data()` directly (`gpu.h:97`) and the caller does not take `displayMutex_`. The writer's lock alone does not synchronize an unlocked reader.

Therefore **do not wire the raw `getDisplayVRAM()` pointer directly into the GLES2 renderer**. It can race with the VBlank snapshot copy and produce a C++ data race/tearing.

Required upstream-side fix:
1. Add `GPU::copyDisplayRect(x, y, width, height, uint16_t *out) const` to `gpu.h`, and implement it in `gpu.cpp` using the existing `displayMutex_`. The output must be a real contiguous `uint16_t` array, not a reinterpret-cast of `Color16*` (which would make pointer arithmetic/aliasing questionable). Suggested implementation shape:

```cpp
bool GPU::copyDisplayRect(uint32_t x, uint32_t y, uint32_t width,
                          uint32_t height, uint16_t *out) const {
  if (!out || width == 0 || height == 0 ||
      x > VRAM_WIDTH || width > VRAM_WIDTH - x ||
      y > VRAM_HEIGHT || height > VRAM_HEIGHT - y) {
    return false;
  }

  std::lock_guard<std::mutex> lock(displayMutex_);
  for (uint32_t row = 0; row < height; ++row) {
    for (uint32_t column = 0; column < width; ++column) {
      out[row * width + column] =
          displayVram_[(y + row) * VRAM_WIDTH + x + column].raw;
    }
  }
  return true;
}
```

The header already includes `<mutex>` and the implementation uses only existing integer types.
2. At the render boundary, call `copyDisplayRect()` into a caller-owned tightly packed `uint16_t` buffer.
3. Release the mutex before any GL calls, then pass the packed buffer to `crash5_gles2_present_rect()`, which converts RGB565 and uploads it at texture origin.
4. Keep the full-frame pointer accessor only for existing single-threaded/tests or deprecate it; do not pretend a raw pointer is protected by the writer lock.

The extra copy is bounded to the displayed rectangle (normally 320x240, at most 640x480 in the audited mode table), not the full 1 MiB VRAM. This is preferable to holding the GPU mutex across a driver upload.

## Renderer changes required

Upstream `renderer_opengl.cpp` is not GLES2-compatible as written:
- GLSL shaders start with `#version 330 core`.
- `RendererOpenGL::init()` requests OpenGL 3.3 core through SDL.
- Geometry setup creates a VAO and uses an unsigned-int EBO; GLES2 has no core VAO and does not guarantee 32-bit element indices.
- Texture upload uses `GL_RGB5_A1` and `GL_UNSIGNED_SHORT_1_5_5_5_REV`, not the GLES2 core packed upload format.
- The GPU header includes `GLES3/gl3.h`, but the shader/context/texture path is still not an ES2 implementation.

Replace only the renderer boundary:
1. Create an SDL Android ES2 context or use the Java `GLSurfaceView` host already added here.
2. Call `crash5_gles2_init()` with that context current.
3. On each completed VBlank snapshot, compute width/height with `crash5_ps1_display_dimensions()`, copy the display rectangle under the GPU snapshot mutex, then call `crash5_gles2_present_rect()` after releasing the lock.
4. Call `crash5_gles2_resize()` after surface-size changes; it preserves a centered 4:3 output viewport.
5. On EGL context loss, reset the old GL names with `crash5_gles2_context_lost()`, then initialize resources again in the new context.
6. Keep GPU command processing, CPU software rasterization, memory, SPU, CD-ROM and input logic unchanged for the first port.

The presenter converts only the active display rectangle from PS1 1:5:5:5 to GLES2 RGB565 and uploads that subrectangle. Green expands from 5 to 6 bits; PS1 STP is ignored for display output. GLES2 RGB565 avoids desktop-only packed 1:5:5:5 upload types and reduces the upload payload to 16 bits per pixel.

## PSXRecomp software-frame presentation

The newer `dguillot-gh/psxrecomp-android` software renderer is a second input format for this same GLES2 blitter:
- `sw_render_display(uint32_t *out_pixels, int out_pitch, ...)` writes `0xAARRGGBB` pixels.
- The Android software-present path passes an ARGB8888 buffer to `SDL_UpdateTexture` with pitch `width * 4`.
- On little-endian ARMv7, each `0xAARRGGBB` word is stored as BGRA bytes. The new `crash5_gles2_present_argb8888()` uploads those bytes as GLES2 RGBA and uses a GLSL ES 1.00 `.bgra` swizzle to restore RGB channel order.
- This lets the CPU PS1 software renderer keep its existing 32-bit output contract while GLES2 performs only final scaling/presentation. No GL3 renderer or GLES3 feature is required for this output path.

## Build-system and host split

The audited PS1Recomp CMake structure makes the remaining port boundary explicit:

- Top-level CMake sets C++20 and adds vendored ELFIO, toml11 and fmt, then builds Analyzer, Recompiler and Runtime.
- `ps1Runtime/CMakeLists.txt` calls `find_package(SDL2 REQUIRED)` and `find_package(OpenGL REQUIRED)`.
- `ps1Runtime_lib` includes `src/gpu/renderer_opengl.cpp`; the desktop `ps1Runtime` executable links `OpenGL::GL`.
- `main_host.cpp` is a desktop executable entrypoint. It includes SDL2, `execinfo.h`, `sys/mman.h`, `ucontext.h`, `unistd.h`, and pthreads, and directly owns the desktop renderer and event loop.

Consequences:
1. Do not try to build the existing `ps1Runtime` executable unchanged with the Android toolchain. It hard-requires desktop OpenGL.
2. Split a platform-neutral runtime/core library from the desktop executable and its renderer. Keep the generated dispatch table and game state in the core.
3. Add a separate Android host (Java Activity + JNI or SDL2 Android entrypoint) that owns EGL/GLES2, lifecycle, touch/controller input and Android audio.
4. Exclude the desktop renderer source from the Android target. The new GLES2 presenter can be called from an Android render callback after a safe VRAM rectangle copy.
5. Keep ELFIO/toml11/fmt as vendored dependencies for the first attempt; verify each builds for ARMv7 rather than replacing them prematurely.
6. Guard the optional write-guard/backtrace diagnostics and use Android logging for device diagnostics.

## ARMv7 compile blockers beyond graphics

- `main_host.cpp`'s optional write guard reads `REG_RIP` and manipulates `REG_EFL` in `ucontext_t`, which are x86-64 register names. Compile-time guard the whole diagnostic implementation and provide no-op symbols on ARMv7; a runtime environment toggle is not enough if the code fails to compile.
- `main_host.cpp` includes signal/memory/context headers and uses `mprotect`, signal handlers, backtraces and host-specific timing. Audit each include/API against Android API22.
- `gpu.cpp` includes `execinfo.h` and calls `backtrace()`/ `backtrace_symbols()` only for the `PS1_GP0_TRACE` diagnostic. Make that diagnostic optional on Android or replace it with Android logging.
- Runtime is C++20. The new CI job compiles a C++20 smoke translation unit for `armv7a-linux-androideabi22`; this is only a toolchain gate, not a runtime cross-build.
- Cross-compile a real generated Crash C++ translation unit locally from the user's own disc before claiming ARMv7 game-code compatibility. Do not commit the generated proprietary translation unit or disc files.

## Integration order

1. Finish and install the standalone GLES2 probe APK on the target device.
2. Build PS1Recomp's host-side analyzer/recompiler on desktop.
3. Generate Crash 1 C++ locally and cross-compile one generated translation unit for ARMv7/API22.
4. Build the PS1Recomp runtime as an Android SDL2/ES2 host, initially without debug write guard and desktop GL renderer.
5. Wire the VBlank snapshot into the GLES2 presenter and verify title, menu, gameplay, 480-line modes and context recreation.
6. Only then profile performance and decide whether to keep this path or use a software SDL renderer.

## Licensing

PS1Recomp is GPLv3. Keep its notices and evaluate the obligations of distributing a combined runtime. This repository's probe code is independently authored; this document does not copy upstream implementation.
