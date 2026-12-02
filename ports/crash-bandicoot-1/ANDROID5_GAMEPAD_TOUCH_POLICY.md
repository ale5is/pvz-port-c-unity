# Crash Bandicoot 1 — Android 5 gamepad/touch policy

This work is isolated on `port/crash1-android5-gamepad` in `ale5is/pvz-port-c-unity`. Do not merge into `main` until the port builds and is tested.

## Target device

- Android 5.1 / API 22
- `armeabi-v7a` (32-bit ARM)
- Mali-450, OpenGL ES 2.0
- Philips Android TV; remote/gamepad navigation must work without touch.

## Input policy

The Android host must detect a physical game controller and hide/disable the complete on-screen touch-control layer while at least one supported controller is connected.

1. Enumerate connected input devices at activity start and whenever the device configuration changes.
2. Count only actual game controllers (joystick/gamepad sources); do not classify keyboards, TV remotes, mice, or touchscreens as gamepads.
3. When the first gamepad becomes available, disable touch controls immediately: remove them from hit-testing and accessibility focus as well as hiding their visuals. Do not merely make them transparent.
4. When the last gamepad disconnects, restore touch controls if the device has a touchscreen. On a TV without a touchscreen, keep them hidden.
5. If a controller is connected while a touch pointer is down, cancel that pointer safely so it cannot leave a stuck virtual button.
6. If a controller disconnects while a touch control is held, restore the overlay in a neutral state; do not synthesize a stuck press.
7. Re-evaluate after activity resume and device add/remove/configuration events. Debounce transient disconnect/reconnect events to avoid flicker.
8. Keep controller input active regardless of touch-overlay visibility. Never route a gamepad through the virtual touch layer.

## Implementation notes

The upstream Crash Bandicoot Launcher currently has an Android host with `AndroidGamepad.cs`, `GameTouchRoot.cs`, and `TouchControllerView.cs`. The target policy belongs in the Android host layer, not in game logic. Port the minimal device-detection and visibility/input-gating behavior; do not copy unrelated UI or runtime code into this repository.

## Acceptance tests

- Start with no controller: touch controls are visible and usable on a touchscreen.
- Connect a USB/Bluetooth gamepad: all touch controls disappear and cannot receive taps; gamepad controls work.
- Disconnect the gamepad: touch controls return only when a touchscreen is present.
- Connect/disconnect during a held virtual button: no stuck input.
- TV remote/keyboard/mouse alone must not trigger gamepad mode.
- Reconnect after app resume: state is recalculated correctly.

## Current status

The Java touch overlay and Android input-device listener are source-integrated in the minimal host. Touch and physical-controller buttons are stored separately; hotplug hides touch only for non-virtual GAMEPAD/JOYSTICK sources. This remains unbuilt and untested on hardware.
