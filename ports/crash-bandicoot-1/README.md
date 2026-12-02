# Crash Bandicoot 1 — Android 5.1 port workspace

This isolated branch contains a minimal Android 5.1 frontend source project and a pinned PCSX-ReARMed ARMv7 core build recipe for API 22 / GLES2.

## Pipeline
1. Build PCSX-ReARMed for API22 / ARMv7 / VFPv3-D16 without requiring NEON.
2. Validate ELF32/ARM and reject unresolved NEON GTE symbols.
3. Stage the core in the Android app's armeabi-v7a JNI directory.
4. Build the APK with minSdk22, GLES2, JDK17 and Gradle8.7.

GitHub Actions is manual-only; branch pushes do not launch builds. Do not dispatch while source work or audits are underway. Run one final build only after the user authorizes it.

## Frontend source
Java Activity + JNI libretro host, GLES2 software-frame renderer, XRGB8888/RGB565/0RGB1555 conversion, Android AudioTrack, SAF image picker, CUE-folder import, optional user BIOS import, save states, SRAM persistence, gamepad key/axis/hat/trigger input, hotplug detection and multitouch controls. Touch and physical button states are separate.

## Limitations / test status
- Direct-child CUE folder import is implemented; nested track folders, CCD and disc swapping are not.
- No commercial game image or BIOS is bundled.
- No APK build, install, game boot, TV performance or physical controller test has been run.
- The app source and native bridge still require final build and runtime validation.
