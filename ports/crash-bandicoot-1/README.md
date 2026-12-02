# Crash Bandicoot 1 — Android 5.1 port workspace

This isolated branch contains a minimal Android API22 frontend and a pinned PCSX-ReARMed ARMv7 core build recipe for GLES2.

## Pipeline
1. Build PCSX-ReARMed for API22 / ARMv7 / VFPv3-D16 without requiring NEON.
2. Validate ELF32/ARM and reject unresolved NEON GTE symbols.
3. Stage the core in the app's armeabi-v7a JNI directory.
4. Build the APK with minSdk22, GLES2, JDK17 and Gradle8.7.

GitHub Actions is manual-only; pushes do not launch builds. Do not dispatch while source work or audits are underway. Run one final build only after the user authorizes it.

## Frontend source
Java Activity + JNI libretro host, GLES2 software-frame renderer, pixel-format conversion, AudioTrack, SAF single-file image and CUE-folder import, optional user BIOS import, save states, SRAM persistence, gamepad key/axis/hat/trigger input, hotplug detection and multitouch controls with separate physical/touch button states.

## Limitations / test status
- Direct-child CUE folder import is implemented; nested track folders, CCD and disc swapping are not.
- No commercial game image or BIOS is bundled.
- No APK build, install, game boot, TV performance or physical controller test has been run.
- Source still requires final build and runtime validation.
