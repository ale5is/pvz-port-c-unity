# Crash Bandicoot 1 — Android 5.1 port workspace

This directory contains the compatibility audit and build scaffolding for the Philips Android 5.1 / API 22 / ARMv7 target.

## First build gate: PCSX-ReARMed core

Run on Linux with Android NDK r27c:

```bash
export ANDROID_NDK_HOME="$ANDROID_SDK_ROOT/ndk/27.2.12479018"
ports/crash-bandicoot-1/scripts/build_pcsx_rearmed_android_armv7.sh
```

The script clones the official libretro PCSX-ReARMed repository, builds its maintained libretro Makefile for ARMv7 with Android API 22 headers, and checks that the output is an ELF32 ARM shared library. It intentionally does not force NEON assembly because the Mali-450 GPU does not identify the CPU's SIMD capabilities.

The matching GitHub Actions workflow runs this build on pushes to this branch or manually through Actions. It uploads the core, ELF metadata, upstream commit and checksum as an artifact.

## Frontend compatibility

The current RetroArch Phoenix Android Gradle project declares minSdk 21 and has a dedicated 32-bit flavor for armeabi-v7a. Its Android native makefile selects GLES2 when GLES=3 is not set. This makes it a credible frontend candidate for API 22, but it does not prove runtime behavior on the Philips TV.

## Important limitations

- A successful core build is not an APK and does not prove that the core runs on the TV.
- The Android frontend is a separate build/integration gate.
- The TV's Mali-450 GPU does not prove whether its CPU supports NEON. The first build is conservative and does not force NEON assembly.
- No BIOS, copyrighted game image, or proprietary game data is included. Supply only a legally obtained personal game image.
