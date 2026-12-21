> **2026-12-21 follow-up — supersedes the initial base recommendation below:** the best Crash 1 candidate for a clean ARMv7 port is now **PS1Recomp/ps1-recomp**, not C1. The C1 code remains useful as a game-behavior/memory-map reference, but no root license was found and its renderer is legacy desktop OpenGL. Keep C1 as read-only research unless its author clarifies licensing.

## 0. Updated candidate comparison (2026-12-21)

### Crash 1: candidates ranked for this target

1. **PS1Recomp/ps1-recomp — preferred technical base to prototype.** https://github.com/PS1Recomp/ps1-recomp  
   - Explicit GPLv3 license.
   - Validates Crash Bandicoot USA `SCUS-94900`; its README reports boot, menus, map, playable levels, music, SFX, memory-card saves and controller input.
   - Architecture doc says the runtime uses a software PS1 GPU rasterizer into 1 MiB VRAM, then an OpenGL output renderer. This is favorable for Mali-450: Android GLES2 only needs to present the completed framebuffer, not reproduce the PS1 GPU pipeline on the Mali.
   - Runtime is SDL2 + OpenGL 3.3 today, C++20. Android path needs SDL2 Android host/lifecycle and an ES2 output backend.
   - Current renderer blockers are localized: GL 3.3 context, GLSL 330, VAO, `GL_UNSIGNED_INT` index buffer, and desktop `GL_UNSIGNED_SHORT_1_5_5_5_REV` texture upload. Replace with GLSL ES 1.00, no VAO, 16-bit `GL_UNSIGNED_SHORT` indices, and CPU conversion to GLES2-supported RGBA/packed 5-5-5-1 format. Keep nearest/linear filtering behavior as appropriate.
   - `main_host.cpp` contains x86-64-specific write-guard code using `REG_RIP` and `REG_EFL` via `ucontext_t`. Make this diagnostic guard compile-time optional and disable it on ARMv7; audit remaining POSIX/backtrace assumptions.
   - Architecture docs describe the generated output as x86-64 today. The MIPS-to-C++ emitter may be architecture-neutral, but ARMv7 is **not proven**: build a generated Crash C++ object with NDK Clang before committing to this route.
   - The renderer uploads the full 1024x512 display VRAM each frame. The two CPU VRAM buffers are each 1 MiB (16-bit, 1024x512); budget additional GLES2 upload/converted texture memory and measure CPU conversion cost.

2. **Matteo842/CrashBandicoot-Launcher — best Android implementation reference, not a direct target.** https://github.com/Matteo842/CrashBandicoot-Launcher  
   - Repository declares MIT; `LICENSE` was inspected.
   - It has a real Android EGL host, gamepad/touch support, direct GPU presentation, Android audio output, and GLES rendering. This is valuable reference material.
   - Its current Android project targets `net10.0-android`, `SupportedOSPlatformVersion=26`, and its EGL context explicitly requests OpenGL ES 3.0. Its shader source is GLSL ES 3.20 / ES3-featured. Therefore it is not API22/GLES2 compatible as-is.
   - Its project file sets `UseMonoRuntime=false` (CoreCLR); its own comment reports roughly 100 MiB more RAM versus Mono, plus a larger APK. That is an unattractive fit for a 1 GiB low-end device.
   - Use only isolated MIT-licensed Android lifecycle/input/audio/renderer patterns after checking each file's dependencies and preserving its license notice. Do not import the whole .NET runtime into the ARMv7 port.

3. **wurlyfox/c1 — research/reference only until license permission.** https://github.com/wurlyfox/c1  
   - Current README reports 95% functionality and 32-bit pointer-layout requirements, so ARMv7 pointer width is compatible in principle.
   - Root LICENSE lookup returned 404. Its desktop backend uses fixed-function OpenGL and FluidSynth; the port would need a large GLES2 renderer rewrite and Android MIDI/audio work.
   - Do not copy or vendor source while licensing is unresolved.

