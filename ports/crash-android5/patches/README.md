# PSXRecomp ARMv7 patch set

This directory contains several independent Android port patch sets. The dguillot PSXRecomp Android framework patches, the Crash 2 runtime patches, and the PS1Recomp Crash 1 patches target different upstreams and must not be mixed.

## Files

- `psxrecomp-android-armv7.patch`: adds the `linux-armv7` overlay ABI tag and ARMv7 Android target to the overlay compiler.
- `psxrecomp-game-template-armv7.patch`: changes the game app ABI filters/cache path to ARMv7 and selects the CPU software renderer.
- `ps1recomp-armv7-write-guard.patch`: isolates PS1Recomp's x86-64 Linux write-watch and stall-sampler diagnostics, including `execinfo`, `ucontext`, `REG_RIP`/`REG_EFL`, and `mprotect`, and supplies no-op write-guard hooks on ARM.
- `ps1runtime-game-module.patch`: adds the versioned `pavo_game_get_api` shared-module ABI and dynamic loader so the Crash game module remains separate from the original PS1Recomp runtime.
- `ps1recomp-armv7-generated-code.patch`: guards generated host-stack diagnostics so the on-device ARMv7 generator emits portable code; used by the Android analyzer/recompiler tool build.
- `psxrecomp-android5-gles2.patch`: adds the Android-only SDL2 2.30.12 shared-library host, `libmain.so` target, app-private working directory and default `game.toml` entrypoint, and a GLES2 SDL_Renderer presentation path for PS1 VRAM. It also gates BIOS/GPU `execinfo` diagnostics and the generated dispatch stack trace for ARM, enables SDL's C sources, explicitly disables Vulkan for API 22, and leaves desktop SDL2/OpenGL selected on non-Android platforms.
- `ps1recomp-libapi-dmacallback.patch`: adds the exact full-hash `libapi_DMACallback` signature and analyzer allowlist entry, then registers `libapi` aliases to the existing shared PSY-Q callback handlers. Full-hash matching is intentional because the masked import hash collides with unrelated slots.
- `ps1recomp-crash1-android5-complete.patch`: consolidated Crash 1 Android 5.1 integration for the pinned PS1Recomp source. It combines the ARMv7 write-guard/generated-code guards, SDL2 GLES2 runtime, versioned game-module ABI, PSY-Q DMACallback import fix, and Crash 1 BIOS/event/DMA/CD/input/SPU/runtime diagnostics and tests. Apply this patch once; do not stack the individual PS1Recomp components around it.

## Apply

From a checkout of `dguillot-gh/psxrecomp-android` at the audited Android branch commit `2299384c6df4e2b3c6f42304452908248af43a07`:

```sh
git apply /path/to/ports/crash-android5/patches/psxrecomp-android-armv7.patch
```
From a game-project checkout created from the matching Android template (the example hunk uses the Tomba template paths):

```sh
git apply /path/to/ports/crash-android5/patches/psxrecomp-game-template-armv7.patch
```
## Build assumptions

