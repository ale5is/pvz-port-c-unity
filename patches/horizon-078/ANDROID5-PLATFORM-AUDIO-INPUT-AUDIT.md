# Android 5 platform, audio and input source audit

Pinned source: Horizon Android 0.7.8, `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
Target: Android 5.1 / API 22, `armeabi-v7a`, GLES 2.0 / GLSL ES 1.00, Mali-450.

This audit closes the platform/audio/input inventory omitted from the GLES2
renderer replacement ledger. It is a source and dependency map, **not** a claim
that the complete Android client or its audio devices have been built or tested.

## 1. Platform and packaging compatibility

| Current source | Finding | Required migration action |
|---|---|---|
| `packaging/android/build.gradle:8` | Default `minSdk` is 28. | The API-22 package must pass `-PminSdk=22`; the current Android5 patcher changes `tools/android_build.py` to do this for `armeabi-v7a`. Keep the final Gradle value and APK manifest in sync. |
| `packaging/android/AndroidManifest.xml:7` | Upstream declares GLES 3.0 as required. | Final API-22 release must declare GLES 2.0 as required. The current diagnostic patch changes this to GLES 2.0 but `required=false`; that is only an installation diagnostic, not the final device-capability declaration. |
| `packaging/android/java/dev/horizon/android/HorizonDocumentsProvider.java` | `DocumentsContract.Path` / `findDocumentPath` is API 26. | Keep the exact removal in `tools/android5_patch.py`; retain the rest of the SAF provider and document operations. |
| `crates/horizon-friends/Cargo.toml`, `crates/horizon-friends/src/reach.rs` | `if-addrs` reaches Bionic `getifaddrs`, unavailable on the target API 22 floor. | Keep `if-addrs` out of Android dependencies and compile the interface-enumeration loop only off Android. Preserve the Android loopback/STUN/relay candidate behavior. |
| `crates/horizon-client/src/android_main.rs`, `crates/horizon-client/src/android/native_ime.rs`, `packaging/android/java/dev/horizon/android/HorizonActivity.java` | NativeActivity/Winit startup, JNI activity ownership, IME, pointer capture and document picker are already implemented. | Reuse the implementation; verify every API newer than 22 remains SDK-gated. Do not replace the Android entry point with a desktop event loop. |
| `crates/horizon-android/build.rs`, `tools/android_build.py` | ARMv7 native code also needs the NDK C++ runtime packaged. | Preserve the ARMv7 `libc++_shared.so` staging and ELF/link checks when adding Oboe or other C++ audio code. |

The current diagnostic patch is `tools/android5_patch.py`. Its exact effects are:

1. remove API-26 `findDocumentPath`;
2. lower the ARMv7 Gradle minimum to API 22;
3. disable default features but explicitly enable the `audio` feature for ARMv7;
4. package the NDK ARMv7 `libc++_shared.so`;
5. allow GLES2 installation for diagnostics (`required=false`);
6. remove the Android API-24 `getifaddrs` dependency path.

The ARMv7 feature list now enables only `audio` on top of
`--no-default-features`; the active OpenSL patcher removes CPAL from Android's
target dependency path. The release manifest must still require GLES2 rather
than merely permitting installation.

## 2. Built-in game sound: existing logic is reusable, current device backend is not

### Exact upstream code to preserve

- `crates/horizon-client-render/src/audio.rs`: sound cache, Ogg/Vorbis decode,
  channel/source state, mixer, gain/pitch/looping, positional attenuation,
  stereo panning, listener/world ownership, splitscreen sharing and output
  stream lifecycle.
- `crates/horizon-client-render/src/sound_engine.rs`: sound instance and
  channel bookkeeping, tick scheduling, category volume, pause/resume and
  source semantics.
- `crates/horizon-client-render/src/sound_events.rs` and
  `sound_preview.rs`: event registry, sound selection and UI preview behavior.
- `crates/horizon-client/src/music.rs`: music selection, scheduling and
  resource lifecycle.
- `crates/horizon-client/src/game.rs`: constructs the client `Audio`, ticks
  sound state and owns the transition into the running game.
- `crates/horizon-client/src/android/launcher.rs` and
  `android/launcher_pages.rs`: launcher preview audio; `Launcher.audio` is
  transferred to Game so the output is not unnecessarily reopened.
- `crates/horizon-client-render/src/android_runtime.rs`: Android sound-cache
  budget (`sound_cache_budget`) and shared low-memory policy.
- Prepared Minecraft resources: `assets/<namespace>/sounds.json` and the
  referenced Ogg/Vorbis files under the prepared resource root.

The mixer and vanilla-facing sound behavior should be reused. Reimplementing
the whole sound engine would duplicate working semantics and is not required.

### API-22 output backend implementation

`crates/horizon-client-render/Cargo.toml` declares optional `cpal = 0.16`; its
`audio` feature enables that dependency. CPAL 0.16 migrated Android from Oboe
to `ndk::audio` / AAudio and raised its minimum Android version to API 26. The
new `android-opensl-audio.py` patcher keeps CPAL on non-Android targets and
installs an Android OpenSL ES output backend instead. The ARMv7 build command
now uses `--no-default-features --features audio`, so the vanilla mixer is
included without enabling optional default features.

CPAL 0.16 remains unsuitable as the Android API-22 backend. See the pinned
[CPAL 0.16 changelog](https://github.com/RustAudio/cpal/blob/v0.16.0/CHANGELOG.md).
Oboe 0.6 was the earlier candidate because it selects OpenSL ES on older
Android, but this implementation uses the NDK OpenSL ES API directly instead
of adding another runtime/backend dependency.

The generated backend creates one OpenSL ES engine, output mix, player and
Android simple-buffer queue. Horizon's existing mixer runs on a worker thread
and writes fixed-size PCM16 stereo buffers into a bounded SPSC ring. The native
buffer callback only drains that ring; it does not lock the mixer, allocate or
run the mixer. Queue-enqueue failure is published atomically and the owner
Audio tick attempts to recreate the stream on the game thread. `set_device`
destroys the previous stream before opening another because OpenSL ES permits
one engine per application. `Audio.output_requested` distinguishes a failed
requested output from `Audio::silent`: an explicit device change can retry an
initial-open or recovery failure, while dedicated-server/shared Audio values
remain silent and never create a second OpenSL engine.

The implementation currently exposes only the Android default output (label
`OpenSL ES`), fixed at 44.1 kHz stereo PCM16. It does not provide Android route
selection or background/lifecycle audio recovery. The mixer worker still uses
the existing mixer internals and must be profiled for CPU and lock contention.
If automatic stream recreation fails, the backend remains disabled until an
explicit `set_device` retry; the retry path is kept distinct from intentional
silent/server instances.
The source patcher and checker are
`patches/horizon-078/android-opensl-audio.py`,
`tools/check_android5_opensl_audio.py` and
`tools/test_android5_opensl_audio_patcher.py`.

The OpenSL ES backend has now been compiled and linked in the ARMv7/API-22
native-library builds #1991, #1995 and #1999. Artifact #1999 includes the native
library and `libc++_shared.so`; its build metadata confirms the `audio` feature
and API-22 target. This is a native compile/link result, not validated speaker
playback. Pause/resume, device-route change, queue-recovery under real device
load, resource reload and Philips QM152E audio acceptance remain unperformed.
Keep the existing Android sound-cache cap and require physical playback
acceptance before declaring audio complete.

The `audio` Cargo feature must be explicitly enabled for the playable ARMv7
client after this backend is in place. Do not re-enable all default features
merely to obtain sound; keep optional mods/controllers independent.

## 3. Narrator: separate missing Android implementation

`crates/horizon-narrator/src/speech.rs` only registers Windows SAPI, macOS
`NSSpeechSynthesizer` and Linux Flite. No Android `TextToSpeech`/JNI backend is
integrated. The API-22 source patch explicitly returns
`Narrator unavailable on Android: no API-22 TextToSpeech backend is integrated`;
the existing narrator thread reports inactive and the UI uses the
`options.narrator.notavailable` toast path. No newer Android TTS dependency is
assumed or linked.

Classification: **explicitly unavailable optional feature**, not a first-playable
vanilla blocker. If Android screen narration becomes a release requirement,
add an Android `Speech` implementation using
`android.speech.tts.TextToSpeech` through the existing JNI/Activity
infrastructure, preserving the `Speech::{say, clear, idle}` queue contract and
doing all JNI work on a suitable attached thread; until then the unavailable
policy is intentional and verified by `check_android5_platform_dependencies.py`.

## 4. Touch, keyboard and controller input: reuse the existing Android path

| Source | Responsibility | Classification |
|---|---|---|
| `crates/horizon-client-render/src/touch.rs` | Multitouch state, gestures, joystick/control layouts, custom controls and editor model. | Reuse; preserve settings and ownership semantics. |
| `crates/horizon-client/src/touch_ui.rs` | Touch HUD, floating menu, virtual keyboard/pointer and HUD editor drawing. | Reuse logic; its draw batches must flow through the new GLES2 HUD/Frame path. |
| `crates/horizon-client-render/src/android_gamepad.rs` | Android key/axis mapping, triggers, D-pad, device selection and input mode. | Reuse; validate actual Philips remote/gamepad event codes. |
| `crates/horizon-client-render/src/android_runtime.rs` | Input-mode arbitration, keypad state, Android gamepad event store and runtime settings. | Reuse; preserve event-thread ownership and avoid duplicate polling. |
| `crates/horizon-client/src/game/android_input.rs` and `game/pad.rs` | Convert Android touch/key/controller events into existing Game actions. | Reuse; validate all press/release/cancel/focus-loss paths. |
| `crates/horizon-client/src/game.rs` | Winit `ApplicationHandler`, event dispatch, Game lifecycle and input-to-simulation routing. | Reuse with the renderer migration; do not replace the simulation loop. |
| `crates/horizon-client/src/android/native_ime.rs`, `android_main.rs`, and `packaging/android/java/dev/horizon/android/HorizonActivity.java` | JNI keyboard, text input, pointer capture, native Activity and document picker. | Reuse with API guards and device validation. |
| `crates/horizon-client-input/src/*` | Backend-neutral key names/bindings, mouse, clipboard and input options. | Reuse; Android-specific device polling stays in the Android runtime above. |

`android-api22-input.py` now applies the SDK-specific input compatibility
patches: runtime permission requests are limited to API 23–28 while API22 keeps
install-time storage permission; `getRootWindowInsets` is gated to API23+;
VibrationEffect is gated to API26+ with the legacy `vibrate(long)` fallback;
Android Back keycode 4 is no longer misclassified as controller B; per-device
gamepad removal and touch/key/gamepad cleanup on suspend/occlusion are retained.
Its checker and fixture test are `tools/check_android5_input_api22.py` and
`tools/test_android5_input_api22_patcher.py`.

There is no reason to rewrite the touch/gamepad system as part of the GLES2
renderer replacement. Its HUD output is connected to the active Game Frame/HUD
backend path, and the API-22 compatibility patcher/checkers passed the clean
source integration and ARMv7/API-22 build in #1991. Touch cancellation,
simultaneous fingers, controller reconnect, keyboard/IME, remote D-pad and
focus/background transitions still require actual device validation.

## 5. Simple Voice Chat is a separate optional audio stack

SVC is optional and is not part of the vanilla Android 5 startup/playable path.
There are two distinct local directories that must not be conflated:

- `mod/simple-voice-chat/README.md` describes an API-80 adaptation of the
  Simple Voice Chat client for Horizon 0.7.8.
- `sources/simple-voice-chat/README.md` describes a separate clean-room
  implementation for game 26.3 / hooks 359; its `compatibility.json` pins a
  different Horizon revision.

Neither directory contains the LICENSE file its README refers to. Under the
repository's source-review rules, neither implementation is source-audited,
copied or modified here. Their provenance/license gates remain blocked.

The local integration workflow had two concrete repository-layout defects:
it attempted `git submodule update upstream/horizon-078` and then ran
`git -C upstream/horizon-078 apply`, although Horizon is an ordinary tracked
tree and `.gitmodules` contains only `sources/jade-horizon`. The workflow now
verifies the 4,529 tracked vendor files and applies the two local patches from
the repository root with `git apply --directory=upstream/horizon-078`. Both
patches passed `git apply --check` against the vendored source in this audit.

The SVC workflow's Android target is AArch64, not `armeabi-v7a` / API 22, so it
does not establish compatibility with the Philips target. `RECORD_AUDIO` is
only relevant to microphone capture, not ordinary game playback. If SVC is
retained later, first supply verifiable license/provenance evidence, then audit
its complete capture/playback dependency closure and validate it separately on
API 22. Do not infer its audio backend from the vanilla CPAL audit.

The existing local integration artifacts are `audio-permission.patch`,
`voicechat-packets.patch`, `pavorizon-brand.py` and `native-mod-system.py`.
Both patch files passed `git apply --check --directory=upstream/horizon-078`;
this validates patch applicability only, not SVC source licensing or runtime.

SVC is **not a first-playable vanilla blocker** and remains explicitly blocked
as an optional feature until its license and API-22 runtime requirements are
resolved.

## 6. One-pass migration order and acceptance gates

1. Keep the Android API-22 packaging fixes and native link/runtime checks; make
   the final manifest require GLES2 and keep ARMv7 ABI/minSdk metadata exact.
2. Finish the native GLES2 Game renderer and the single EGL owner / Loading →
   Game handoff described by `ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md`.
3. Compile/link the new OpenSL ES backend for `armeabi-v7a` / API22 and run
   actual speaker, pause/resume, resource reload and device recovery tests.
4. Reuse touch, keyboard and controller code; connect its HUD output to the
   actual Frame 35 GLES2 draw path and validate device events.
5. Decide separately whether Android narrator and Simple Voice Chat are
   release requirements. Implement Android TTS or Oboe microphone/speaker
   support only if those features are retained.

The platform/audio/input references are now cross-checked by
`android5-migration-source-map.json`; this is not an audit-closure declaration.
Still required before calling migration complete: a full `armeabi-v7a` / API-22
Rust cdylib + native link, APK manifest/ABI inspection, GLSL ES 1.00 validation,
actual EGL context-loss/resume tests, touch/controller/IME tests, sound playback
and memory/latency measurements on the Philips QM152E. Host tests and a GLES2
probe do not substitute for these gates.
