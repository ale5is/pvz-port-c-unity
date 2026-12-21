# Crash2Recomp-Android ARMv7/API22 port proposal

Target project: [chromirked/Crash2Recomp-Android](https://github.com/chromirked/Crash2Recomp-Android)

Audited pins:
- Framework source `igawa6/Tomba2RecompDS` at `bc5b8561e655bd32a6c2c3f6753cc2d47df83014`.
- TinyCC at `0fb54300b56512754221d80adda85ddb9815bceb`.
- NDK `28.2.13676358`.

The patch is a proposed first build-script conversion. It is **not yet applied to the upstream Crash2Recomp-Android repository or build-tested**.

## What it changes

- Gradle ABI/output directory from `arm64-v8a` to `armeabi-v7a`, and minSdk 28 to 22.
- NIO core-library desugaring (`desugar_jdk_libs_nio:2.0.2`) for the app's existing `Path`/`Files`/stream code on API22.
- API22-compatible string-service lookups for NotificationManager and Vibrator; `String.join` is replaced with `TextUtils.join`.
- NDK CMake builds for the recompiler tools and runtime from API28/ARM64 to API22/ARMv7.
- Native probe compiler from `aarch64-linux-android28-clang` to `armv7a-linux-androideabi22-clang`.
- TinyCC from `--cpu=arm64` to `--cpu=armv7`, plus its ARM libtcc1 build target.
- Runtime sysroot staging from `aarch64-linux-android/28` to `arm-linux-androideabi/22`, plus `BuildService` compiler define/include path/linker path updates to API22/`/system/lib`.
- Separate build directories and an ABI/API stamp to prevent stale ARM64 CMake/TinyCC caches from being reused.

## Important gates not solved by this patch

1. Audit the app's Java/Kotlin APIs and all dependencies for Android API22. Lowering minSdk is not proof.
2. Audit SDL3 Android support on API22 and verify the runtime's selected renderer is GLES2-compatible. Vulkan is disabled in the current runtime CMake, but the OpenGL source/link path still needs inspection.
3. Patch/test TinyCC ARM32 instruction-cache flushing. The existing Android patch changes only the AArch64 branch; ARM32 currently uses the private `__ARM_NR_cacheflush` syscall.
4. Build every ARMv7 binary and shared library, then verify all packaged objects are ELF32/ARM and have no ARM64 dependencies.
5. Run a real TCC compile/load/execute overlay test on API22 before building Crash 2 from a user-supplied disc.
6. Measure temporary disk and peak memory on the target phone. The published Android build documents about 3 GB temporary disk use on ARM64; do not assume the same memory profile on ARMv7.

The game disc, generated game code, retail BIOS, and other proprietary assets remain user-supplied and must not be added to this repository.