- Android NDK clang wrapper: `armv7a-linux-androideabi22-clang` (pass its full path with the script's `--gcc` option).
- Android NDK sysroot from the same NDK release used by Gradle.
- Pass `--target-os android --target-arch armv7 --android-sysroot <NDK sysroot> --gcc <NDK>/toolchains/llvm/prebuilt/<host>/bin/armv7a-linux-androideabi22-clang` to `compile_overlays.py`.
- The script already skips host `ctypes` loading for Android shards; the device/runtime performs the actual ABI/load checks.
- Set `renderer = "software"` for Mali-450. The hardware GL path requests GLES3 and is not supported by Mali-450.
- The game app manifest already declares GLES2; keep it that way.
- This does not port every native source file. The complete runtime, generated game C, JNI/SDL3 host, ARMv7 overlay loading, and API22 Java behavior still need an NDK build and device validation.

## Important

The shared framework is PolyForm Noncommercial 1.0.0. Respect its license. These patches are based on public source metadata and are a porting proposal, not an upstream-approved change.

- `psxrecomp-armv7-force-software-renderer.patch`: pins the Android ARMv7 runtime to the SDL software presentation path even if saved settings or CLI request OpenGL/Vulkan. See its companion explanation; it is a proposal and has not been applied or built.

- `ps1recomp-armv7-write-guard.patch`: separate PS1Recomp patch that compiles out its x86-64 Linux single-step write-guard on non-x86 targets while preserving no-op hooks and the VBlank state variables. It does not change gameplay code. Patch applicability is checked separately against pinned PS1Recomp source.

- The individual PS1Recomp patches above are retained as reviewable historical components. All current Crash 1 workflows use the consolidated `ps1recomp-crash1-android5-complete.patch` against the exact upstream pin `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`. Apply it once; do not apply the component patches before or after it:

```sh
git -C build/ps1-recomp apply --check ports/crash-android5/patches/ps1recomp-crash1-android5-complete.patch
git -C build/ps1-recomp apply ports/crash-android5/patches/ps1recomp-crash1-android5-complete.patch
```
- The Android patch fetches SDL2 at commit `8236e01a9f758d15927624925c6043f84d8a261f`, builds SDL2 shared + the runtime as `libmain.so`, and uses the SDL2 `opengles2` renderer. It expands only the active display rectangle (up to 640x480) from PS1 5551 VRAM to RGBA32 before upload; it does not use GLES3, desktop OpenGL, or Vulkan.
- The Android patch keeps context-bearing hunks around `main_host.cpp` entrypoint and event handlers. Do not convert those hunks to zero-context: earlier zero-context placement could put the Android storage setup inside `nsw()` and move the default config assignment before its declaration. The workflow now asserts the exact function placement and desktop-only `SDL_GL_GetCurrentWindow()` guards after applying the patch.
- The write-guard patch also guards `PS1_STALL_SAMPLE`'s `backtrace()` and `backtrace_symbols()` calls; those diagnostics are x86-64 Linux-only.
- The GLES2 patch updates `DispatchEmitter.FatalPathPrintsAHostStack` so the generated `backtrace_symbols_fd` call is explicitly asserted to remain inside the x86-64 Linux preprocessor guard.
- The Crash 1 SDL2 app shell lives in `crash1-sdl2-android/app/`. It uses the pinned SDL2 `SDLActivity`, API22/minSdk 22, `armeabi-v7a`, GLES2 manifest declaration, and a SAF bootstrap that imports the user's CUE, referenced tracks, and matching `.boot.exe` into the same private directory used by `SDL_GetPrefPath`. No BIOS or copyrighted disc data is bundled.
- Corrected run #50952961595 compiled the native libraries with context-bearing `main_host.cpp` hunks and exact placement assertions. Run #50954648689 then passed the Gradle APK build and manifest/library checks for the SDL2 API22 ARMv7 shell. The resulting APK and native libraries are stub-backed and not playable; no Crash 1 game code or user disc data is included. Earlier runs #50951252959 and #50954276514 are superseded.

- `psxrecomp-armv7-fiber.patch`: proposed ARMv7 Thumb/VFP context-switch backend for the PSXRecomp runtime's cooperative BIOS fibers. The Crash 2 CI applies it, executes a register/FPSCR/stack-alignment smoke test under QEMU, then cross-builds the full ARMv7 runtime.

- `tcc-armv7-atomic-size.patch`: changes TinyCC's `__atomic_is_lock_free` implementation and alias parameters to `size_t`, matching Clang's 32-bit ARM builtin signature. The Crash 2 fetch/build patch stages it as `0203-armv7-atomic-size.patch` and includes it in the toolchain build stamp.

- `tinycc-armv7-atomic-size.patch`: changes TinyCC's `__atomic_is_lock_free` size parameter to `__SIZE_TYPE__`, matching Clang's 32-bit ARM builtin signature while retaining the native 64-bit type on arm64. This was identified from the first full Android toolchain build failure at `lib/stdatomic.c:103`.
