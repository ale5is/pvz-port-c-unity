# Crash 1: on-device recompilation design and feasibility

Updated 2026-12-22. This document tracks the install-first, select-disc,
compile-on-phone product. The earlier private precompiled APK is not this
product and must not be presented as such.

## Latest validation snapshot (2026-12-22)

- Runtime/module audit run [#51036074969](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51036074969) passed: ARMv7/API22 GLES2 runtime, analyzer/recompiler ELF checks, versioned module ABI, wrapper link, header-only fmt link, and config-path rewrite.
- Bootstrap run [#51036075081](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51036075081) is building the APK with the first compiler recipe.
- Bootstrap run [#51036740436](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51036740436) is building the revised compiler recipe with relocatable API22 entry points and an Android 5.1 ARMv7 emulator smoke test.
- No APK from these two runs is available yet, and no physical-device installation, on-device compilation, module load, or game boot has been verified.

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
   the ARMv7 PS1 runtime, then launch the resulting game module.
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

## Remaining engineering gates

Generating C++ and compiling C++ are separate stages. The ARMv7 analyzer and
recompiler are built as command-line tools, and the project now has an
on-device Clang/LLD packaging workflow. CI has compiled the runtime/module ABI
and the header-only fmt link fixture; the self-hosted compiler still needs its
API22 ARMv7 execution test and the complete bootstrap APK build.

The APK must carry an ARMv7 Android C++ compiler, linker, target headers,
libc++ and runtime libraries. The build workflow cross-compiles this toolchain
for Android API22 and packages it for execution from app-private storage. Its
size, extraction space, compiler peak RSS, build time, Android 5.1/SELinux
compatibility and successful game-module load still require CI and physical
device validation. A desktop-generated `libmain.so` cannot be relabelled as an
on-device build.

Do not claim the game is playable until all of these gates pass:

1. Build and run the analyzer/recompiler ARMv7/API22 tools (or JNI wrappers)
   against a test BIN on-device; verify the extracted EXE, TOML and generated
   C++ hashes and function counts.
2. Prove a self-contained Android-side C++ compilation strategy. Measure peak
   RSS, elapsed time, temporary disk usage and compiler execution policy on
   the actual target phone. Fail safely on low storage/memory and preserve the
   previous working build until the new one links successfully.
3. Link the generated game module against the matching runtime without
   relying on desktop libraries or an incompatible ABI. Define an explicit
   versioned module ABI and validate dynamic loading on API22.
4. Test repeat builds, interrupted builds, changed-disc detection, malformed
   CUE/BIN inputs, and cleanup of partial outputs.
5. Only then claim the game is playable on the target device. Keep all user
   disc data and generated code in app-private storage; never send them to
   public GitHub Actions or commit them.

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

### Preferred staged implementation

1. Add an Android NDK CMake build of the pinned analyzer and recompiler tools
   for `armeabi-v7a` / API22, using the existing upstream libraries and CLI
   front ends. Package only those tool executables and the two data files in
   the bootstrap APK; never package a generated game or disc image.
2. On first launch, use SAF to select BIN and CUE plus every CUE-referenced
   track, copy them transactionally to app-private storage, and validate
   hashes/paths. Run analyzer on the BIN; then run recompiler on the generated
   TOML. Use private working directories and delete partial results on failure.
3. Before changing the bootstrap to launch a game, separately prove an
   Android-5-compatible self-hosted C++ compilation path. Candidate is a
   deliberately minimized NDK Clang/LLD + API22 sysroot + libc++ package, but
   its size, execution from app-private storage, SELinux policy, compiler RSS,
   temporary storage, link time and runtime module ABI are all unverified.
   Do not ship an untested toolchain or claim this candidate works.
4. Compile generated C++ to a versioned game module, link against the matching
   ARMv7 runtime, verify its ABI and atomically swap the active module only
   after a successful link. Cache using source/disc/tool/config hashes.

A command-line tool packaged as an Android executable may be simpler than a
JNI wrapper for the first analyzer/recompiler milestone, but execution of
extracted executables from the app's private data directory is itself a
physical-device gate on API22. If blocked, switch to JNI/library entry points;
do not silently fall back to a PC-built game module.