4. **khasinski/crash-bandicoot-pc — behavior/reference only until licensing is resolved.** https://github.com/khasinski/crash-bandicoot-pc  
   - Native C11 port based on a matching decompilation, using PsyZ and SDL GPU/software rasterizer; the README reports boot through title/map and playable N. Sanity Beach with movement/camera/collisions.
   - The repository's public documentation says no open-source license has been selected. Do not copy its source. It itself cites C1 as facts-only reference because C1 has no license.

### Crash 1 renderer strategy from PS1Recomp

The software-rasterized VRAM is the decisive simplification. First GLES2 milestone should only display the PS1 framebuffer:
- Retain CPU-side 1024x512 16-bit VRAM and VBlank snapshot.
- Convert PS1 `Color16` into GLES2-supported packed RGBA 5-5-5-1 or RGBA8; do not use desktop `GL_UNSIGNED_SHORT_1_5_5_5_REV`.
- Allocate one GLES2 texture, upload the snapshot with `glTexSubImage2D`, and draw a fullscreen quad with a GLSL ES 1.00 shader.
- Use GLES2 VBOs/vertex attributes; no VAO, integer vertex attributes, `textureSize`, `texelFetch`, or GLSL 330 constructs.
- Use `GL_UNSIGNED_SHORT` for element indices; ES2 does not guarantee 32-bit element indices.
- Use the SDL2 Android backend or a small EGL host. The first choice reduces lifecycle code but must be verified against the exact SDL2 version/API 22.

This is much smaller than translating C1's primitive renderer or porting the entire Android .NET host.

### ARMv7 feasibility gates for PS1Recomp

- [ ] Build `ps1Analyzer` and `ps1Recomp` as host tools on desktop.
- [ ] Generate Crash 1 C++ using the user's own `SCUS-94900` disc; keep generated output local and out of Git.
- [ ] Cross-compile the generated C++ and `ps1Runtime_lib` for `armeabi-v7a` with NDK Clang/C++20.
- [ ] Guard or replace x86-only `REG_RIP` / `REG_EFL` write-guard logic.
- [ ] Replace `find_package(OpenGL)` and desktop GL linkage with Android EGL/GLESv2; retain SDL2 audio/input.
- [ ] Add a real Android Activity/SDL entrypoint and handle pause/resume/surface recreation.
- [ ] Run the generated game on a GLES2 device; then profile CPU software rasterization, VRAM conversion/upload, audio and peak RSS on the QM152E.

## 0.3 Distinct recompilation frameworks for the trilogy

Do not treat all projects called "PSXRecomp" as one interchangeable runtime:
- Crash 1 candidate above uses **PS1Recomp/ps1-recomp** (GPLv3; its own Analyzer/Recompiler/Runtime).
- Crash 2 Recompiled and the Crash 3 `c3-recomp` repository use the **mstan/psxrecomp** framework family and different runtime/launcher integration.
- Matteo842 uses **RecompOne** (MIT) and its own .NET Android host.

A common Android app shell and GLES2 framebuffer-presenter can be shared conceptually, but generated code, BIOS/HLE, GPU/SPU runtime, overlays, and build pipeline must remain framework-specific until proven compatible.

# Crash Bandicoot 1–3: Android 5.1 / ARMv7 research

