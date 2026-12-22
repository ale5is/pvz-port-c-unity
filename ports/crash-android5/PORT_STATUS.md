# Crash Bandicoot 1–3 — Android 5.1 / ARMv7 port status

Last verified: 2026-12-22  
Target: Philips QM152E class device, Android 5.1/API 22, `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM.

## Repository safety

- Work branch: `port/crash-trilogy-android5-armv7`.
- Current work is isolated from `main`; do not merge or rebase this branch into the Horizon/PvZ project without a deliberate repository split.
- No retail disc, BIOS, generated game C/C++, extracted assets, audio, or proprietary build cache is committed.
- Build evidence is limited to the exact CI gates listed below. No physical-device result is implied.

## Crash 2 — Android package build PASS

Source project: [chromirked/Crash2Recomp-Android](https://github.com/chromirked/Crash2Recomp-Android), pinned by this branch at `c50682718390e0f348ea366a9f14f8cb51ec7e47`. Its Android app was originally ARM64/API28+; this branch carries a patch for ARMv7/API22.

Framework: [igawa6/Tomba2RecompDS](https://github.com/igawa6/Tomba2RecompDS), pinned at `bc5b8561e655bd32a6c2c3f6753cc2d47df83014`. TinyCC is pinned by the upstream fetch script.

Successful full APK run: [GitHub Actions #50931683927](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50931683927), source commit `f95ba971f20235f28838976153d950e36a482b6d`.

Verified steps:
- Crash 2 Android project patch applied.
- TinyCC ARMv7 atomic ABI patch staged and applied.
- ARMv7 PSXRecomp software-renderer/fiber patches applied.
- ARMv7 context-switch test passed under QEMU.
- OpenBIOS generator built and generated the pinned backend.
- Android ARMv7 toolchain, runtime and assets built.
- API22 `armeabi-v7a` debug APK assembled.
- APK SDK floor, native ELF ABI, GLES2 manifest and absence of Vulkan/AAudio/GLES3 dynamic dependencies verified.

Artifact: `crash2-android5-api22-armv7-debug-apk`, 18,883,876 bytes, SHA-256 `f698a4cc67affd41bc34fe14b1e0fa1b5b5595e4671bb95ecf8203306a4d3de8`. [Open run / download artifact](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50931683927). Artifact retention ends 2027-01-05.

**Not verified:** install/launch on the Philips device, disc import, on-device game generation, game-module compilation, Crash 2 boot, gameplay, sound, controller, save/load, frame pacing, memory use or Mali-450 rendering.

The upstream app's documented on-device generation requires about 3 GB free storage. The target class has 1 GiB RAM; the current APK build is not evidence that on-device generation will fit. A host-generated ARMv7 module or a separately measured lower-memory pipeline is still needed.

## Crash 3 — source selected; ARMv7 fiber port under test

Game project: [alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp](https://github.com/alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp), current audited commit `e6984dd0e73bdf21f36095b525c91739d2ce90f2`.

- Game ID: `SCUS-94244`.
- Requires the user's own USA disc and SCPH-1001 BIOS. The project manifest records the BIOS as 524,288 bytes, SHA-256 `71af94d1e47a68c11e8fdb9f8368040601514a42a5a399cda48c7d3bff1e99d3`.
- Framework pin: [Alexbeav/psxrecomp](https://github.com/Alexbeav/psxrecomp), `b3bb8c59cbd2446f6fd74234a0f3638ba6113e32` (PSXRecomp pin I 0.1.26). This is not the same source revision as the Crash 2 Android framework.
- Framework uses a POSIX `ucontext` fiber backend. Its trampoline reconstructs a pointer with `(uintptr_t)hi << 32`, which is invalid on 32-bit ARM; API22 bionic `ucontext` availability also needs to be avoided/verified.
- Added `psxrecomp-crash3-armv7-fiber.patch`: a dedicated ARMv7 AAPCS/VFP context switch that saves r4-r11, SP/LR, d8-d15 and FPSCR.
- Added `.github/workflows/crash3-armv7-fiber.yml`: applies the patch, runs the existing context-switch/VFP/FPSCR smoke under QEMU, and compiles the backend with NDK API22 Clang.

QEMU fiber smoke, NDK API22 fiber object compilation, and Android CMake configure passed. The shared-runtime build reached 100% and linked the library, but CI failed at its post-build lookup: the framework's `psxrecomp_add_runtime_target()` assigns `OUTPUT_NAME` from the game's `EXE_NAME` after the earlier Android target setup. The emitted file was therefore `libCrash_Bandicoot_3__Warped_Recompiled.so`, not the required SDL Android name `libmain.so`.

The API21 clock correction is also applied: the Android-only integration script substitutes `clock_gettime(CLOCK_MONOTONIC)`, available from API 21, while preserving the Windows QueryPerformanceCounter path and desktop behavior. The failure was not a compiler/linker error; it was a real packaging-contract failure after linking. A focused regression test now checks that `OUTPUT_NAME=main` is set **after** `psxrecomp_add_game_runtime()` returns, so the framework helper cannot overwrite it. The workflow applies the correction to the pinned game CMake file and requires the resulting `libmain.so` to be ELF32/ARM/DYN.

The SDL 3.4.10 Java activity loads `libSDL3.so` before `libmain.so`; the original framework CMake forced SDL static-only, which would leave the Android Java JNI loader without its SDL3 shared library. The Android patcher now builds SDL3 shared-only while preserving the desktop static settings, and CI checks both ELF32/ARM shared objects plus the `libmain.so` dependency on `libSDL3.so`.

The Android process also cannot write beside `argv[0]`: SDLActivity loads `libmain.so` from the APK's read-only native-library directory, while the framework normally anchors all settings, BIOS/disc caches, saves and memory cards beside that path. The patcher now redirects the Android executable-directory resolver to SDL's app-private `SDL_GetPrefPath("Pavo", "Crash3")`; it throws on failure rather than silently attempting writes beside the .so. Desktop behavior remains unchanged. The focused patcher test now pins this path override and its fail-closed behavior.

Failed runs that exposed the output-name issue: [#50939887829](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50939887829) and [#50939875177](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50939875177). First correction run [#50945220966](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50945220966) exposed a workflow-ordering mistake, which was corrected. Run [#50945571976](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50945571976) verified the native `libmain.so`/`libSDL3.so` ELF32/ARM/DYN pair and SDL3 dependency. Run [#50948082623](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50948082623) passed the complete SDL3 API22/ARMv7 APK workflow, including the Java bootstrap, SAF BIOS/disc import flow, manifest GLES2/minSdk checks, and packaged ELF dependency checks. Artifact `crash3-android5-api22-armv7-stub-debug-apk`, SHA-256 `3166cb0e9160baa4e1691513db43ce0d869b821686182bcf4f9919712b366db8`. This is still a stub-backed package, not playable Crash 3; generated game C and physical-device validation remain required.

The Crash 3 framework is PolyForm Noncommercial 1.0.0. The project is not an MIT-only runtime; preserve and review both project and framework notices.

## Crash 1 — on-device analysis/code generation implemented; native compile and module loading pending

Preferred candidate: [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp), pinned for audit at `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`, GPLv3. It reports Crash 1 USA SCUS-94900 running through levels on desktop and uses BIOS HLE, so no retail BIOS file is required. The supplied USA BIN was privately parsed: ISO9660 95 files, boot executable SCUS_949.00 extracted from the same image, entry point 0x8003E018, 845 analyzer functions (170 PsyQ matches), and 788 functions emitted into 4,014,138 bytes of C++. The 229 masked-hash and 65 full-hash collisions are ambiguous upstream signatures that the matcher intentionally drops, avoiding incorrect HLE mappings; affected functions remain for recompilation, so review HLE coverage (170 matches/57 HLE entries) during runtime validation. No disc, extracted executable, config, or generated C++ was committed.

The install-first Android bootstrap now selects the user's own BIN/CUE and referenced tracks, runs the ARMv7/API22 `ps1Analyzer` and `ps1Recomp` executables with the bundled PsyQ data, and writes the generated C++ plus app-relative `game.toml` into app-private storage. The separate `.boot.exe` picker requirement is removed; the analyzer extracts it from the selected BIN. The code validates SCUS_949.00, checks storage, bounds tool execution to 30 minutes, and stages generated output/config with rollback. This pipeline is implemented in source but **has not yet been executed on the physical Android 5.1 phone**.

Latest public bootstrap APK build: [GitHub Actions #51025755981](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51025755981), source commit `8701cf6ad3ceb43525054dc508f8ae8a1c1d79f2`. It passed native ARMv7/API22 build, analyzer/recompiler ELF/dependency checks, config rewrite tests, Gradle APK assembly, minSdk/targetSdk/ABI/GLES2 checks, and verification that no BIN/CUE/boot EXE/generated C++ is packaged. APK size: 10,714,471 bytes; APK SHA-256: `7855d8da1ac1d93913323f0c0ba4bd12a2e5cbf6b828c7c011e14ccf9428e673`. Actions artifact archive SHA-256: `6dc0da0ded0a26104f71702df7213e9cd88ca0e0db6508a0c5d0d12f7e6f5dca`. The APK still contains a stub-backed `libmain.so`/SDL2 runtime and intentionally stops after C++ generation; it is not a playable Crash 1 build.

**Remaining blockers:** an on-phone C++20 compiler or C99/TinyCC-compatible generation path, a stable C ABI/runtime module loader, and actual Android 5.1 execution/RAM/storage/performance tests. The standard NDK's compiler binaries run on the PC host, not on ARMv7 Android. TinyCC cannot compile the current C++ output directly; an opt-in C99 backend plus C wrappers/exception propagation is being evaluated. A separate private PC build can compile the user's private generated C++ for ARMv7, but that does not meet the requested compile-on-phone workflow. No private inputs or generated game code are uploaded to public GitHub. The Mali-450 device has not yet been tested. Full findings and next steps: `CRASH1_ON_DEVICE_RECOMPILATION.md` and `CRASH1_ANDROID_RUNTIME_AUDIT.md`.

## Next engineering gates

1. Crash 1: provide a compiler that can actually run on ARMv7/API22 or implement/test a C99 emitter for TinyCC; split the runtime host from a generated game module with a versioned C ABI; then compile, load and boot the selected user's own disc on the phone without uploading private inputs.
2. Crash 2: host-generate and cross-compile the game module from the user's own disc. The current 18.88 MB APK verifies the API22/ARMv7 package build only; it does not prove game-module compilation or boot. Avoid on-device generation until the roughly 3 GB storage requirement is measured against the 1 GiB device.
3. Crash 3: obtain the user's own `SCUS-94244` disc and SCPH-1001 BIOS, host-generate and compile the game C, and keep both inputs private. The successful 8.56 MB APK is still stub-backed.
4. For all three titles, perform install/import/boot, first-level, audio, controls, save/load, frame pacing, RAM and thermal validation on the Philips QM152E/Mali-450 device before claiming support or 60 FPS.
