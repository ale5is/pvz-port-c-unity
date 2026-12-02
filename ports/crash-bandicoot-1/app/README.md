# Crash Bandicoot Android 5.1 frontend

Minimal API-22 / armeabi-v7a / OpenGL ES 2 libretro host. No commercial game image or BIOS is bundled.

## Build prerequisites
- JDK 17, Android SDK platform 35, NDK 27.2.12479018
- CMake 3.22.1, Gradle 8.7

The workflow is manual-only. Do not run it during source work. After source review is complete and the user authorizes the final build, dispatch it once from GitHub Actions.

The workflow builds PCSX-ReARMed, validates ARMv7 ELF and absence of unresolved NEON GTE entry points, stages the core in jniLibs, and builds the debug APK. Package `com.ale5is.crash1`, minSdk 22, armeabi-v7a.

## Implemented source scope
- Android document picker copies a single-file BIN/ISO/CHD/PBP image to app-private storage and remembers it.
- JNI bridge loads the libretro core; GLES2 renders software frames and converts XRGB8888/RGB565/0RGB1555.
- Android AudioTrack output; gamepad keys and joystick axes; libretro serialization save/load states.
- Touch and physical input are separate; physical gamepad hotplug hides/clears touch only while a non-virtual GAMEPAD/JOYSTICK is connected.
- Touch overlay only appears when Android reports a touchscreen. TV remotes still route D-pad/button events without counting as gamepads.

## Remaining scope / no test claim
Multi-file CUE/CCD, disc swapping, configurable control layout, full core options, BIOS auto-detection/validation, configurable touch layout and robust asynchronous audio buffering remain incomplete. An optional user-supplied BIOS import action is present; no BIOS is bundled. This source has not been compiled, installed or tested on the Philips TV. A successful build would not prove game boot or performance.
