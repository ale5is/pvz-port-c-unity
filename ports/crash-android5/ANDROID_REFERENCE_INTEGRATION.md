# Android reference integration plan (Crash 1)

Updated 2026-12-24. This document records the selective reuse audit for the
Android 5.1 / API 22 / armeabi-v7a / GLES2 Crash 1 port.

## Non-negotiable architecture

- Keep the game-code generator and runtime core pinned to
  `PS1Recomp/ps1-recomp` commit
  `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`.
- Keep Crash 1's private disc, generated `recompiled_out.cpp`, generated
  `game.toml`, and compiled game DSO on the user's device. Never publish
  those files in this repository or public Actions artifacts.
- Android is a platform adapter, not a replacement game engine. The desktop
  build and its existing renderer/backend must remain unchanged.
- Product target remains Android 5.1/API 22, ELF32 ARM/armeabi-v7a, SDL2,
  OpenGL ES 2.0, and the Mali-450 class of device.
- Do not claim that an APK packaging or stub-runtime workflow proves that
  Crash 1 is playable.

## Audited reference projects

### 1. PSXRecomp Android

Repository: https://github.com/dguillot-gh/psxrecomp-android

Use as a reference for the Android-side application structure, SDL activity,
virtual controls, menus, and user-facing runtime options. Reuse ideas and
small platform-neutral helpers only after checking their dependency/API floor.

Do not replace the pinned PS1Recomp core with this project's runtime or assume
its current Android build settings are API 22 / ARMv7 compatible. A project
being Android-native is not evidence that it supports our target device.

### 2. Tomba Android

Repository: https://github.com/dguillot-gh/tomba-android

Useful reference for the install/import flow, shared Android product shell,
save/state UX, and SDL Android packaging. Its documented Android template
uses minSdk 21, but its published ABI is arm64-v8a. The API floor is promising;
the ABI is not our target. Do not copy its ARM64 native binaries, NDK output,
or assumptions about memory/performance.

### 3. Crash 2 Android

Repository: https://github.com/chromirked/Crash2Recomp-Android

Our local proposal at
`ports/crash-android5/patches/crash2recomp-android-armv7-api22.md`
is explicitly a proposed build-script conversion, not a validated upstream
port. It identifies useful ARMv7/API22 adaptation work: NDK target triples,
sysroot paths, TinyCC ARM32 support, Java API compatibility, and cache
separation. Before reusing any of it, prove the compiler/runtime ABI and
instruction-cache behavior on ARMv7. Do not transplant Crash 2's generated
game code or runtime into Crash 1.

### 4. Crash 3 Android integration

See `ports/crash-android5/CRASH3_ANDROID_RUNTIME_AUDIT.md` and
`ports/crash-android5/patches/psxrecomp-crash3-android5-shared-gles2.patch`.

This is the closest in-repository example of a PSXRecomp Android platform
adapter: Android shared-library packaging, SDL's Java activity, GLES2
presentation, CPU PS1 rasterizer selection, app-private storage, and a
fail-closed desktop GL path. It is a different pinned framework/game family
and uses SDL3. Port the *design constraints*, not its binary interface,
patches, or SDL3 libraries into Crash 1's SDL2 runtime.

### 5. CrashBandicoot Launcher

Repository: https://github.com/Matteo842/CrashBandicoot-Launcher

Use only as a product/UX reference for selecting a user's own BIN/CUE and
presenting controls/settings. Its modern Android/GPU/runtime requirements
are not evidence of Android 5.1, ARMv7, or GLES2 support. Do not substitute
its .NET/RecompOne runtime for PS1Recomp.

## What Crash 1 already implements

The current branch contains:

- SDL2 Android project shell with minSdk 22, targetSdk 28, and
  `abiFilters 'armeabi-v7a'`.
- Manifest requirement for GLES 2.0.
- `BootstrapActivity` for SAF BIN/CUE import, referenced-track validation,
  private storage, analysis/recompilation, compiler staging, module build/load,
  and crash/recovery reporting.
- `Crash1Activity` plus `Crash1TouchControlsView` for multitouch virtual
  controls. The overlay maps to SDL key events, preserving the existing
  runtime keyboard-to-PS1-pad path instead of creating a second input system.
- Android-specific GLES2 presenter and a versioned dynamic game-module ABI.
- Public CI packaging that excludes the retail disc and generated game code.

The public touch-controls workflow run
https://github.com/ale5is/pvz-port-c-unity/actions/runs/51592383663
completed successfully and produced artifact
`crash1-android5-api22-armv7-touch-controls`. This proves the APK packaging
job passed its configured checks. It does **not** prove that the generated
private game module was built or that the game entered a level.

