# Crash Bandicoot 1 — Android 5.1 feasibility gate

Branch: `port/crash1-android5-gamepad`

Status: a minimal Android API22 frontend and pinned PCSX-ReARMed build scaffold are present. All new source remains unbuilt and untested.

## 1. Why the original static-recompilation app is not the first target
The upstream `Matteo842/CrashBandicoot-Launcher` Android host currently targets `net10.0-android`, minimum API26, CoreCLR, ARM64 native dependencies and an EGL/GLES3 renderer. The Philips target is Android5.1/API22, armeabi-v7a, GLES2 and a 192MB memory-class TV. Lowering only the manifest/API label would not solve runtime, ABI, graphics or memory incompatibilities.

## 2. Target hardware requirements
- Android 5.1 / API22
- ARMv7 32-bit (`armeabi-v7a`)
- Mali-450 MP, GLES2
- 1280×720
- 192MB Android memory class

These specifications make a lightweight PS1 emulator frontend a more credible first playable route than .NET10/CoreCLR static recompilation. Actual performance remains unknown until device testing.

## 3. Selected route: PCSX-ReARMed + minimal libretro host
The branch contains:
- PCSX-ReARMed core build recipe pinned to `921faa093e588c892d702b96419af2196f3d08dc`.
- API22 NDK clang / ARMv7-A / VFPv3-D16 / softfp build flags; NEON is not required.
- A Java Android Activity and JNI libretro host.
- GLES2 software framebuffer upload and pixel-format conversion.
- AudioTrack output, physical gamepad keys/axes, touch overlay and hotplug policy.
- SAF import for BIN/ISO/CHD/PBP and direct-child CUE folders.
- Optional user BIOS import, save states and per-game SRAM persistence.

The core build previously failed at link time because the compiler advertised NEON while the build omitted NEON GTE assembly. The script now forces `-mfpu=vfpv3-d16` and audits the output for unresolved NEON GTE symbols. This is not proven until the final build is run.

## 4. Gamepad/touch contract
Only non-virtual GAMEPAD/JOYSTICK sources count. D-pad-only remotes, keyboards and mice do not. While at least one qualifying gamepad is connected, touch is hidden/disabled and its pointer state is cleared. Touch returns after the last gamepad disconnects only when Android reports a touchscreen. Hardware and touch button arrays are independent.

## 5. Build gates
| Gate | Required evidence | Status |
|---|---|---|
| A. Upstream architecture | source/toolchain audit | PASS |
| B. API22 Android host | APK builds and launches | SOURCE PRESENT / NOT BUILT |
| C. ARMv7 core | ELF32 ARM, no unresolved symbols | NOT BUILT |
| D. GLES2 renderer | ES2 context and frame displayed | SOURCE PRESENT / NOT TESTED |
| E. Memory/performance | measured on target TV | NOT TESTED |
| F. Gamepad/touch | hotplug and pointer cancellation | SOURCE PRESENT / NOT TESTED |
| G. Gameplay | title screen, level, audio, saves | NOT STARTED |

## 6. Remaining gaps
- Nested CUE track directories, CCD, disc swapping and multi-disc support.
- Full core options and configurable touch layout.
- Audio buffering/latency validation.
- No game boot or performance evidence from the Philips TV.

No BIOS, commercial game image, executable or game assets are included. The user supplies legally obtained game data and any firmware they are entitled to use.
