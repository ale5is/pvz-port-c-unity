# Crash Bandicoot 1–3 — Android 5.1 / ARMv7 port status

Last verified: 2026-12-23
Target: Philips QM152E class device, Android 5.1/API 22, `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM.

## Repository safety

- Work branch: `port/crash-trilogy-android5-armv7`.
- Current work is isolated from `main`; do not merge or rebase this branch into the Horizon/PvZ project without a deliberate repository split.
- No retail disc, BIOS, generated game C/C++, extracted assets, audio, or proprietary build cache is committed.
- A physical wireless-ADB smoke test was performed on a Motorola moto g(20), Android 11/API30. The Android 5.1/API22 Mali-450 target remains unverified; no gameplay result is implied.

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

## Crash 1 — on-device analysis, compilation and module path integrated; CI/device gates remain

Pinned upstream: [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp), commit `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`, GPLv3. The private USA BIN was previously audited as SCUS-94900; its generated translation unit is approximately 4.0 MB / 788 functions. No disc, extracted executable, generated C++, config, BIOS, or private build output is committed or uploaded to public GitHub.

**Validated in CI:**
- Runtime/module audit [#51041426365](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51041426365) passed: Android 5.1/API22 ARMv7 GLES2 runtime build, ARMv7 analyzer/recompiler ELF and dependency checks, versioned module ABI, real wrapper linked against a synthetic ABI fixture, and a `fmt::print` header-only module link fixture.
- The same run passed the generated config path rewrite test. `Crash1Activity` passes `--config` with the absolute app-private `game.toml` path; the Android runtime changes CWD to that file's parent so relative disc and module paths resolve there.
- The public bootstrap source imports one BIN, its matching CUE and all referenced tracks through SAF; the analyzer extracts the boot EXE from the BIN, validates SCUS-94900, `ps1Recomp` emits the generated C++, and the app compiles a separate `libcrash1game.so` with the packaged ARMv7 compiler. The APK is designed to exclude BIN/CUE, boot EXE and generated game C++.

**Local Windows PC build (2026-12-22; source branch HEAD `4f382da113eccf93d8f72307a738ea649029c353`):**
- Installed Temurin JDK 17, Android SDK platform 34, NDK `28.2.13676358`, CMake `3.22.1` and Build Tools `34.0.0`.
- Checked out PS1Recomp `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`, applied the three pinned Android/ARMv7/module patches, and configured `armeabi-v7a`, API 22, SDL2 GLES2 with Vulkan disabled and `PS1RECOMP_USE_STUB=ON`.
- Local native build completed all 321 Ninja tasks and linked `libmain.so` plus `libSDL2.so`; both are ELF32/ARM shared objects. `libmain.so` depends on `libSDL2.so`, and SDL2 uses GLESv2/OpenSLES; no Vulkan, GLES3 or AAudio dependency was found.
- Gradle `:app:assembleDebug` passed on the PC. The current install-first bootstrap APK is 108,765,261 bytes, SHA-256 `d503ec8046d8f4149ba09925f391dc6a982654cb6207bb9899468f6caee16851`, saved locally under `artifacts/crash1-bootstrap/Crash1-Android5-API22-ARMv7-bootstrap-debug.apk`. `aapt` reports package `com.pavo.crash1`, minSdk 22, targetSdk 28, `armeabi-v7a`, and GLES 2.0. The embedded compiler ZIP SHA-256 matches its packaged checksum; analyzer/recompiler are ELF32/ARM; APK v1/v2 signature verification passed.
- The APK contains the on-device analyzer, recompiler, Clang/LLD archive, runtime headers and shared libraries, and no BIN/CUE, boot EXE or generated game C++. This is the install-first bootstrap, not a playable precompiled game. Android 5.1 compiler execution and physical-device gameplay remain unverified.

**Wireless ADB debug (2026-12-22; Motorola moto g(20), Android 11/API30):**
- The first install exposed a native stack overflow at `SDL_main+24` (`SIGSEGV` on `SDLThread`). Moving the large PS1 `Memory`, `SPU`, and `InputController` objects to the heap reduced the ARMv7 `SDL_main` stack frame from about 3.7 MiB to about 297 KiB. The initial native crash no longer reproduced.
- Native runtime output is now captured to `Crash1-runtime.log`; `RUNTIME-IN-PROGRESS.txt` survives process death. `BootstrapActivity` now finds both files in the SDL internal files root, builds a report, and saves it to Downloads.
- Verified on the device: on-phone Clang completed and produced `libcrash1game.so` (1,414,616 bytes); SDL2 GLES2/audio initialized, the disc mounted, and module ABI v1 loaded. A forced stop/relaunch displayed the recovery dialog and exported a 14,288-byte report containing native runtime output.
- **Remaining blocker:** the game display stayed black after 6,000 frame samples. SurfaceFlinger logged a stale SurfaceView buffer mismatch (`1469x670` versus active `1550x720`). This Android 11 smoke test does not validate the Android 5.1/Mali-450 target or playable gameplay. APK `Crash1-Android5-API22-ARMv7-native-log-recovery-debug.apk`, SHA-256 `48f888a3a6f7f952d31fcb26c8bebc2f1f58e5bea57eb22e42c2f01dd46118cf`, is retained locally; no private disc/generated game source was included in GitHub.

**Earlier bootstrap CI attempts (2026-12-22; superseded by the 2026-12-23 verification below):**

- Run [#51172199469](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51172199469) passed build-tools and cached compiler verification and successfully booted Android 5.1 ARMv7. The USTAR workaround failed because the Lollipop image does not provide `tar`; the remote `command -v tar` guard stopped extraction, and old `adb shell` behavior did not surface that remote nonzero status as the host step failure. The following `ls`/`chmod` checks exposed the missing files.
- Run [#51176396125](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51176396125) confirmed the absence of `tar`. The DEX helper in [#51179718802](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51179718802) and the app-matching `ZipInputStream` helper in [#51179911153](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51179911153) both extracted all 3,062 ZIP entries on Android 5.1 and verified executable Clang. Direct invocation in [#51183440583](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51183440583) reached Clang but failed with `Illegal instruction`. ELF attributes and `_start` disassembly confirm NEON instructions in the toolchain; NDK r28 enables NEON for ARMv7 by default. Run [#51187314265](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51187314265) tried explicit QEMU1 `-cpu cortex-a8`, but the Android guest stayed ADB-offline. Run [#51189297899](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51189297899) copied the API22 `kernel-qemu` to the `-armv7` name but the emulator selected QEMU2 and rejected the pre-3.10 kernel. Run [#51190593081](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51190593081) confirmed Emulator 30's archive omits the classic ARM executable. The next run added `emulator64-arm` from SDK Tools 25.2.5 and selected `-engine classic`; it reached QEMU1 but aborted because its Qt5 runtime libraries were absent. The current workflow also extracts the legacy `tools/lib64` runtime and prepends its Qt5 library path. Google's Emulator 29.0.10+ supports pairing the newer launcher with previous QEMU1 binaries. The next API22 smoke is pending; no CI C++ link/run or CI APK artifact packaging has passed yet.
- Run [#51193500566](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51193500566) passed Android 5.1 ARMv7 boot with NEON, extracted all 3,062 compiler ZIP entries and executed Clang successfully (`-print-resource-dir`). The C++ compile then failed because Android 5.1 had no usable default temporary directory (`clang++: unable to make temporary file`). The current revision creates `$REMOTE/tmp` and sets `TMPDIR` for Clang query, compilation and execution. The next CI run will verify this fix.
- Run [#51197111152](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51197111152) passed the same Android 5.1 boot, archive extraction and Clang startup after the `TMPDIR` fix. C++ linking exposed two omitted ARMv7 runtime archives: Clang's triple-specific `libclang_rt.builtins.a` and `libunwind.a`. The current workflow copies the NDK builtins archive to Clang 20's expected target-triple path, adds NDK `libunwind.a` to the ARM resource directory, verifies both files and repairs the existing v3 cached ZIP in place to avoid rebuilding LLVM/Clang.
- Run [#51204551929](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51204551929) confirmed the archive extraction and Clang resource query again, but the diagnostic shell command itself had a nested-quote syntax error before the compile command ran. Run [#51204658598](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51204658598) repeated that old syntax error. The smoke commands are now stored in separate shell variables; their exact nested command-substitution syntax passed local `bash -n` validation.
- Run [#51207271474](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51207271474) did not reach emulator boot: `sdkmanager` timed out while preparing the Android 5.1 ARMv7 Google APIs system image. The current workflow retries SDK package installation up to four times and verifies `system.img` and `ramdisk.img` before proceeding.
- Run [#51208679492](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51208679492) successfully booted Android 5.1/API22 ARMv7, extracted all 3,065 compiler ZIP entries with the API22-compatible Java helper, queried Clang's resource directory, compiled and linked the C++ smoke program (`CLANG_COMPILE_EXIT=0`), and executed it successfully (`SMOKE_RUN_EXIT=0`, program output `3`). The job was marked failed only because the assertion compared the entire output to `3`; Android 5.1 linker warnings were included in the captured output. The smoke program now emits a unique `CRASH1_SMOKE_RESULT=3` marker and the verifier matches that exact line while allowing linker warnings. Local shell syntax and warning-tolerant output-filter checks pass. The next run must confirm the corrected assertion and finish the APK packaging job.
- Run [#51191466243](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51191466243) proved the old kernel reaches QEMU1 and the legacy Qt5 runtime loads; it exposed the unsupported `swiftshader_indirect` setting, now replaced by QEMU1's `swiftshader` mode.
- Earlier run [#51164933266](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51164933266) booted Android 5.1 ARMv7 and failed because the image has no `unzip`. The initial attempt in [#51157622984](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51157622984) exposed eight pairs of NDK headers whose names differ only by case on macOS; the archive had no exact duplicate entries. The workflow avoids host-side extraction entirely.
- Native runtime/module audit [#51144938958](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51144938958) passed all 28 steps: API22 ARMv7 GLES2 runtime and SDL2 build, analyzer/recompiler ELF checks, versioned module ABI, wrapper fixture, fmt link fixture and config-path rewrite.
- Compiler and analyzer/recompiler artifacts are uploaded before emulator smoke, so a smoke failure does not discard the completed expensive builds. App-side cache markers include SHA-256 fingerprints for generated C++/config, runtime libraries, wrapper inputs and the compiled game module.
- An earlier local Windows bootstrap APK was built and verified as documented above, but it predates the latest `TMPDIR` app fix and is not the current release candidate. The updated GitHub Actions APK artifact remains pending; the older runtime-only APK from run #51025755981 lacks self-hosted Clang/LLD and is not the requested product.

**Not yet verified on the target Philips Android 5.1/Mali-450 device:** compiler peak RSS/time/free-space under its 1-GiB limit; Crash 1 boot/gameplay; audio, controls, saves, frame pacing, memory use, thermals and GLES2 presentation. The separate moto g(20) Android 11 test did compile and load the private module, but its screen stayed black and is not evidence of target-device compatibility.

**Earlier build attempts:**
- The first full Clang/LLD attempt was not just slow: run [#51027594917](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51027594917) reached 2,815/2,874 Ninja tasks in about 71 minutes, then failed in `lld/MachO/Arch/ARM64.cpp` because Ubuntu lacks Apple's `mach-o/compact_unwind_encoding.h`.
- The current correction adds `patch_lld_android_elf_only.py`, which restricts LLD to its ELF backend and `ld.lld` driver, avoiding Mach-O, COFF, MinGW and WebAssembly backends. The cache and app compiler marker are bumped to `elf-only-v3`; CI also checks that non-ELF LLD targets are absent from Ninja's graph.
- Bootstrap run [#51042635929](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51042635929) was still configuring the previous broad LLD build. New run IDs for the ELF-only correction will be recorded after the next push; no verified install-first APK exists yet.
- Runtime/module audit [#51041426365](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51041426365) passed with `-Bsymbolic-functions`, preserving cross-DSO exception RTTI.
- Earlier PC-built/runtime-only APKs are not the install-first on-device compiler product.

**Not yet verified:** execution of analyzer/recompiler and Clang from app-private storage on the actual phone; compiler peak RSS/time/free-space on the 1-GiB device; generated module load through the versioned ABI; game boot, gameplay, audio, controls, save/load, frame pacing, thermals or Mali-450 rendering. CI success is not a physical-device result.

The importer currently accepts one BIN plus its CUE and track files in one SAF multi-select operation. If the user's copy is a `.7z`/`.zip`, extract it first; split/multi-BIN CUE layouts and subdirectory track paths are not currently supported. All game data and generated C++ remain in app-private storage and must never be sent to GitHub Actions.
The importer now checks provider-reported file sizes against private free space before copying and reserves 128 MiB for analysis/compilation; if a provider omits sizes, streaming-copy errors are caught and the incomplete staging directory is removed. Before compiling the generated game, the app now compiles, links and runs a C++ smoke executable inside its own private directory; the game compile fails closed below 192 MiB reported available RAM or 128 MiB free private storage, and clears stale temporary compiler output before retrying. Subprocess output is captured through API22-compatible input pipes; an API26-only ProcessBuilder file-redirection call was removed and a CI guard prevents regressions. These new app-side checks still require the latest APK build and physical-device validation.

## Latest Crash 1 verification — 2026-12-23

- Runtime/module ABI audit [#51230608548](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51230608548) passed on commit `78b217f853fcf0dbe9ade190487884aa21c73560`.
- Bootstrap run [#51230608681](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51230608681) built/restored the ARMv7 compiler, built the analyzer/recompiler tools, booted Android 5.1/API22 ARMv7 under QEMU1, extracted all 3,065 compiler ZIP entries, queried Clang's resource directory, compiled and linked the C++ smoke program, and executed it successfully (`CRASH1_SMOKE_RESULT=3`). The job failed only in the final host-side ELF inspection: `llvm-readelf | grep -q` returned exit 74 under `pipefail`; this was not a compiler, linker, emulator, or smoke-program failure. The workflow now writes readelf output to files before matching it; the rerun and APK packaging are pending.
- A separate local `sdk_phone_x86` Android 5.1.1/API22 emulator run (x86 ABI, not ARMv7) reached the `Sony Computer Entertainment America Presents` screen. ADB keyboard input reached the PS1 pad (`Z -> Cross`, `Enter -> Start`). After Cross, the display became black while the runtime continued through repeated 480-VBlank timed waits; snapshots showed `gp0_words=15` and `nonblack_320x240=0`. The app remained alive and retained its runtime marker; no Crash 1 native crash was identified. This is not a playable boot and does not validate the Philips/Mali-450 target.
- One `SIGPIPE` in the emulator crash buffer belonged to the temporary diagnostic `cat` process used to copy the log, not `com.pavo.crash1`.

## Next engineering gates

1. Rerun the self-hosted ARMv7/API22 Clang/LLD workflow with file-backed ELF checks; require the complete bootstrap APK job and artifact to pass.
2. Inspect the produced APK's minSdk 22, ARMv7 ABI, GLES2 dependencies, bundled compiler/runtime, signature, and absence of private game data.
3. Continue investigating the black transition after the Sony splash without treating the x86 emulator as an ARMv7 result; verify app-private import, generated module load, and first-level boot.
4. Install on the actual Philips Android 5.1/Mali-450 device; measure compiler memory, time, storage, game RAM, frame pacing, audio, controls, saves, and thermals before claiming support or 60 FPS.
5. Keep Crash 2 and Crash 3 separate; do not infer their readiness from Crash 1's shared Android toolchain or runtime work.
