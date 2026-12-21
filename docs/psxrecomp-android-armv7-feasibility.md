# PSXRecomp Android framework — ARMv7/API22 feasibility

Audit date: 2026-12-21. This is a source/metadata audit, not a successful Android 5.1 port.

## Repositories and pins

- [dguillot-gh/psxrecomp-android](https://github.com/dguillot-gh/psxrecomp-android), branch `android`, audited HEAD `2299384c6df4e2b3c6f42304452908248af43a07`. Android-specific PSXRecomp runtime/host.
- [dguillot-gh/psx-android](https://github.com/dguillot-gh/psx-android), audited HEAD `d24437287fa06ee121bf8c4b6645423d957f4820`. Android build orchestration and public game-status index.
- [dguillot-gh/tomba-android](https://github.com/dguillot-gh/tomba-android), audited HEAD `3c396fe899ab0fd8ddff7f7be1856c4d61c8138a`. A public game-project template showing the Android app/Gradle/SDL3 integration.
- The shared PSXRecomp framework license is **PolyForm Noncommercial 1.0.0**. The game project license does not override this framework license. Do not treat it as commercial-use compatible without separate permission.

## Why this is a better common Android architecture candidate

The framework already contains:
- Android Java launcher and game Activities, JNI/native runtime startup, pause/resume and SDL Android integration.
- SDL3 Android host support.
- A CPU PS1 software GPU renderer.
- A software present path that writes a tightly packed ARGB8888 frame and sends it through SDL's streaming texture path.
- An optional hardware GL/Vulkan renderer, separate from the CPU software renderer.

The game-project template's Android manifest declares only OpenGL ES 2.0 as the required device feature (`glEsVersion=0x00020000`). The software path can therefore be the target for a Mali-450. The GPU renderer is a different path: it requests an ES3.0 context on Android and the project documentation calls for ES3.2-class hardware. Do not enable that renderer on Mali-450.

### Existing software frame contract

- `gpu_sw_renderer.c::sw_render_display(uint32_t *out_pixels, int out_pitch, ...)` writes `0xAARRGGBB` pixels.
- `main.cpp` passes the frame to `SDL_UpdateTexture` as `SDL_PIXELFORMAT_ARGB8888`, with pitch `width * 4`, then `SDL_RenderCopy` / `SDL_RenderPresent`.
- On little-endian ARMv7, a `0xAARRGGBB` word is stored as BGRA bytes.
- The new `crash5_gles2_present_argb8888()` API uploads that tightly packed buffer using GLES2 `GL_RGBA/GL_UNSIGNED_BYTE` and uses a GLSL ES 1.00 `.bgra` swizzle. This allows the CPU PS1 rasterizer to remain unchanged while GLES2 performs final presentation.
- The same GLES2 library also supports the PS1Recomp 16-bit VRAM snapshot path (`present_rect` / `present_vram`), so both framework families can share the display adapter.

## Hard blockers for the target device

### 1. Android app ABI is arm64-only

The public Tomba template's `template/android/app/build.gradle` sets:
- `minSdkVersion 21` (API22 is above this floor),
- `targetSdkVersion 35`,
- NDK `28.2.13676358`,
- CMake `3.22.1`,
- `abiFilters 'arm64-v8a'` in both the ndkBuild and CMake blocks.

The `armeabi-v7a` filters are commented out. The Android manifest only requires GLES2, but the shipped APK is currently 64-bit ARM only. API22 itself is not the primary blocker; ARMv7 support is.

### 2. Overlay AOT compiler supports arm64, not armv7

In the audited `tools/compile_overlays.py`:
- Android target compilation is hard-coded to `--target=aarch64-linux-android21`.
- Android `--target-arch` validation only accepts `arm64`.
- `_ARCH_ABI_ARCHES` includes `x64`, `arm64`, and `x86`, but not `armv7`.

In `runtime/include/overlay_loader.h`, the runtime ABI tag recognizes x64, arm64 and x86; there is no `__arm__` / ARMv7 case. This must be extended before ARMv7 overlay caches can be loaded or generated.

A first ARMv7 prototype can disable AOT overlays and use the interpreter/TCC fallback if that fallback is verified on ARMv7. Do not claim native overlay performance until the toolchain and loader ABI are ported.

### 3. GPU renderer cannot run on Mali-450

The Android GL path requests ES3.0 and the documented hardware renderer expects ES3.2-class features. Mali-450 is GLES2-class. Use the CPU software renderer and the GLES2 ARGB8888 present API; do not attempt to run the GL3/ES3 GPU renderer on this device.

### 4. Android 5.1 is not device-validated

The app template's minSdk 21 means API22 is within its declared install floor, but the project README's tested-device guidance is Android 8+ and 64-bit phones. Java API use, SDL3 runtime behavior and native libraries must be audited/tested on API22. A successful minSdk declaration is not proof of API22 compatibility.

## Crash trilogy status in the public Android orchestration repo

The public `psx-android` README lists Crash Bandicoot 2 and 3 as set up but not booting / not yet checked. Its `CONTEXT.md` records local build/install attempts, but the game project directories are local/ignored and the game repositories are not public. Crash 1 is not listed as a public game project there.

This is a useful starting point, not a finished Crash port. Game-specific configs, seeds, generated code and proprietary game data are not present in the public orchestration repo. Create each game project from the user's own disc and keep generated game code/disc assets out of this repository.

## Recommended next engineering path

1. Keep the current standalone API22/ARMv7 GLES2 probe as the device-facing validation app.
2. Build a fork/patch set for the Android PSXRecomp framework:
   - change Gradle ABI filters from arm64-v8a to armeabi-v7a;
   - add ARMv7 runtime overlay ABI detection;
   - extend `compile_overlays.py` to target `armv7a-linux-androideabi22`, or explicitly disable AOT overlays for the first build;
   - build SDL3 and the runtime with the NDK for API22/armeabi-v7a;
   - force the CPU software renderer and bypass the ES3 GPU renderer;
   - replace the SDL software texture present call with `crash5_gles2_present_argb8888()` on an ES2 context.
3. Verify the Android Java layer and SDL3 Activity on API22; the current minSdk is encouraging but not sufficient.
4. Bring up one game at a time from the user's own disc. Crash 2/3 may benefit from the existing local setup knowledge, but their public status is still not booted/verified.
5. Test Crash 1 in this newer framework against the already-playable PS1Recomp implementation. Choose one common runtime only after actual title/menu/level boot tests.
6. Profile CPU rasterization, AOT/interpreter overlays, memory, frame time and audio on the QM152E/Mali-450.

## Decision

For a common Android foundation across Crash 1-3, this Android PSXRecomp framework is now the strongest architecture candidate because it already has an Android host and a CPU software renderer. It is **not yet compatible** with the target ABI as published: the app and overlay system are arm64-only. The current branch's GLES2 library now accepts both 16-bit PS1 VRAM and 32-bit PSXRecomp software frames, providing the renderer boundary for either runtime without importing the framework's noncommercial source.