The matching native audit
https://github.com/ale5is/pvz-port-c-unity/actions/runs/51592383494
and bootstrap/toolchain run
https://github.com/ale5is/pvz-port-c-unity/actions/runs/51592383503
also completed successfully. Their scope is native ABI/build and compiler
smoke validation, not physical-device gameplay.

## Integration rules

1. Keep SDL2 and its Java `SDLActivity` version matched. Add product behavior
   in subclasses/overlay views; do not fork SDLActivity unless a demonstrated
   API22 defect requires it.
2. Preserve the single input route:
   touch overlay -> SDL native key events -> existing runtime input mapping ->
   PS1 controller state. Add tests for pointer cancellation, simultaneous
   pointers, and release behavior; do not add an independent PS1 pad backend.
3. Keep the Android GLES2 presenter isolated behind Android build selection.
   Do not compile desktop OpenGL/GLES3 calls into the API22 binary. On Android,
   fail closed if the requested GLES2 SDL renderer cannot be created; do not
   silently select a desktop renderer.
4. Keep generated game code out of the public runtime shell. The public APK
   may contain the analyzer/recompiler/compiler and a stub-backed host runtime;
   the actual per-disc module is built privately after import.
5. Use app-private writable paths for toolchain, generated code, module,
   saves, and logs. Export crash reports to Downloads as already required.
6. Use Crash 3's SDL3 integration only as a design reference. Do not mix SDL2
   and SDL3 Java shims, JNI loading order, CMake targets, or shared libraries.
7. Treat Crash 2's ARMv7/TinyCC patch as unverified until its compiler can
   compile, load, and execute a small ARMv7 module on API22. Static patch
   applicability is not runtime compatibility.
8. Preserve desktop behavior: Android-only CMake/source selection must be
   guarded by `ANDROID`; no desktop renderer, WGPU, or backend is removed by
   Android-specific patches.

## Validation gates before calling Crash 1 playable

- Clean-checkout reproducibility of the pinned PS1Recomp patch series.
- API22 ARMv7 build of analyzer, recompiler, SDL2 host runtime, and module ABI.
- APK inspection: minSdk 22, GLES2 feature, only armeabi-v7a native objects,
  correct SDL2/main load order, and no retail data/generated game C++.
- On-device import of the user's BIN/CUE and every referenced track.
- On-device analyzer/recompiler execution and generated config validation.
- On-device Clang/LLD compile of the generated C++ into the versioned game DSO.
- Successful module load and ABI handshake.
- Real Crash 1 boot through intro, title/menu, N. Sanity Beach, and controllable
  gameplay; verify audio, touch controls, save/load, frame pacing, memory,
  and thermal behavior on the actual target device.
- Compare with a PS1 emulator on the same phone, same disc, same scene,
  resolution, filtering, and frame pacing. Do not infer a performance win from
  static recompilation alone.

## Immediate next implementation priorities

1. Exercise the actual app's compiler -> DSO -> module-load path with the
   private self-hosted build inputs; keep those inputs and outputs off public CI.
2. Add behavioral/instrumented touch-input tests around the existing SDL key
   bridge rather than relying only on source grep checks.
3. Re-run the current API22 ARMv7 packaging and native audit only when their
   relevant source changes; avoid redundant workflow dispatches.
4. Resolve the observed Sony Presents intro stall before spending time on
   performance tuning. The previous API22 x86 smoke showed guest input state
   changing, but the displayed intro did not advance. This remains a boot/
   progression blocker, not a confirmed touch-control defect.
5. Validate the resulting APK on the Philips/Mali-450 device. QEMU/x86 and
   CI packaging cannot substitute for this hardware gate.

## Legacy private precompiled workflow: do not confuse with the install-first target

`.github/workflows/crash1-private-armv7.yml` is a separate, self-hosted
Windows workflow. It stages private generated game C++ into the PS1Recomp
checkout and builds a real-game native runtime before packaging a local APK.
It also checks out the PSXRecomp Android and Tomba templates as build inputs.
This is a precompiled/private build route, not the desired install-first
workflow in which the user installs a public APK, selects their own disc on
the phone, and the phone compiles and loads its own private game module.

Do not dispatch that legacy private workflow as a substitute for testing the
on-device compiler/module path. It requires a dedicated self-hosted runner and
private inputs, and a successful APK assembly would still not prove device
gameplay. The public bootstrap workflow is the correct packaging path for the
install-first product; the next critical runtime proof is to exercise
`BootstrapActivity.compileGameModule()` and the versioned `dlopen` ABI with
a private generated source on the target device.
