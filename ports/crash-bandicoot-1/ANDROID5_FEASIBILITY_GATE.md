# Crash Bandicoot 1 — Android 5.1 feasibility gate

Branch: `port/crash1-android5-gamepad`

Status: a minimal Android API22 frontend and PCSX-ReARMed build scaffold are present; source integration remains unbuilt and untested.

## 1. Verified upstream architecture

Reference: https://github.com/Matteo842/CrashBandicoot-Launcher

The upstream Android app is not a conventional PS1 emulator. It:
1. accepts a user-provided SCUS-94900 disc dump (`.chd` or `.cue/.bin`);
2. runs a PS1 static recompiler (Rabbitizer/LibObjectFile pipeline);
3. emits C# game sources;
4. compiles those sources on-device using Roslyn;
5. loads the resulting assembly into RecompOne.Runtime;
6. renders the PS1 GPU output through the Android host.

The Android host project currently targets `net10.0-android`, sets `SupportedOSPlatformVersion=26`, disables Mono in favor of CoreCLR, and relies on runtime behavior that is not a drop-in match for API 22. The upstream README documents Android APKs as arm64 and the Android host source creates an EGL OpenGL ES 3 context. Its EGL config requests the ES3 renderable bit and context version 3.

The shared runtime and recompiler both target `net10.0`. The runtime includes CHDSharp, Roslyn, Silk.NET, SDL-related packages and native audio dependencies. The Android host packages Rabbitizer native binaries only for `arm64-v8a` and `x86_64` in the audited tree; no `armeabi-v7a` Rabbitizer binary was present.

## 2. Consequence for the Philips target

Target device requirements supplied for this project:
- Android 5.1 / API 22
- 32-bit ARM / `armeabi-v7a`
- Mali-450 MP
- OpenGL ES 2.0
- 192 MB Android memory class
- 1280×720 display

This is a multi-layer incompatibility, not a manifest-only issue:

| Layer | Upstream | Required target | Result |
|---|---|---|---|
| Android API | minimum 26 | 22 | incompatible without replacing/backporting host APIs/runtime |
| .NET | .NET 10 Android/CoreCLR path | API 22-capable runtime/toolchain | not a supported retarget-only change |
| ABI | arm64 Android native payload | armeabi-v7a | native dependency gap |
| Graphics | EGL ES 3 context | GLES 2.0 | renderer/API rewrite required |
| Memory | modern arm64 devices; host README reports substantial runtime overhead for CoreCLR | 192 MB memory class | high risk even after compatibility work |

Therefore, do not spend time changing only `minSdkVersion`, ABI labels or manifest values. That would produce a misleading build rather than a working Android 5.1 app.

## 3. Two implementation routes

### Route A — preserve the static recompilation project

This is the preferred route only if all gates can be passed:
- establish a runtime/toolchain combination that genuinely runs on API 22;
- build every required native dependency for ARMv7 (starting with Rabbitizer and audio);
- replace the ES3 renderer path with a GLES2 renderer or a verified GLES2-compatible backend;
- measure peak resident memory while recompiling and playing;
- verify Roslyn/runtime compilation on the device class.

This is a major port, not a small compatibility patch. Keep it blocked until a minimal API22 + ARMv7 host and native dependency proof exists.

### Route B — PS1 emulation frontend/core

This is the fallback if Route A fails its runtime or memory gates. A 32-bit ARM PS1 emulator with a GLES2 renderer is architecturally closer to the target. It must be evaluated for:
- an Android build that actually supports API 22 (not just current Android);
- ARMv7 binaries;
- GLES2 renderer availability and Mali-450 behavior;
- gamepad hotplug support;
- ability to load a legally supplied Crash Bandicoot 1 disc image;
- RAM use and audio/video performance at 1280×720.

PCSX-ReARMed is selected as the emulator core. A small Java/JNI host has been added, but neither build nor runtime behavior is verified.