Audit date: 2026-12-21  
Target device class: Philips QM152E, Android 5.1 (API 22), ARMv7 / `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM.  
Scope: public source projects and architecture feasibility. No proprietary game data is included.

## Executive decision (updated 2026-12-21)

Use **PS1Recomp/ps1-recomp** as the first Crash 1 recompilation candidate, not C1. PS1Recomp validates the North American Crash 1 executable `SCUS-94900` and reports boot-to-level play with audio, memory cards and gamepad. Its software rasterizer separates PS1 VRAM generation from the OpenGL 3.3 presentation layer, making the display path a reasonable GLES2 port target. However, the upstream runtime still requires SDL2 + desktop OpenGL 3.3 and C++20; ARMv7/API22 is unproven. Its host write-guard code also directly uses x86-64 `REG_RIP`/`REG_EFL`. Treat it as a prototype base only after cross-compiling the generated Crash 1 C++ and runtime for `armeabi-v7a`.

**Crash 2 Recompiled** and **Crash 3 c3-recomp** are separate projects using the newer mstan/PSXRecomp framework family. Their game repositories use SDL3 and a runtime with desktop OpenGL/Vulkan backends. This does not establish GLES2 or API22 compatibility. The framework has extensive desktop GL/Vulkan code, including GLSL 450 shaders, so it is not a drop-in solution for Mali-450. Audit the software/SDL renderer path and framework's Android platform support separately before selecting a common runtime.

Keep **C1** as a read-only behavioral and memory-layout reference until its source license is explicitly clarified. Its README's 32-bit pointer-layout requirement is compatible in principle with ARMv7, but its desktop renderer uses fixed-function OpenGL and FluidSynth; it is not the shortest route to a working Android port.

PCSX-ReARMed remains the emulation baseline because it has ARM CPU optimizations. Successful PS1 emulation on the device is evidence that the original games' workload is feasible, not proof that a particular native recompilation or renderer will fit without adaptation.

## 0.4 Updated framework/platform gap

A current source audit of `PS1Recomp/ps1-recomp` confirms:
- Top-level build is C++20; runtime requires SDL2 and `find_package(OpenGL REQUIRED)`.
- Runtime links `OpenGL::GL` and builds `renderer_opengl.cpp` with desktop GL.
- Renderer requests a desktop OpenGL 3.3 core context and uses GLSL `#version 330 core`, VAO/EBO, and desktop-only texture/index formats.
- `main_host.cpp` includes `execinfo.h`, `sys/mman.h`, `ucontext.h`, and x86 register constants `REG_RIP`/`REG_EFL` in its write-guard implementation. This must be made optional or architecture-guarded for ARMv7; simply disabling the feature in config is insufficient if those symbols are compiled unconditionally.
- Therefore the first real build gate is not the GLES2 presenter alone: cross-compile the runtime with a stub recompiled output and the write guard disabled/guarded, then compile generated Crash C++ for ARMv7.

The newer `RetroPortingToolKit/psxrecomp` framework used by Crash 2/3 has separate GL and Vulkan implementations. The inspected source contains GLSL 450 Vulkan shaders and a modern OpenGL renderer, not an ES2 renderer. SDL3 support alone does not make the graphics path compatible with GLES2.

## 0.5 Better Android path for Crash 2/3: PSXRecomp software renderer

The current `RetroPortingToolKit/psxrecomp` runtime has an important path that is more suitable for Mali-450 than its desktop GL/Vulkan backends:

- `gpu_sw_renderer.c` is a full CPU PS1 rasterizer operating on the native 1024x512, 16-bit VRAM array. `gpu_render.c` defaults to this software backend and keeps it as the fallback.
- The normal software present path in `main.cpp` renders the selected display area into a host ARGB pixel buffer, uploads it to a streaming SDL texture with `SDL_UpdateTexture`, and calls `SDL_RenderPresent`.
- `psx_sdl.h` is an explicit SDL2/SDL3 compatibility seam. `PSX_SDL_BACKEND=SDL2` is supported; SDL2 Android is a plausible API22 host candidate.
- This can use SDL's Android renderer driver (typically GLES2) for final presentation without using the runtime's desktop OpenGL 3.3 or Vulkan GPU rasterizers. This is an architectural path, **not yet a validated Android build**.

Important build blockers still exist:
- `runtime/runtime.cmake` currently adds `gpu_gl_renderer.c` unconditionally and attempts desktop OpenGL resolution/linking. `gpu_gl_renderer.c` includes SDL's desktop `SDL_opengl.h` and contains GL3-class paths. Even when the player selects software, the project must still compile/link this source.
- Vulkan is optional and can be disabled with `-DPSX_ENABLE_VULKAN=OFF`; do so for Android API22.
- The likely Android-specific build change is to add a clean no-GL backend configuration (compile a small GL stub or exclude GL-only translation units and provide the required facade symbols), while retaining `gpu_sw_renderer.c`, `gpu_render.c`, and SDL software presentation. Do not try to run the GL renderer on GLES2: it relies on GL3 features including VAOs, integer render targets, FBO/stencil behavior and desktop shader paths.
- Set the game config to `[video] renderer = "software"` and verify the runtime takes the SDL streaming-texture present path. Also disable unsupported optional features (OpenXR, Vulkan, HD GL texture replacement, GL post-processing) for the first ARMv7 build.
- Audit the generated C code for ARMv7 ABI/unaligned access/64-bit atomics and ensure overlay compilation is either done ahead of time on the host or has a supported ARMv7 toolchain. Do not assume the x86_64 Windows CLI bundle can execute on the Android device.

