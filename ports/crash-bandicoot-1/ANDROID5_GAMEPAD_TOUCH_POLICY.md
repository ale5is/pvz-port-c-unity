# Crash Bandicoot 1 — Android 5 gamepad/touch policy

Target: Android 5.1 / API22, armeabi-v7a, GLES2 Philips Android TV.

## Implemented source behavior
- Enumerate devices at Activity creation, input-device add/remove/change and Activity resume.
- Count only non-virtual devices advertising SOURCE_GAMEPAD or SOURCE_JOYSTICK. D-pad-only TV remotes, keyboards, mice and touchscreens do not trigger gamepad mode.
- When one or more physical gamepads are present, hide the touch overlay with GONE, disable it for input/focus, clear all touch pointers and release the touch-button mask.
- Keep physical controller state in a separate native button array; clearing touch never erases a held hardware button.
- Keep touch hidden while any qualifying controller remains connected.
- Restore touch only if PackageManager reports FEATURE_TOUCHSCREEN. The Philips TV without a touchscreen therefore never shows virtual buttons.
- Rescan on resume and clear stale physical button states after device changes.
- Map gamepad buttons, joystick axes, hat axes and trigger axes to libretro joypad inputs. D-pad-only remote key events can still control the game without counting as a gamepad.

## Acceptance tests still required
- Touchscreen device with no pad: touch controls work.
- Connect one pad: touch becomes GONE and stops receiving taps; physical input works.
- Connect a second pad, then remove the first: touch stays hidden.
- Remove the last pad: touch returns only on touchscreen hardware.
- Plug/unplug while a touch pointer is down: no stuck virtual button.
- TV remote, keyboard or mouse alone: touch policy does not switch to gamepad mode.
- Background/resume with a pad attached: rescan restores correct state.

## Status
The behavior is source-integrated but unbuilt and untested on the Philips TV. Do not mark the acceptance tests as passed until the final APK is installed and exercised on hardware.