## 4. Gamepad/touch behavior — required acceptance contract

The existing upstream Android gamepad code already listens for device add/remove/change, rescans Android input devices, routes gamepad key and motion events, and publishes a connection callback. Its activity hides the touch overlay and calls `DismissInput()` when a physical pad is reported.

The target port must preserve and strengthen this behavior:
- Count only physical `SOURCE_GAMEPAD` / `SOURCE_JOYSTICK` devices; do not classify a TV remote, keyboard, mouse, touchscreen or virtual input device as a gamepad.
- On the first valid gamepad connection: hide the touch overlay, disable it for hit testing/focus, cancel all active pointers, and clear virtual-pad state immediately.
- On disconnect: rescan devices and restore touch only if the device actually has a touchscreen.
- Rescan on activity resume, not only on hotplug callbacks.
- If multiple controllers are connected, keep touch disabled until the last qualifying controller disconnects.
- A controller connection change must be marshalled to the UI thread before changing Android Views.
- Do not allow a stale touch pointer to remain pressed after a gamepad connects.

This policy is a specification only; it has not yet been integrated into an Android 5.1 host.

## 5. Build gates and current state

| Gate | Required evidence | Status |
|---|---|---|
| A. Upstream architecture | source/project audit | PASS |
| B. API 22 host | minimal app launches on API 22 | BLOCKED / not built |
| C. ARMv7 native deps | all required .so files built and loaded | BLOCKED / no ARMv7 Rabbitizer in upstream tree |
| D. GLES2 renderer | ES2 context and game frame rendered | BLOCKED |
| E. Memory | measured peak fits device | BLOCKED |
| F. Gamepad/touch policy | hotplug + pointer cancellation verified | SPECIFIED, not integrated |
| G. Game boot/gameplay | title screen and playable level | NOT STARTED |

## 6. Next engineering action

Do not import the complete upstream AndroidRuntimeHost into this repository yet. First perform a dependency-level ARMv7/API22 audit and a source/build audit of candidate PS1 emulator cores. Choose Route A only if the API22 runtime and ARMv7 native dependencies have a credible build path; otherwise implement a small dedicated Android 5.1 frontend around a compatible emulator core.

This branch is an isolated engineering workspace inside the user's repository. It does not contain the commercial game, BIOS files, disc images, or copyrighted game assets. The user must supply their own legally obtained game dump.


## 7. Emulator route candidate identified: RetroArch + PCSX-ReARMed

A concrete fallback now has a credible compatibility path:

- The RetroArch Android package published by F-Droid lists Android 4.1+ and `armeabi-v7a` support. This includes API 22 as a platform version, subject to testing the exact APK and device.
- RetroArch's Android Gradle configuration has a 32-bit flavor with `armeabi-v7a` and `x86`, and its native build supports selecting GLES2 (`-lGLESv2`, `HAVE_OPENGLES2`) rather than requiring GLES3.
- RetroArch's own Android build notes describe a minimum API level 9 for the older Ant build; its newer Phoenix build README states minimum API 16. Both are below API 22.
- PCSX-ReARMed is explicitly ARM-oriented and documents an ARM MIPS-to-ARM recompiler and NEON optimizations. Its libretro build path is `make -f Makefile.libretro`.

Evidence:
- RetroArch Android package / API / ABI: https://f-droid.org/en/packages/com.retroarch/
- RetroArch Android Gradle build variants and GLES2 switch: https://github.com/libretro/RetroArch/blob/master/pkg/android/phoenix/build.gradle and https://github.com/libretro/RetroArch/blob/master/pkg/android/phoenix-common/jni/Android.mk
- RetroArch sideload build minimum API: https://github.com/libretro/RetroArch/blob/master/pkg/android/phoenix/sideload/README.md
- PCSX-ReARMed ARM architecture and build notes: https://github.com/libretro/pcsx_rearmed (see upstream README / Makefile.libretro)

### Decision