### Updated split recommendation

- **Crash 1:** continue with PS1Recomp's simpler CPU VRAM rasterizer and GLES2 presenter. It is a small runtime and avoids the large modern PSXRecomp platform surface.
- **Crash 2/3:** prototype the newer PSXRecomp software renderer + SDL2 Android streaming texture path. This reuses a mature software renderer and avoids the unsupported GL/Vulkan backends. Keep both titles on the same framework family, but verify each generated title separately.
- A shared Android Activity, JNI bridge, SDL/EGL host, input layer and audio/lifecycle integration may be shared later. The renderer adapters and generated-game runtime must remain framework-specific until the same ABI and frame contract are demonstrated.

## 0.6 New Android-specific project discoveries (2026-12-21)

### Crash 2: chromirked/Crash2Recomp-Android

Repository: https://github.com/chromirked/Crash2Recomp-Android

The public README describes a real native Android launcher for Crash 2, but its current device requirements are:
- Android 9 or newer (API 28+).
- ARM64 only (`arm64-v8a`).
- North American Crash 2 disc serial `SCUS-94154`.
- About 3 GB temporary disk space during the on-device build and roughly 100 MB after.
- No retail BIOS requirement; it includes MIT-licensed OpenBIOS.

The inspected `android/app/build.gradle` confirms `minSdk 28`, `abiFilters 'arm64-v8a'`, and invokes `aarch64-linux-android28-clang` for its native probe executable. It builds the game tools/runtime on the device and packages ARM64 native libraries. This is a much more advanced Android-specific starting point for Crash 2 than the desktop-only projects, but it is **not compatible with the target Android 5.1/API22 ARMv7 phone as published**. Lowering minSdk alone is insufficient: the native toolchain, ABI filters, runtime libraries, NDK build and generated game module all need an ARMv7/API22 port. The project's own README labels Android as work in progress and requests broader device testing.

The README identifies the PSXRecomp framework/runtime as PolyForm Noncommercial 1.0.0, SDL3 as zlib, and Qt/PySide6 as LGPLv3. Preserve all upstream notices and review the combined licensing before distributing a derivative.

### Crash 3: alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp

Repository: https://github.com/alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp

This is a separate PSXRecomp + recomp-ui project, not an Android port. Its README reports v0.1.4 release candidates and CI packages for Windows x64, Linux x64, macOS Apple Silicon and Intel. The project uses the user's own `SCUS-94244` disc and retail SCPH-1001 BIOS. Its CMake configuration enables Vulkan, and its `game.toml` selects `renderer = "opengl"`. No Android, ARMv7, API22 or GLES2 build is declared.

Its own project license is PolyForm Noncommercial 1.0.0; its README explicitly says the scaffold/generated framework files remain under the upstream PSXRecomp license and notices. This makes it a useful Crash 3 game-project reference, but not a reusable Android runtime without the same framework port described above.

### Other Crash 3 project: Westseax/Crash3-Warped-Recompiled

Repository: https://github.com/Westseax/Crash3-Warped-Recompiled

This is a different Crash 3 PC project built on RecompOne, not the PSXRecomp runtime. Its own code declares MIT, while RecompOne and third-party dependencies retain their licenses. README targets Windows 10/11 x64 and Vulkan/OpenGL; no Android API22/ARMv7 support is declared. Treat it as a separate implementation and do not mix its generated runtime or host code with PSXRecomp.

### Updated platform decision

