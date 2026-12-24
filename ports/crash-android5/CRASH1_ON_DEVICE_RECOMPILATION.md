# Crash 1: on-device recompilation design and feasibility

Updated 2026-12-24. This document tracks the install-first, select-disc,
compile-on-phone product. The earlier private precompiled APK is not this
product and must not be presented as such.

## Latest validation snapshot (2026-12-23; Java config logic compiled and tested in API22 x86 harness; updated ARMv7 packaging pending CI)

- Bootstrap run [#51164933266](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51164933266), source commit `db8697d`, passed the ARMv7 analyzer/recompiler build and cached Clang/LLD artifact verification. The emulator booted Android 5.1 ARMv7, but smoke failed because `/system/bin/sh` has no `unzip` command; the compiler was not invoked and APK packaging was skipped.
- The ZIP-to-PAX-TAR attempt in [#51168941546](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51168941546) transferred the archive but did not leave `toolchain/bin/clang` at the expected location. The USTAR attempt in [#51172199469](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51172199469) booted Android 5.1 and transferred the archive but also failed to leave the expected compiler path. [AOSP's Lollipop utility inventory omits `tar`, while the Marshmallow Toybox inventory includes it](https://chromium.googlesource.com/aosp/platform/system/core/+/upstream/shell_and_utilities/); the API22 emulator confirmed `command -v tar` fails. The workflow now uses a DEX helper and `java.util.zip.ZipInputStream` on the device, matching the app's own compiler extraction path.
- Run [#51172199469](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51172199469) booted Android 5.1 ARMv7 successfully and transferred the 232,089,600-byte USTAR archive, but failed when `chmod` could not find `toolchain/bin/clang`. The archive extraction path is not yet verified. A diagnostic workflow revision now prints the USTAR member listing, verbose extraction output and resulting `bin` directory, and includes the extraction log if tar exits unsuccessfully.
- Runs [#51179718802](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51179718802) and [#51179911153](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51179911153) proved ZIP extraction on Android 5.1: both extracted all 3,062 entries and found executable `bin/clang` (71,523,252 bytes); the latter uses the exact `ZipInputStream` API used by the app. The direct Clang run [#51183440583](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51183440583) then failed with `Illegal instruction`. ELF attributes and disassembly identify NEON instructions in Clang's startup code. NDK r28 enables NEON by default for ARMv7; the QEMU1 AVD's default CPU does not expose it. Run [#51187314265](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51187314265) tried explicit `-cpu cortex-a8`, but the guest remained ADB-offline. Run [#51189297899](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51189297899) renamed the API22 kernel to `kernel-qemu-armv7` but the emulator still selected QEMU2 and rejected the pre-3.10 kernel. Run [#51190593081](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51190593081) confirmed Emulator 30's archive omits its QEMU1 ARM binary. The next run added `emulator64-arm` from SDK Tools 25.2.5 and selected `-engine classic`; it reached QEMU1 but aborted because the Qt5 runtime was missing. The current workflow also extracts the old `tools/lib64` runtime and prepends its Qt5 library directory; the rerun is pending.
- Run [#51193500566](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51193500566) passed the Android 5.1 ARMv7/NEON boot, extracted all 3,062 compiler archive entries and successfully invoked Clang to report its resource directory. The subsequent C++ compile failed with `clang++: error: unable to make temporary file: No such file or directory`, because the API22 shell environment did not supply a writable default temporary directory. The current revision explicitly creates `$REMOTE/tmp` and exports `TMPDIR` in the CI smoke. The same fix is applied to `BootstrapActivity.runCompilerSmokeTest()` so the app's first-launch smoke compile and runtime inherit an app-private temporary directory; the game-module compile already had its own `gameRoot/tmp` and `TMPDIR`.
- Run [#51197111152](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51197111152) passed Android 5.1 ARMv7/NEON boot, ZIP extraction (3,062 entries), Clang startup and resource-directory selection after the `TMPDIR` correction. C++ compilation reached LLD but failed because the archive omitted Clang 20's target-triple `libclang_rt.builtins.a` path and `libunwind.a`. The current workflow adds the NDK ARMv7 builtins archive under `lib/clang/20/lib/armv7a-unknown-linux-android22/`, copies NDK `libunwind.a` into `lib/clang/20/lib/linux/arm/`, verifies both, and repairs the existing cached ZIP in place so LLVM/Clang does not need to be rebuilt.
- Run [#51204551929](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51204551929) exposed a nested-shell-quoting error in the diagnostic command before C++ compilation; run [#51204658598](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51204658598) repeated the same older revision. Run [#51207271474](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51207271474) passed build-tools and cached compiler verification but timed out downloading the API22 ARMv7 Google APIs image in `sdkmanager`, before emulator boot. The current workflow retries SDK package installation up to four times and checks both system and ramdisk images.
- Run [#51208679492](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51208679492) successfully booted Android 5.1/API22 ARMv7, extracted all 3,065 compiler ZIP entries using the API22 Java helper, queried Clang's resource directory, compiled and linked the C++ smoke program (`CLANG_COMPILE_EXIT=0`), and ran it (`SMOKE_RUN_EXIT=0`, output `3`). The job failed only because the assertion compared all captured output to `3`; Android 5.1 linker warnings were included. The smoke source now emits `CRASH1_SMOKE_RESULT=3` and the verifier checks that exact line while tolerating linker warnings. Local `bash -n` and warning-tolerant output-filter checks pass. A new run must confirm the assertion and complete APK packaging.
- Run [#51191466243](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51191466243) proved that QEMU1 launches with the API22 kernel and loads the legacy Qt5 runtime; it exposed the unsupported `swiftshader_indirect` setting, which was replaced with QEMU1's supported `swiftshader` mode.
- An earlier Windows bootstrap APK exists at `artifacts/crash1-bootstrap/Crash1-Android5-API22-ARMv7-bootstrap-debug.apk` (108,810,175 bytes, SHA-256 `1e22bb6d195db3255f87524f0e6f0d61a6fe0478f97f05d4dd15e6803c828f04`). It was built at 02:03 on 2026-12-23 and predates runtime config v3, the `libapi_DMACallback` patch and the latest Java table-merge validation; do not treat it as the current candidate. It contains the ARMv7 analyzer/recompiler and 98,250,536-byte Clang/LLD archive, but no BIN/CUE, boot EXE or generated game C++. The current `BootstrapActivity` compiles in the API22 x86 harness; the updated ARMv7 APK still needs to be packaged by the corrected workflow.
- Earlier compiler run [#51144437063](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51144437063) passed Clang/LLD configuration and the reduced Ninja graph check, and is building the 2,684-task compiler graph. Its build-tools job passed. This run can seed the compiler cache, but its app source predates the newest generated-output hash checks.
- Native runtime/module audit [#51144938958](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51144938958) passed all 28 steps at commit `e9adc13fd33967a2913814385862244535149bc2`: Android API22 ARMv7 GLES2 runtime and SDL2 build, analyzer/recompiler ELF checks, versioned module ABI, real wrapper fixture, fmt header-only/link flags and generated config-path rewrite. The same audit is running on the latest source in [#51145335744](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51145335744).
- The emulator failure in [#51096297912](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51096297912) was QEMU2 rejecting the ARM guest (`CPU Architecture 'arm' is not supported by the QEMU2 emulator`). The attempted Linux legacy-emulator download was also invalid; the workflow now builds on Ubuntu and moves the API22 ARMv7 emulator smoke test to a separate `macos-15-intel` job using Google's legacy Darwin Emulator 30.0.26 package. This new smoke path has not passed yet.
- The compiler ZIP is cached and uploaded before the emulator smoke test. A failure to boot the emulator should therefore no longer discard the finished compiler package or require another full LLVM build.
- App-side cache integrity was hardened: generated C++ and config hashes are stored in the generation marker; compiler staging checks the packaged archive SHA-256; compiler smoke markers include runtime-library fingerprints; and module markers include runtime libraries, source/config/wrapper inputs, and the output DSO SHA-256.
- The earlier runtime-only APK from [#51025755981](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51025755981) lacks the self-hosted Clang/LLD package and is not the requested product. The earlier Windows bootstrap artifact is documented above but predates runtime config v3 and the DMACallback patch. The updated GitHub Actions bootstrap artifact remains pending until the corrected smoke assertion and packaging complete.

**Not verified:** the corrected smoke assertion and updated GitHub Actions APK artifact assembly; first-launch SAF import; analyzer/recompiler/compiler execution from app-private storage on the actual Philips device; generated DSO loading; Crash 1 boot/gameplay; audio, controls, save/load, frame pacing, memory, thermals or Mali-450 rendering. CI emulator evidence is not physical-device evidence.

## Runtime config v3 (2026-12-23)

The analyzer output does not provide the Crash-specific memory-mapped CD-ROM mirrors and timing configuration required by the game. `BootstrapActivity` now rewrites the app-private `game.toml` with `[memory_init]` mappings for `0x80055864` through `0x80055870`, `[bss_mirrors]` mappings `cd_sync_byte = 0x8005587C` and `cd_ready_byte = 0x8005587D`, plus `[timing]` values for the RCNT tick, GPU environment and interrupt stack. The recompiled `CD_sync` routine reads these two BSS bytes directly; without the mirrors, the runtime's atomic CD state can be complete while the game continues waiting. The generated marker includes `crash1-runtime-config-v3`, so older generated configs are invalidated and regenerated. The host-side `prepare_android_game_config.py` helper mirrors these defaults, preserves unrelated settings and fails closed on conflicting required values. Its six tests pass; a standalone Java harness also passes partial-table merge, unrelated-value preservation, missing-table insertion, and conflict/duplicate rejection.

The PSY-Q import patch `ps1recomp-libapi-dmacallback.patch` adds a unique full-hash signature for the 48-byte `libapi_DMACallback` trampoline, the analyzer allowlist entry, and runtime aliases to the shared callback handlers. The x86/API22 emulator verified callback registration, DMA channel-4 completion, and delivery of the SPU event. It renders the original Sony Presents intro. A diagnostic `PS1_INPUT_TRACE` build confirms Cross and Start change guest pad words and `title_state`, but repeated Cross taps leave the same intro frame displayed; input delivery works while boot/menu/presentation progression remains blocked. Menu/gameplay, touch controls, audio and ARMv7 physical-device validation are still pending.

The readelf pipeline verifier was corrected in commit `798d608f`: `readelf` output is captured before matching, avoiding `SIGPIPE` under `pipefail`. The GitHub Actions result for that push is checked separately; a local shell syntax check alone is not treated as a CI pass. Bootstrap run `51355206400` reached packaging but failed on an incorrect SDL2 `SDL_config.h` path; the working-tree workflow now discovers the generated header under the SDL2 build tree, and the rerun is pending.

## LLVM/LLD cross-build correction (2026-12-22)

The first full Android Clang/LLD build was not merely slow: an observed CI run
expanded the LLD target graph to 2,874 tasks, reached 2,815 tasks in about 71
minutes, then failed in the Mach-O backend because Ubuntu lacked Apple's
mach-o/compact_unwind_encoding.h. Android only needs the ELF linker backend.
The new pinned-source patch script guards COFF/Mach-O/MinGW/wasm backends,
links the LLD driver only with lldCommon + lldELF, and restricts its driver
dispatch and symlink to ELF/ld.lld. The compiler cache key and app compiler
marker were bumped to elf-only-v3. The reduced graph passed in run #51144437063. The first Android emulator
smoke attempt [#51096297912](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51096297912)
failed because the modern QEMU2 emulator cannot run the ARM guest image. A
Linux legacy-emulator package was then attempted but was not a valid download
target. The workflow now uses the documented Intel macOS legacy emulator
package in a separate `macos-15-intel` job, with the API22 ARMv7 image. This
replacement has not yet passed; do not treat the compiler as runtime-validated
until the packaged Clang/LLD compile/link/run smoke test succeeds.

## Required user flow

1. Install an API22 / ARMv7 / GLES2 bootstrap APK. It contains the Android
   runtime shell, ARMv7 analyzer/recompiler executables, and the on-device
   Clang/LLD toolchain, but no retail disc, extracted executable, generated
   game C++, or precompiled Crash game.
2. Extract the user's own archive first if it is `.7z` or `.zip`, then select
   the single BIN, matching CUE, and every CUE-referenced track together with
   Android's Storage Access Framework. Copy them to app-private storage. The
   importer currently supports one BIN and CUE BINARY, MOTOROLA, or WAVE track
   declarations; split/multi-BIN CUE layouts are rejected.
3. Analyze the selected BIN on the phone. The pinned `ps1Analyzer` already
   accepts a `.bin`, parses its ISO9660 filesystem, reads `SYSTEM.CNF`, extracts
   the boot executable to `<bin>.boot.exe`, analyzes it, and writes the
   recompiler TOML. The user must not need to supply a separately generated
   `.boot.exe`.
4. Run the pinned `ps1Recomp` against that generated TOML and emit
   `recompiled_out.cpp` in app-private storage.
5. Compile that generated C++ for the phone's `armeabi-v7a` ABI, link it with
   the ARMv7 PS1 runtime, then launch the resulting game module. Before the
   game build, the app compiles and runs a small C++ smoke program from its own
   private files directory to verify the compiler, linker and executable policy.
6. Cache the build against generated-source/config hashes and tool/module
   versions. Importing a new disc invalidates the generated output; reuse a
   matching module on later launches.

## Verified source facts

- Audited upstream is `PS1Recomp/ps1-recomp` at
  `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`.
- `ps1Analyzer` and `ps1Recomp` are independent CMake executable targets.
  The Android app runs their ARMv7/API22 ELF executables with `ProcessBuilder`
  from app-private storage; this flow does not depend on a JNI wrapper.
- `ps1Analyzer` accepts BIN directly and extracts the boot executable from
  that BIN. `BootstrapActivity` relies on this extraction; the user does not
  select a separate `.boot.exe`.
- Analyzer and recompiler use C++20, ELFIO, toml11 and fmt. The analyzer also
  loads `psyq_signatures.toml` (about 1.13 MB at the audited revision) and
  `psyq_metadata.toml`; these data files must be packaged as tool data or
  embedded in the native analyzer.
- The private previous output was about 4.0 MB of generated C++ for 788
  functions. That source is not a prebuilt Android module and cannot be
  executed by the existing runtime until it has been compiled and linked.
- `BootstrapActivity` imports BIN/CUE/tracks, runs the packaged ARMv7 analyzer
  and recompiler in app-private storage, preserves generated C++ plus rewritten
  `game.toml`, stages the Android ARMv7 compiler, and compiles a separate
  `libcrash1game.so` module. `Crash1Activity` passes the absolute config path
  to SDL; the runtime changes its working directory to the config's private
  game directory so relative disc/module paths resolve consistently.
- Before compiling the game, the app verifies the packaged Clang can compile,
  link and execute a C++ smoke binary entirely from app-private storage. The
  full game compile fails closed below 192 MiB reported available RAM or 128
  MiB private free storage, and removes stale temporary output before retrying.
- All subprocess logs are captured by draining Process.getInputStream() into
  private files. The Android API 26-only ProcessBuilder file-redirection calls
  have been removed; a CI source guard prevents them from returning to this
  minSdk 22 app.

## Failure reports and diagnostics

The bootstrap now creates a text report whenever BIN/CUE import, analyzer /
recompiler execution, compiler staging, game-module compilation, or game
launch fails. The report includes the failed stage, full Java exception stack
trace when available, Android version/API, device manufacturer/model, ABI, and
the tails of available analyzer, recompiler and compiler logs. It deliberately
does not include the user's BIN/CUE, extracted boot executable, generated game
C++, or other disc contents.

- The report is first retained in app-private storage, then exported to the
  public `Downloads` directory as `Crash1-error-<timestamp>.txt`.
- Android 10+ uses the Downloads MediaStore collection (tested by compilation;
  device write/read still needs runtime verification). Android 5.1–9 uses the
  public Downloads directory; Android 6–9 requests storage permission only
  when needed.
- The failure dialog provides **Copy log** and **Save to Downloads** actions.
  Uncaught Java exceptions also write a report before the normal Android crash
  handler is invoked.
- Native process termination (for example, SIGSEGV/SIGABRT inside SDL or the
  game module) is not interceptable by the Java uncaught-exception handler;
  Android's native tombstone/logcat remains the source for those failures.

The Java source compiles against the installed Android API 34 SDK and the
manifest parses as XML. Local Gradle `:app:assembleDebug` also passed with the
updated bootstrap source. The resulting APK reports minSdk 22, targetSdk 28,
ARMv7 and GLES 2.0; APK v1/v2 signature and ZIP alignment checks passed. Its
SHA-256 is `093e47989e1e49141c33940175cadc7d51090c14a983f75c0f566ae4e2f4dfc9`.
The APK is at `Downloads/Crash1-Android5-API22-ARMv7-error-logs-debug.apk`.
Physical Android 11 / API 22 storage behavior still requires device testing.

## Remaining engineering gates

Generating C++ and compiling C++ are separate stages. The ARMv7 analyzer and
recompiler are built as command-line tools. CI has compiled the runtime/module
ABI and header-only fmt fixture. The packaged self-hosted compiler has now
compiled, linked and executed a C++ smoke program inside an Android 5.1/API22
ARMv7 emulator; the output assertion and complete bootstrap APK build remain.

The APK must carry an ARMv7 Android C++ compiler, linker, target headers,
libc++ and runtime libraries. The build workflow cross-compiles this toolchain
for Android API22 and packages it for execution from app-private storage. Its
size, extraction space, compiler peak RSS, build time, Android 5.1/SELinux
compatibility and successful game-module load still require CI and physical
device validation. A desktop-generated `libmain.so` cannot be relabelled as an
on-device build.

Do not claim the game is playable until all of these gates pass:

1. Pass the corrected API22 ARMv7 smoke assertion and finish the install-first
   APK workflow; verify the manifest, minSdk 22,
   ARMv7 ABI, GLES2 dependencies, bundled tools/compiler/runtime, and absence
   of private game data.
3. Install on the actual Android 5.1 device; measure compiler peak memory,
   elapsed time and storage, and verify analyzer/recompiler output plus DSO
   creation from the user's own disc.
4. Verify loading the versioned game-module ABI, Crash 1 boot and gameplay.
   Test interrupted/repeated builds, changed-disc detection and malformed
   CUE/BIN inputs on-device.
5. Measure audio, controls, save/load, frame pacing, RAM and thermals on the
   Philips QM152E/Mali-450 before claiming support or 60 FPS. Keep all game
   data and generated C++ in app-private storage; never upload them to GitHub.

## Earlier milestone notes (superseded by latest validation snapshot)

**Implemented in source and CI, pending physical-device verification:**

- GitHub Actions run [#51024349874](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51024349874)
  built `ps1Analyzer` and `ps1Recomp` as ELF32 ARMv7/API22 executables and
  verified their dynamic dependencies. The tool artifact includes both PsyQ
  data TOMLs; it contains no user game data.
- GitHub Actions run [#51025755981](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51025755981)
  assembled and verified an install-first APK containing those tools and the
  Android 5.1 ARMv7/GLES2 shell. APK size: 10,714,471 bytes; APK SHA-256:
  `7855d8da1ac1d93913323f0c0ba4bd12a2e5cbf6b828c7c011e14ccf9428e673`.
  Actions artifact ZIP SHA-256:
  `6dc0da0ded0a26104f71702df7213e9cd88ca0e0db6508a0c5d0d12f7e6f5dca`.
- `BootstrapActivity` now accepts the user's BIN/CUE and referenced tracks,
  extracts the boot EXE through `ps1Analyzer`, sets `PS1RECOMP_DATA_DIR`, runs
  `ps1Recomp`, rewrites the generated config for the app-private disc paths,
  and preserves the generated C++ transactionally. It rejects non-USA Crash 1
  serials and applies a free-storage check.

**Next implementation stage (source integrated; CI/device validation pending):**

- The Clang workflow cross-builds a relocatable Android ARMv7 Clang/LLD
  toolchain and API22 sysroot. It builds native host TableGen tools separately,
  stages explicit target/sysroot/resource paths, checks compiler ELF
  dependencies, and performs a target C++ link smoke test with the NDK driver.
  The ARM compiler itself still must run on Android 5.1; Ubuntu cannot execute
  that ARM binary.
- The new runtime game-module patch adds a versioned module descriptor,
  runtime-side loader, and separate module wrapper. The module is compiled
  from the user's generated translation unit and linked against matching
  libmain.so; the desktop executable path remains separate.
- BootstrapActivity now stages the compiler in app-private storage, verifies
  the compiler archive SHA-256, invokes Clang with API22/ARMv7 flags, uses O0
  to reduce peak memory, verifies the output ELF32/ARM header, and swaps the
  new module transactionally only after a successful link. The cache key
  includes compiler version, generated C++, game config, and module wrapper.
- The combined bootstrap workflow orchestrates toolchain and compiler builds,
  compiles the GLES2 runtime, and assembles a game-data-free bootstrap APK.
  It packages the tools, compiler, runtime headers and module wrapper, but
  never a retail BIN/CUE, boot executable, or generated game C++.

These are implementation changes, **not yet proof of a working phone build**.
The combined workflow must pass, the ARM Clang and generator executables must
run from app-private storage on API22, and the generated DSO must load and boot
on the actual Mali-450/1-GiB device. The earlier private APK built on the PC is
still not this install-first product.

The APK from run #51025755981 was built from commit
`8701cf6ad3ceb43525054dc508f8ae8a1c1d79f2`. Do not mistake successful CI
assembly for a successful run on the user's phone.

## Additional pinned-source findings (2026-12-22)

The exact pinned source was fetched and inspected at commit
`49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1` (temporary checkout outside the
repository; no upstream source was copied into this public repository).

- `ps1Analyzer/CMakeLists.txt` builds `ps1Analyzer_lib` from the seven parser,
  function-discovery, PsyQ and config-generation sources, then builds the CLI
  `ps1Analyzer` from `src/main.cpp` linked to that library.
- `ps1Recomp/CMakeLists.txt` builds `ps1Recomp_lib` from its decoder/emitter
  sources, then builds the CLI `ps1Recomp` from `src/main.cpp` linked to both
  libraries. Both command-line front ends are small relative to their reusable
  libraries. An Android build can therefore produce ARMv7 command-line tools;
  A JNI port would require extracting those `main()` workflows into reusable APIs; the existing libraries do not expose a single end-to-end analysis or code-generation entry point.
- The analyzer's BIN path is self-contained for executable extraction: it
  opens the BIN, parses ISO9660, reads `SYSTEM.CNF`, extracts the selected boot
  executable to `<bin>.boot.exe`, and then analyzes that file. It does not
  require a separately supplied `.boot.exe`. Keep the CUE and all tracks for
  runtime/audio, but do not make them prerequisites for the analyzer stage.
- PsyQ data lookup first checks `PS1RECOMP_DATA_DIR`, then a compile-time
  source-tree path, then relative source-tree paths. The baked-in source-tree
  path is invalid after installation on Android. The app must copy the two
  upstream data files (`psyq_signatures.toml`, `psyq_metadata.toml`) to a
  private app directory and set `PS1RECOMP_DATA_DIR` for the analyzer process,
  or the build must embed the data. Without this, analysis silently continues
  with an empty matcher and changes HLE coverage.
- `ps1Recomp` is currently a CLI front end which parses TOML and ELF, builds a
  complete `result_cpp` string in memory, and writes one output translation
  unit. For this title the known generated output is ~4.0 MB. This is not a
  compiler: its output still needs a target C++ compiler, Android sysroot,
  linker, libc++ headers/runtime and the PS1 runtime link inputs.

### Current implementation and remaining gates

1. GitHub Actions builds the pinned analyzer/recompiler for ARMv7/API22 and
   packages their data files. This job has passed and its artifact is available
   in the latest bootstrap run.
2. GitHub Actions builds the ARMv7/API22 self-hosted Clang/LLD toolchain from
   pinned LLVM 20.1.8, assembles the API22 sysroot and compiler-rt archive,
   validates its ELF dependencies, then uploads/caches it before emulator
   validation. The emulator boot and artifact verification passed in
   [#51164933266](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51164933266),
   but smoke stopped before compilation because Android 5.1 has no `unzip`
   executable. The initial PAX-TAR workaround transferred its archive but did
   not produce the expected compiler path. The current USTAR workaround avoids
   PAX headers and `tar -C`, and verifies the extracted compiler and header in
   the same remote shell command. This path still needs a passing CI run.
3. The install-first APK workflow stages the runtime, analyzer/recompiler,
   compiler ZIP, sysroot and headers. It verifies minSdk 22, `armeabi-v7a`,
   GLES2, required runtime libraries and absence of private disc/generated
   game files.
4. On first launch, the app uses SAF to import the user's BIN/CUE and tracks,
   runs analysis and recompilation, unpacks the self-hosted compiler, and
   compiles/runs a private-storage C++ smoke program before compiling the
   generated game module.
5. The generated module is linked against the matching `libmain.so` and
   `libc++_shared.so` with the versioned ABI. Cache markers now bind the
   generated source/config, runtime libraries, wrapper and output module
   hashes; a mismatched or corrupted module must be rebuilt.
6. Remaining gates are: corrected legacy-emulator API22 ARMv7 smoke assertion,
   completed bootstrap APK artifact verification, then installation
   and full BIN/CUE analysis/compile/module-load/gameplay testing on the
   actual Philips QM152E. Measure peak RAM, storage, compile time, thermals,
   audio, controls and GLES2 rendering before claiming playability.

### Recovery when Android kills the app during a build

`BootstrapActivity` writes an app-private `BUILD-IN-PROGRESS.txt` marker before
each expensive phase (disc analysis/recompilation, compiler extraction, and
native module compilation). If Android kills the process, the marker and the
last flushed analyzer/recompiler/compiler output remain in private storage.
On the next launch the app detects the unfinished phase, opens a copyable
failure report, and offers export to Downloads before retrying. It does not
silently restart the expensive phase before the user can inspect the report.
This recovers diagnostics after process death; it cannot intercept a native
SIGKILL or kernel OOM event while the process is already dead. Such a report
identifies the last active phase but does not replace device logcat/tombstones.


A command-line tool packaged as an Android executable may be simpler than a
JNI wrapper for the first analyzer/recompiler milestone, but execution of
extracted executables from the app's private data directory is itself a
physical-device gate on API22. If blocked, switch to JNI/library entry points;
do not silently fall back to a PC-built game module.


## Latest CI package and compiler verification — 2026-12-24

- Runtime audit [#51612234947](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51612234947) passed on diagnostic source commit `c18f821dc200ed6ebc59faf5d5272d102bc66650`, including Android API22/ARMv7 SDL2/GLES2 runtime compilation and module ABI checks.
- Install-first touch-controls APK [#51612234999](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51612234999) passed packaging and APK checks on the same source commit. Artifact `crash1-android5-api22-armv7-touch-controls` is ID `17778453697`, 108,768,639-byte ZIP, archive SHA-256 `b9c14680921011b6a9fdae670ec21cf1f4b89bda2b4d0da9706022e3383b6646`. It is the latest package incorporating the focused diagnostics and touch overlay; it is still a bootstrap, not a playable Crash 1 build.
- The API22 ARMv7 compiler smoke [#51609106021](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51609106021) completed on source commit `e468a9fa5fc7a26ea7612cfad426b0e2bca12153`: Clang compile/link and execution passed, output marker `CRASH1_SMOKE_RESULT=3`, and the synthetic shared-module loader reported `MODULE_DLOPEN_OK abi=1 dispatch=ok lookup=ok unload=ok`. The c18 APK workflow downloaded this previously smoke-validated compiler artifact.
- Compiler rebuild [#51612235031](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51612235031) successfully built its tools and Clang artifacts; its new API22 ARMv7 smoke job was still queued at the last check. Keep that state distinct from the earlier passing smoke.
- The latest diagnostics are now compiled by CI. Their live guest-state values and the SDL logical-window/output dimensions still need to be read from a running device to distinguish game loading from framebuffer/surface presentation failure.

**Still not verified:** importing the user's disc in the latest APK, on-device analysis/recompilation and private module build/load on the Philips device, progression beyond the Sony intro, entry into N. Sanity Beach, controllable gameplay, touch controls in a level, audio, saves, Mali-450 compatibility, RAM, thermals or frame pacing. Public CI remains stub-backed and contains no private game data.


The extracted APK from run [#51612234999](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51612234999) was independently downloaded and ZIP-integrity checked: `Crash1-Android5-API22-ARMv7-touch-controls.apk`, 108,822,410 bytes, SHA-256 `f52a2ee60b1e22888b09507c90f6482bdde49fdbc5204cd6d158bca9a2d19d2b`. Archive contents include the ARMv7 `libmain.so`, `libSDL2.so`, `libc++_shared.so` and packaged Clang archive; this verifies artifact extraction, not installation or gameplay.