Route B is now the leading feasibility candidate for the Philips TV, not yet a verified working port. It avoids the .NET 10/CoreCLR/API26 and ARM64-only native dependency stack. It also avoids requiring the Crash recompilation project to be rewritten for GLES2.

The next implementation stage should be a dedicated, minimal Android frontend that embeds or launches a verified RetroArch/PCSX-ReARMed 32-bit build, rather than copying the full RetroArch UI. The frontend must keep the game image user-supplied and configure the core, controls and video backend. Before integration, inspect the exact PCSX-ReARMed core build options and confirm that its selected video output path works with GLES2 on the target. RetroArch's own GLES2 frontend support does not by itself prove that every core video plugin or renderer is GLES2-compatible.

### Important constraints

- The F-Droid APK being available for Android 4.1+ proves the frontend's declared compatibility, not performance on this TV.
- The 29 MiB APK size is only package size; it says nothing about runtime memory.
- PCSX-ReARMed ARM/NEON support is promising for ARMv7, but the target's exact CPU capabilities and NEON availability must be confirmed before selecting NEON-specific builds.
- Do not bundle BIOS or copyrighted game data. The user supplies their own legally obtained game dump and any legally required firmware.


## 8. Input overlay behavior in the emulator candidate

RetroArch already has Android-specific input code and supports gamepad hotplug/input polling. Its configuration contains `DEFAULT_OVERLAY_HIDE_WHEN_GAMEPAD_CONNECTED`, but the upstream default is `false`. This means the required behavior must be explicitly enabled/configured; it must not be assumed to happen automatically.

A reported Android issue also documents cases where plugging a USB/Bluetooth gamepad or keyboard caused touchscreen input to stop registering. Therefore the target frontend must test both directions of the transition and must not equate “any external input device” with “physical gamepad connected”.

Required implementation for the custom frontend/fork:
1. Enable automatic overlay hiding when a controller is connected, then audit the Android input driver's actual connected-device classification.
2. Hide only for a qualifying gamepad/joystick; keyboard-only, mouse-only, remote-only and virtual devices must not hide touch controls.
3. Keep touch disabled while at least one qualifying gamepad remains connected.
4. On last gamepad removal, re-enable touch overlay only if Android reports a touchscreen feature.
5. On every transition, clear any active overlay pointer/button state to prevent stuck PS1 buttons.
6. Keep a manual “touch controls” override only if it does not violate the requested automatic behavior; default behavior remains automatic.

Sources:
- RetroArch default overlay setting: https://github.com/libretro/RetroArch/blob/master/config.def.h
- Android input driver: https://github.com/libretro/RetroArch/blob/master/input/drivers/android_input.c
- Reported external-device/touch regression: https://github.com/libretro/RetroArch/issues/16210

## 9. Current recommendation

Proceed with a **custom, minimal RetroArch + PCSX-ReARMed Android 5.1 ARMv7/GLES2 build** as the first playable proof, not a full static-recompilation port. Use the RetroArch frontend only as a proven compatibility scaffold initially; once core boot, audio, video and input work on API 22, reduce/customize the launcher UI. Keep the static-recompilation route documented as a future separate project, not as a prerequisite for the first playable build.


## 10. Android frontend source integration (unbuilt)
The `app/` project contains a Java Activity, JNI libretro bridge, GLES2 software-frame upload, pixel-format conversion, AudioTrack output, Android gamepad key/axis input, a multitouch overlay, SAF single-file image selection and serialization save states. The touch overlay and hardware input use independent button-state arrays.

The last observed core build failed at link time on four unresolved NEON GTE entry points. The core build flags now force `-mfpu=vfpv3-d16`, and the script checks that those NEON symbols are absent. This correction is source-only until the final authorized build.

Current gaps: multi-file CUE/CCD, disc swapping, full core options, BIOS management UI, configurable touch layout and runtime/performance verification. No copyrighted game data or BIOS is included.
