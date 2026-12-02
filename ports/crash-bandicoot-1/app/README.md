# Crash Bandicoot Android 5.1 frontend

Minimal API22 / armeabi-v7a / GLES2 libretro host. No commercial game image or BIOS is bundled.

## Build prerequisites
JDK17, Android SDK platform35, NDK27.2.12479018, CMake3.22.1 and Gradle8.7.

The workflow is manual-only. Do not run it during source work. After source review is complete and the user authorizes the final build, dispatch it once.

The workflow builds the pinned PCSX-ReARMed core, validates ARMv7 ELF and absence of unresolved NEON GTE entry points, stages the core in jniLibs, then builds the debug APK. Package `com.ale5is.crash1`, minSdk22, armeabi-v7a.

## Implemented source scope
- Single-file BIN/ISO/CHD/PBP import and remembered selection.
- Storage Access Framework folder import for CUE and direct-child BIN/IMG/ISO/WAV/SUB tracks.
- Optional user-provided BIOS import to app-private system storage.
- JNI libretro core loader, GLES2 software renderer, XRGB8888/RGB565/0RGB1555 conversion.
- AudioTrack output; physical gamepad keys, joystick axes/hat/triggers; separate touch controls including PS1 Start and Select.
- Libretro save states and per-game SRAM persistence.

## Remaining scope / no test claim
Nested CUE directories, CCD, disc swapping, full core options, configurable touch layout and robust asynchronous audio buffering remain incomplete. The source has not been compiled, installed or tested on the Philips TV. A successful build alone would not prove game boot or performance.
