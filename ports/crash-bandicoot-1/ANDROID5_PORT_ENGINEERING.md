# Crash Bandicoot 1 — Android 5.1 engineering status

Repository: `ale5is/pvz-port-c-unity`
Branch: `port/crash1-android5-gamepad`

## Selected architecture
The first playable target is a dedicated Android API22 / armeabi-v7a frontend around the PCSX-ReARMed libretro core. The upstream CrashBandicoot-Launcher static-recompilation app is not being retargeted: its current Android host requires API26+, .NET10/CoreCLR, ARM64 native dependencies and GLES3. That is a separate future project.

## Android host source now present
- Java Activity, Android TV launcher category/banner, landscape fullscreen and API22 minimum.
- JNI bridge dynamically loads PCSX-ReARMed through the libretro ABI.
- GLES2 software-frame renderer with XRGB8888/RGB565/0RGB1555 conversion.
- AudioTrack output.
- SAF single-file BIN/ISO/CHD/PBP import and direct-child CUE-folder import (BIN/IMG/ISO/WAV/SUB tracks).
- Optional user-provided BIOS import into app-private system storage.
- Save states through libretro serialization; per-game SRAM through libretro memory APIs, saved on core unload and activity pause.
- Gamepad key, joystick X/Y, hat and trigger input.
- Multitouch virtual controls; separate physical/touch button state.
- Only non-virtual GAMEPAD/JOYSTICK devices hide touch. D-pad-only remotes, keyboards and mice do not count. Multiple controllers keep touch hidden until the last qualifying controller disconnects. Rescan on activity resume and input-device changes.

## Core target
- Pinned upstream PCSX-ReARMed commit: `921faa093e588c892d702b96419af2196f3d08dc`.
- Android NDK r27c, API22 clang, ARMv7-A, VFPv3-D16, softfp ABI.
- Ari64 ARM dynarec, PEOPS built-in GPU, no NEON requirement.
- API22 lacks bionic ftello/fseeko; aliases to ftell/fseek mean disc files must remain below 2 GiB.
- ELF32/ARM validation plus rejection of unresolved NEON GTE references.

## Build policy and evidence
The Actions workflow is manual-only. Pushes do not start compilation. No build or APK has been run after these source additions. Do not dispatch until source work and audit are complete and the user explicitly authorizes the one final build.

## Remaining limitations
- Nested-directory CUE, CCD, disc swapping and multi-disc management.
- Full core-option UI and configurable touch layout.
- Audio currently uses synchronous AudioTrack writes from the libretro callback; latency and stability need runtime evaluation.
- No game boot, audio, performance, save/load or controller test on the Philips TV.
- No copyrighted game image or BIOS is bundled.