The strongest title-specific starting points are now:
- **Crash 1:** PS1Recomp/ps1-recomp (GPLv3), CPU PS1 rasterizer; needs Android host/GLES2 and ARMv7 runtime port.
- **Crash 2:** Crash2Recomp-Android (PSXRecomp family), but currently API28+/ARM64; port its ABI/toolchain/runtime down to API22/ARMv7.
- **Crash 3:** alexbeavs-ps1-ports/c3 project (PSXRecomp family), currently desktop-only; needs the same framework ARMv7/GLES2 work as Crash 2.

A common Android platform layer may eventually be shared by Crash 2 and Crash 3 because they use the same broad PSXRecomp framework family, but do not assume the exact pinned framework revisions, runtime patches, BIOS configuration or generated game modules are interchangeable. Crash 1 remains a separate PS1Recomp runtime. The standalone GLES2 probe is only a graphics integration component, not proof that any game runtime has been ported.

## 0.7 Crash2Recomp-Android internal ARMv7 toolchain audit

The Android project is not just an APK wrapper around a desktop executable. Its Gradle `preBuild` invokes `android/scripts/build-tools.sh`, which builds a complete on-device toolchain and runtime. The inspected script pins:
- Framework source: `igawa6/Tomba2RecompDS`, commit `bc5b8561e655bd32a6c2c3f6753cc2d47df83014`.
- TinyCC: `TinyCC/tinycc`, commit `0fb54300b56512754221d80adda85ddb9815bceb`.
- Android NDK: `28.2.13676358`.
- Current target: `arm64-v8a`, API28.

The build produces the native PSXRecomp compiler tools (`psxrecomp`, `psxrecomp-game`, `psxrecomp-bios`), PSX runtime (`libmain.so`), TinyCC executable, `libtcc.so`, and `libtcc1.a`; it also stages the NDK sysroot and framework data as APK assets. The Java builder JNI uses `fork/execve/waitpid` to run the compiler on-device and `dlopen/dlsym` to verify the generated game module. All of those executables and shared objects must agree on ARMv7 ABI.

### Encouraging TinyCC evidence

At the pinned TinyCC commit:
- `configure` recognizes `armv7`, `armv7a` and `armv7l`, normalizes them to CPU `arm`, and sets CPU version 7.
- Android target configuration supports CPU `arm` with triplet `arm-linux-androideabi`.
- `lib/Makefile` has `OBJ-arm`, `OBJ-arm-eabi` and related ARM library targets.
- Therefore TinyCC ARM32 is present in source; it is not an architecture that needs to be invented from scratch.

### Required build-script changes

The existing `android/scripts/build-tools.sh` is hard-coded to ARM64 in multiple independent places:
- `JNI=.../jniLibs/arm64-v8a`.
- CMake `ANDROID_ABI=arm64-v8a` and `ANDROID_PLATFORM=android-28` for both the recompiler tools and runtime.
- NDK wrapper `aarch64-linux-android28-clang`.
- TinyCC `--cpu=arm64`, the same AArch64 compiler, and `arm64-libtcc1-usegcc=yes`.
- Staged sysroot library directory `aarch64-linux-android/28`.

The corresponding ARMv7 choices are `armeabi-v7a`, `android-22`, `armv7a-linux-androideabi22-clang`, TinyCC `--cpu=armv7` (normalizes to `arm` / CPU version 7), `arm-libtcc1-usegcc=yes`, and sysroot `arm-linux-androideabi/22`. These are porting targets inferred from the pinned NDK/TinyCC source, **not yet a successful build**.

### TinyCC instruction-cache caveat

The project's existing TinyCC Android patch changes the AArch64 `__clear_cache` branch to use `__builtin___clear_cache`. The pinned `lib/armflush.c` ARM32 branch still uses the private `__ARM_NR_cacheflush` syscall wrapper. For Android ARMv7, verify this path on API22; if replacing it with the compiler builtin, prove that the generated implementation does not recurse into the same `__clear_cache` symbol and that newly compiled overlay code executes correctly. Merely compiling `libtcc.so` is not enough: run a TCC compile/load/execute smoke test on device.

### Android API floor caveat

