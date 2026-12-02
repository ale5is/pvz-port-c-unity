# Crash Bandicoot 1 — Android 5.1 port workspace

This isolated branch now contains a minimal Android frontend and the PCSX-ReARMed ARMv7 core build recipe for API 22 / GLES2.

## Build pipeline
1. Build PCSX-ReARMed for API 22 / ARMv7 / VFPv3-D16 without requiring NEON.
2. Validate ELF32/ARM and reject unresolved NEON GTE symbols.
3. Stage the core in the Android app's armeabi-v7a JNI directory.
4. Build the APK with minSdk 22, GLES2 and JDK17/Gradle 8.7.

The GitHub Actions workflow is manual-only; branch pushes do not launch builds. Do not dispatch it while source changes or audits are underway. Run one final build only after the user authorizes it.

## Frontend
A small Java Activity + JNI libretro host includes a GLES2 software-frame renderer, AudioTrack output, SAF image picker, private save-state files, gamepad key/axis input, hotplug detection and a multitouch virtual pad. Physical and touch input state are separate.

## Limitations
- Single-file BIN/ISO/CHD/PBP only; multi-file CUE/CCD and disc swapping are not integrated.
- No BIOS or game image is bundled.
- No APK build, install, device or gameplay test has been performed.
