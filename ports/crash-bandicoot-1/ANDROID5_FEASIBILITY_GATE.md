# Crash Bandicoot 1 — Android 5.1 feasibility gate

Branch: `port/crash1-android5-gamepad`

Status: source audit complete; no APK or game code has been ported.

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

No emulator has been selected or integrated yet. Do not claim compatibility until its source/build configuration and minimum API are verified.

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