The current app has `minSdk 28`, `targetSdk 36`, compile SDK 36, NDK 28.2 and Java/Gradle dependencies that have not been audited for API22. The native toolchain's API level is also 28. Lowering `minSdk` to 22 does not establish Java, SDL3, filesystem, process-launch, audio or EGL compatibility. The Android Java/Kotlin source and every transitive SDK dependency need a min-API audit.

### GPU path caveat

The app's native runtime CMake explicitly disables Vulkan, but this does not prove it has a GLES2-only renderer. Audit the pinned framework's `runtime/runtime.cmake` and renderer selection to determine whether desktop OpenGL translation units are still compiled or linked. The game project currently has an SDL3 host; verify that the SDL3 Android renderer selected at runtime is GLES2-capable on API22/Mali-450. The separate GLES2 presenter in this repository is not yet wired into this app.

**Conclusion:** Crash2Recomp-Android is the best title-specific Android host candidate for Crash 2, but its published ARM64/API28 toolchain is not a port to ARMv7/API22. The next meaningful experiment is a separate build-script branch that builds the compiler, runtime, TinyCC and all JNI libraries as armeabi-v7a/API22, then executes an on-device TinyCC overlay smoke test before attempting the game.

## 0.8 Exact PSXRecomp Android render-path audit (pinned framework)

Source: `igawa6/Tomba2RecompDS`, embedded framework at
`psxrecomp-v4/runtime/runtime.cmake`, commit
`bc5b8561e655bd32a6c2c3f6753cc2d47df83014`.

The previous ARMv7 build-script proposal does not, by itself, establish GLES2 rendering. The exact pinned framework CMake shows:

- `PSXRECOMP_RUNTIME_SOURCES` always includes both `gpu_sw_renderer.c` and `gpu_gl_renderer.c` (as well as `gpu_vk_renderer.c`).
- The Android target is a shared library loaded by SDL's Java `SDLActivity`, entered through `SDL_main`; it forces the `SDL_main` linker reference.
- The Android target explicitly links `GLESv3 EGL android log`.
- Vulkan can be disabled using `PSX_ENABLE_VULKAN=OFF`, which builds an inert backend stub.
- The runtime has three renderer selections: software, OpenGL, Vulkan. Its game config parser accepts `renderer = "software"`; the runtime selects `GR_BACKEND_SOFTWARE` when renderer 0 is selected.
- The CPU software renderer presents through SDL's `SDL_Renderer`/texture path. The OpenGL backend creates a separate GL context and uses the GL renderer implementation.

### What this means for Mali-450

The GLESv3 link and compiled GL renderer are real framework build facts, but they do **not alone prove** that a software-renderer launch requires a GLES3-capable GPU. Android system GLES libraries can be link-time dependencies independent of the device's exposed GL version, and the selected software path avoids creating the PSX hardware-renderer context. The SDL3 Android presentation backend still needs an actual API22/Mali-450 test to establish whether it creates an ES2-compatible context and presents correctly.

For the first target build:
1. Keep `PSX_ENABLE_VULKAN=OFF`.
2. Force `game.toml [video] renderer = "software"`.
3. Do not allow a saved user setting or command-line option to switch the renderer back to OpenGL/Vulkan on this GLES2-only target. If the framework's launcher/settings can override `game.toml`, add an Android ARMv7 target guard in runtime selection so renderer 1/2 resolves to software.
4. Keep the OpenGL source and GLESv3 linkage intact until a separate, tested GLES2 stub/split is implemented. Blindly replacing `GLESv3` with `GLESv2` is unsafe: the GL renderer source contains ES3-level framebuffer/readback APIs and direct GL calls.
5. Confirm SDL3 Android's renderer selection on API22. A successful native link is not evidence of a working display path.

### Host integration consequence

The Crash2Recomp Android project is not using the standalone `GLSurfaceView` bridge from this repository. Its framework expects SDL's Java `SDLActivity` to load `libmain.so` and call `SDL_main`. The standalone `crash5_gles2` JNI probe is useful for validating GLES2 texture upload/shader behavior, but it is not a drop-in replacement for SDL's window, input, audio, lifecycle, or CPU-frame presentation. The eventual game integration should use the SDL Android host and the software renderer first; only replace the SDL presentation path if device testing shows the SDL3 backend cannot run on Mali-450.

