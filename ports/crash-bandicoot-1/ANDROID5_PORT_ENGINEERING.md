# Crash Bandicoot 1 Android 5 — port engineering checkpoint

Repository: `ale5is/pvz-port-c-unity`
Branch: `port/crash1-android5-gamepad`

This directory isolates the Crash Bandicoot 1 port work from the repository's existing projects. The branch is a workspace, not a claim that the Crash upstream source has already been imported or that an APK exists.

## Upstream audit

The selected upstream is `Matteo842/CrashBandicoot-Launcher`, which describes Crash 1 as a statically recompiled native game, not a conventional PS1 emulator. Its Android host already contains:

- `AndroidRuntimeHost/AndroidGamepad.cs`: Android InputManager listener, controller enumeration, HID key/axis handling, and a `ConnectionChanged` callback.
- `AndroidRuntimeHost/TouchControllerView.cs`: multitouch virtual PlayStation pad.
- `AndroidRuntimeHost/MainActivity.cs`: creates the touch overlay and calls `SyncTouchOverlay()` when controller connection changes.
- `AndroidRuntimeHost/GameTouchRoot.cs`: touch-root gesture handling.

The upstream's current `SyncTouchOverlay()` hides the touch view with `ViewStates.Gone` and calls `DismissInput()` when a physical pad is connected. This is the behavior to preserve. The listener rescans on device added/removed/changed and at startup. A TV remote/keyboard must not count as a gamepad; retain the upstream source filtering in `IsPadDevice`.

## Important compatibility finding

The upstream Android project currently targets `net10.0-android` with `SupportedOSPlatformVersion=26`, and its documented/packaged Android path is ARM64. That is not compatible with the requested Philips Android 5.1/API 22 + ARMv7 target as-is. Lowering the manifest minimum alone will not make .NET 10 run on API 22.

Therefore the first engineering gate is not the touch overlay: it is replacing/porting the Android host/runtime toolchain to one that supports API 22 and producing ARMv7 native dependencies. The current upstream cannot be honestly described as Android 5-compatible.

## Gamepad-driven touch overlay policy

When the Android host is ported, wire the following policy into its activity:

1. Attach the Android input-device listener at activity creation; enumerate existing devices immediately.
2. A device counts only when it is non-virtual and advertises `SOURCE_GAMEPAD` or `SOURCE_JOYSTICK`, after excluding known virtual/OEM input devices. Do not count `SOURCE_DPAD` alone: many TV remotes use it.
3. On the first physical gamepad connection, clear all virtual-pad state before hiding the overlay. Set visibility to `GONE`, and set `Enabled=false` so it cannot receive input or accessibility focus.
4. On the last gamepad disconnect, show and enable the overlay only if the device has a touchscreen. For a TV without a touchscreen, leave it hidden.
5. If a pad connects while a virtual pointer is held, cancel all pointer ownership and publish a zero virtual-pad mask. On disconnect, also start from a neutral mask.
6. Re-scan on activity resume to handle controllers connected while the app was backgrounded.
7. Keep physical input routing independent of overlay visibility. Hiding touch must never disable the hardware controller.

### Reference integration pattern

The upstream's existing `MainActivity.SyncTouchOverlay()` is the integration point. Preserve its `DismissInput()` call and strengthen it to explicitly disable interaction:

```csharp
void SyncTouchOverlay()
{
    if (_touchOverlay == null) return;

    bool padConnected = AndroidGamepad.IsConnected;
    if (padConnected)
    {
        _touchOverlay.DismissInput(); // release every pointer and clear virtual buttons
        _touchOverlay.Enabled = false;
        _touchOverlay.Focusable = false;
        _touchOverlay.Visibility = ViewStates.Gone;
        return;
    }

    bool hasTouchscreen = PackageManager?.HasSystemFeature(
        Android.Content.PM.PackageManager.FeatureTouchscreen) == true;

    _touchOverlay.Enabled = hasTouchscreen;
    _touchOverlay.Focusable = hasTouchscreen;
    _touchOverlay.Visibility = hasTouchscreen
        ? ViewStates.Visible
        : ViewStates.Gone;
}
```

This snippet is an integration target, not yet compiled into the upstream application. The repository branch does not contain the upstream Android host source, so the change must be applied when that source is imported into this isolated port workspace.

## Build and validation gates

| Gate | Required evidence | Status |
|---|---|---|
| A. Source/toolchain audit | Exact Android API, ABI, NDK/JDK/runtime requirements | Completed; API 22/ARMv7 mismatch found |
| B. Android 5 host | Host/runtime builds for API 22 + armeabi-v7a | Not started |
| C. Controller policy | Device listener, touch overlay hidden, touch state cleared | Specified; not integrated |
| D. Renderer | GLES 2.0 path on Mali-450 | Not started |
| E. First boot | APK launches on API 22 device | Not started |
| F. Gameplay | Title screen, first level, audio, save/load, controller | Not started |

No APK, runtime integration, physical-device test, or playable port is claimed at this checkpoint.
