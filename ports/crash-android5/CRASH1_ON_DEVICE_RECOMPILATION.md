# Crash 1: on-device recompilation design and feasibility

Updated 2026-12-22. This document distinguishes the current private precompiled
APK from the intended install-first, select-disc, compile-on-phone product.

## Required user flow

1. Install a small API22 / ARMv7 / GLES2 bootstrap APK. It contains the
   Android runtime shell and the host-side recompilation tools, but no retail
   disc, extracted executable, generated game C++, or precompiled Crash game.
2. Select the user's own BIN and matching CUE with Android's Storage Access
   Framework. Copy both and all CUE-referenced tracks to app-private storage.
3. Analyze the selected BIN on the phone. The pinned `ps1Analyzer` already
   accepts a `.bin`, parses its ISO9660 filesystem, reads `SYSTEM.CNF`, extracts
   the boot executable to `<bin>.boot.exe`, analyzes it, and writes the
   recompiler TOML. The user must not need to supply a separately generated
   `.boot.exe`.
4. Run the pinned `ps1Recomp` against that generated TOML and emit
   `recompiled_out.cpp` in app-private storage.
5. Compile that generated C++ for the phone's `armeabi-v7a` ABI, link it with
   the ARMv7 PS1 runtime, then launch the resulting game module.
6. Cache the build against hashes of the BIN/CUE, tool versions, config and
   build options. Reuse it on later launches; rebuild only when inputs change.

## Verified source facts

- Audited upstream is `PS1Recomp/ps1-recomp` at
  `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`.
- `ps1Analyzer` and `ps1Recomp` are independent CMake executable targets.
  Their libraries can be linked into an Android JNI wrapper instead of
  requiring shell execution, but this Android wrapper does not exist yet.
- `ps1Analyzer` accepts BIN directly and extracts the boot executable from
  that BIN. The current Android Java bootstrap incorrectly requires the
  extracted `.boot.exe` as a separately selected file.
- Analyzer and recompiler use C++20, ELFIO, toml11 and fmt. The analyzer also
  loads `psyq_signatures.toml` (about 1.13 MB at the audited revision) and
  `psyq_metadata.toml`; these data files must be packaged as tool data or
  embedded in the native analyzer.
- The private previous output was about 4.0 MB of generated C++ for 788
  functions. That source is not a prebuilt Android module and cannot be
  executed by the existing runtime until it has been compiled and linked.
- The current `BootstrapActivity` imports CUE, tracks and `.boot.exe`, then
  launches `Crash1Activity`. It performs no analysis, code generation or
  compilation. The current `libmain.so` is a fixed build, not a compiler.

## Critical unresolved engineering gate

Generating C++ and compiling C++ are separate stages. Porting the analyzer and
recompiler to ARMv7 is plausible because they are C++20 command-line tools
with a small set of libraries. It does **not** solve compilation of the
generated C++.

The phone needs an ARMv7 Android C++ compiler, linker, target headers, libc++
and runtime libraries. The NDK used on the PC is not present on the phone.
Shipping a complete Clang/LLD/sysroot toolchain would substantially increase
APK/storage size and may exceed the memory budget of a 1-GiB device while
compiling a multi-megabyte translation unit. Executing a compiler from app
private storage and its Android 5.1/SELinux compatibility also needs a real
device test. A desktop-generated `libmain.so` cannot be relabelled as an
on-device build.

Do not claim the desired flow is implemented until all of these gates pass:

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
5. Only then replace the current bootstrap flow and produce the install-first
   APK. Keep all user disc data and generated code in app-private storage;
   never send them to public GitHub Actions or commit them.

## Current status

**Not implemented yet:** on-device analyzer, on-device C++ generator,
on-device native compiler/linker, module loader, build cache and real-game
launch from a phone-generated module.

The previously built private APK is only a runtime package with game code
compiled on the PC. It is not the intended install-first recompilation app.