## 0.9 Crash 2 Android Java/API22 blockers (2026-12-21)

The ARMv7/API22 Gradle and build-script patch is not enough to lower the app's minimum SDK. A pinned-source audit of `chromirked/Crash2Recomp-Android` at `c50682718390e0f348ea366a9f14f8cb51ec7e47` found:

- `LauncherActivity`, `BuildService`, `BuildState`, `DiscImporter` and `RuntimeStaging` use `java.nio.file` (`Path`, `Files`, `StandardCopyOption`), which API22 does not provide natively. Android's NIO core-library desugaring flavor can supply these APIs and `java.util.stream` to older devices, but the pinned app does not currently enable it.
- `BuildService` and `Crash2SDLActivity` use `getSystemService(Class)`, an API23 overload, without an API22 alternative.
- `BuildService` also calls `String.join` (API26).
- The Java build step still hard-codes `lib/aarch64-linux-android/28`, `__ANDROID_API__=28`, `include/aarch64-linux-android`, and `/system/lib64`, so the original NDK/Gradle-only patch would still leave on-device TinyCC linking against the wrong sysroot and system libraries.
- The revised patch now proposes `coreLibraryDesugaringEnabled true` plus `desugar_jdk_libs_nio:2.0.1`, uses API22 ARMv7 sysroot paths, replaces `String.join` with `TextUtils.join`, and changes class-based service lookup to API1 string lookup. These patch hunks are not yet validated by a successful `git apply --check` or build.

These are concrete runtime blockers, not warnings. The exact files and required compatibility work are documented in [Crash 2 API22 Java compatibility blockers](crash2-api22-java-compatibility.md).

The app also requires 3 GiB free disk and runs both recompiler and TinyCC on-device. On a 1 GiB RAM target, the preferred architecture to investigate is host-generated ARMv7 game/overlay artifacts, with only the game runtime and SDL GLES2 presentation running on the phone. That approach still requires the user's own disc and private generated outputs; do not commit them to this public repository.

## 0.10 First full ARMv7 runtime compile: fiber backend blocker (2026-12-21)

The Crash 2 runtime CI now successfully:
- checks out the pinned Crash2Recomp Android app and PSXRecomp framework;
- applies the ARMv7/API22 Gradle/build-tools patch;
- applies the ARMv7 software-renderer guard;
- builds the host `psxrecomp-bios` emitter and regenerates OpenBIOS;
- configures the complete Android runtime with NDK 28.2, `armeabi-v7a`, API22, SDL3 fetched, and Vulkan disabled.

The first full runtime build reached object **297/388** and then stopped at `runtime/src/psx_fiber.c:52` with `psx_fiber asm backend: unsupported architecture`. This is the next concrete ARMv7 blocker; it is not an SDL, OpenGL, CMake or BIOS-generation failure.

The pinned `psx_fiber.c` Android assembly backend implements only AArch64 and x86-64 SysV. It explicitly rejects 32-bit `__arm__`. The runtime uses this cooperative fiber backend for PS1 thread switching, so replacing it with a no-op or simply selecting the POSIX branch is not acceptable: Bionic does not provide the required `makecontext/swapcontext` functions in this framework path.

A proposed `psxrecomp-armv7-fiber.patch` now adds an ARMv7 Thumb/VFP backend that saves/restores AAPCS callee-saved `r4-r11`, SP, LR, VFP `d8-d15`, and FPSCR, and starts a new fiber through an ARM Thumb trampoline. A QEMU smoke test checks fiber yields/resumes, VFP register contents, FPSCR rounding mode and stack alignment; the QEMU test exercises the assumed register/stack layout through actual switches. The first attempt exposed a CI path-resolution mistake: `git apply` reported success from the nested framework directory, but the compiled source still had the old ARM rejection guard. A follow-up debug step confirmed the cross-compiler defines `__arm__`; the workflow now applies the patches from the framework repository root with `--directory=psxrecomp-v4` and asserts that the modified runtime source contains the ARMv7 guard. The ARMv7 fiber patch now applies to the correct nested framework path, and the QEMU test **passed** in workflow run `50927085701`: it executed repeated fiber yields/resumes, checked VFP d8-d15 values and FPSCR rounding-mode preservation across both contexts, checked the fiber stack's AAPCS alignment, and confirmed the current-fiber handle. The same run is now generating OpenBIOS and will proceed to the full NDK runtime build. This is Linux ARMv7/QEMU evidence, not a test on Android Bionic or the target phone. Even a successful QEMU test will not prove device correctness; actual-device tests must cover repeated yields/resumes, thread entry/return, VFP state, stack alignment and long-running gameplay.

## 0.11 Full Android toolchain build: TinyCC ARM32 atomic builtin mismatch (2026-12-21)

The full APK workflow now passes:
- API22/armeabi-v7a Gradle and BuildService patch application;
- framework Android patches 0200/0202 and TinyCC patch 0201;
- ARMv7 renderer/fiber patch application;
- the QEMU ARMv7 fiber context-switch smoke;
- OpenBIOS host generation.

It then fails while building TinyCC's `libtcc1` support objects. Clang's ARM32 builtin `__atomic_is_lock_free` has signature `bool(unsigned int, const volatile void *)`, but TinyCC's pinned `lib/stdatomic.c` declares the alias with `unsigned long`. On ARM32 these are distinct C types even though both are 32 bits, so Clang rejects the conflicting declaration. This does not affect the successful full PSXRecomp runtime build; it is a separate TinyCC toolchain issue.

A proposed `tcc-armv7-atomic-size.patch` changes both the implementation and alias declarations to use the file's existing `size_t` typedef (`__SIZE_TYPE__`). That resolves to `unsigned int` on ARMv7 and `unsigned long` on AArch64, matching each target's builtin ABI. The Crash2 fetch/build scripts now stage and apply this patch and include it in their build stamp. The next full APK run will validate the fix; no APK was produced by the failed run.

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

### Phase B — Crash 1 recompilation runtime

- Use PS1Recomp/ps1-recomp as the first runtime feasibility candidate; keep its GPLv3 notices and review distribution obligations before linking it into a distributable product.
- Build the host-side Analyzer/Recompiler tools, then generate Crash 1 C++ locally from the user's own `SCUS-94900` disc. Do not commit generated game code or disc data.
- Cross-compile the generated C++ and runtime for `armeabi-v7a`; first isolate the x86-only write-guard code in `main_host.cpp`.
- Replace the desktop OpenGL 3.3 renderer with GLES2 or adapt the renderer boundary to the already-tested VRAM presenter. Keep the CPU PS1 rasterizer as the source of truth.
- Replace desktop SDL host/window creation with SDL2 Android or a minimal Java/EGL + JNI host. Port pause/resume and surface/context recreation.
- Preserve SDL audio and controller semantics where possible; add Android touch input without changing PS1 pad bit layout.
- Measure memory, CPU, GPU upload bandwidth, frame pacing, load times, audio and level transitions on the actual Mali-450 device.
- Keep C1 as a read-only behavioral/memory-layout reference until the upstream owner supplies an explicit source license.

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

1. Finish the API22/ARMv7 GLES2 probe APK build and publish it as a CI artifact.
2. Install the probe on Android 5.1/Mali-450; confirm EGL ES2 shader compile/link, texture upload, color order, orientation, pause/resume and surface recreation.
3. Cross-compile PS1Recomp's runtime and a locally generated Crash 1 translation for `armeabi-v7a`; record unsupported compiler/platform assumptions.
4. Port the PS1Recomp host and desktop OpenGL output to Android SDL2/EGL/GLES2 while retaining CPU VRAM rasterization.
5. Audit the newer PSXRecomp runtime separately for Crash 2 and Crash 3; do not assume its SDL3 host or desktop GL/Vulkan renderer works on API22/GLES2.
6. Establish repeatable frame-time and memory baselines using PCSX-ReARMed on the target device.
