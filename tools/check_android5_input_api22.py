#!/usr/bin/env python3
"""Check Android API-22 compatibility and input lifecycle contracts statically."""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET


def require(source: str, fragment: str, label: str) -> None:
    if fragment not in source:
        raise SystemExit(f"FAIL: {label}: missing {fragment!r}")


def require_manifest_permission(manifest_path: Path, permission: str) -> None:
    """Require an exact Android uses-permission declaration in the manifest."""
    try:
        manifest = ET.parse(manifest_path).getroot()
    except (ET.ParseError, OSError) as error:
        raise SystemExit(f"FAIL: Android manifest is not valid/readable XML: {error}") from error

    android_name = "{http://schemas.android.com/apk/res/android}name"
    declared = {
        element.get(android_name)
        for element in manifest.findall("uses-permission")
    }
    if permission not in declared:
        raise SystemExit(f"FAIL: Android manifest: missing exact uses-permission {permission!r}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_android5_input_api22.py <horizon-source-root>")
    root = Path(sys.argv[1]).resolve()
    files = {
        "activity": root / "packaging/android/java/dev/horizon/android/HorizonActivity.java",
        "manifest": root / "packaging/android/AndroidManifest.xml",
        "gallery": root / "crates/horizon-client/src/android/gallery.rs",
        "ime": root / "crates/horizon-client/src/android/native_ime.rs",
        "android_main": root / "crates/horizon-client/src/android_main.rs",
        "input": root / "crates/horizon-client/src/game/android_input.rs",
        "game": root / "crates/horizon-client/src/game.rs",
        "platform": root / "crates/horizon-client/src/android/platform.rs",
        "pad": root / "crates/horizon-client/src/game/pad.rs",
        "touch": root / "crates/horizon-client-render/src/touch.rs",
        "touch_ui": root / "crates/horizon-client/src/touch_ui.rs",
        "gamepad": root / "crates/horizon-client-render/src/android_gamepad.rs",
        "runtime": root / "crates/horizon-client-render/src/android_runtime.rs",
        "launcher": root / "crates/horizon-client/src/android/launcher.rs",
        "launcher_pages": root / "crates/horizon-client/src/android/launcher_pages.rs",
        "platform": root / "crates/horizon-client/src/android/platform.rs",
    }
    missing = [str(path) for path in files.values() if not path.is_file()]
    if missing:
        raise SystemExit(f"FAIL: required Android input sources missing: {missing}")
    src = {name: path.read_text(encoding="utf-8") for name, path in files.items()}

    require(src["gallery"], "(23..=28).contains(&sdk)", "runtime permission API gate")
    require(src["gallery"], "(23..=28).contains(&request.sdk)", "worker permission polling API gate")
    require(src["gallery"], '"checkSelfPermission"', "runtime permission check")
    require(src["gallery"], '"requestPermissions"', "runtime permission request")
    if src["gallery"].count("permission(env, activity)?") != 1 or src["gallery"].count("permission(&mut env, request.activity.as_obj())?") != 1:
        raise SystemExit("FAIL: storage permission must have exactly the two reviewed call sites")
    require(src["manifest"], 'android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="28"', "legacy storage install permission")
    require_manifest_permission(files["manifest"], "android.permission.VIBRATE")
    require(src["ime"], "if sdk >= 23 {\n                            let insets", "API-23 root window insets gate")
    require(src["ime"], "if !insets.is_null() {\n                                if !self.immersive", "nested WindowInsets body indentation")
    require(src["ime"], '"getRootWindowInsets"', "root window insets call")
    if src["ime"].count('"getRootWindowInsets"') != 1 or src["ime"].index("if sdk >= 23 {") > src["ime"].index('"getRootWindowInsets"'):
        raise SystemExit("FAIL: root window insets call is not dominated by the API-23 guard")
    require(src["ime"], "sdk >= 28", "display cutout API gate")
    require(src["ime"], "sdk >= 30", "modern WindowInsets API gate")
    require(src["ime"], "sdk >= 26", "focus highlight API gate")
    if src["platform"].count("if sdk >= 31") != 1 or src["platform"].count("if sdk >= 26") != 2:
        raise SystemExit("FAIL: expected API-31 manager and two API-26 vibration gates")
    require(src["platform"], '"(J)V"', "legacy API-22 vibrator fallback")
    effects = [i for i in range(len(src["platform"])) if src["platform"].startswith('"android/os/VibrationEffect"', i)]
    sdk26 = [i for i in range(len(src["platform"])) if src["platform"].startswith("if sdk >= 26", i)]
    sdk31 = src["platform"].find("if sdk >= 31")
    if len(effects) != 3 or not (sdk26[0] < effects[0] < sdk31 < effects[1] < sdk26[1] < effects[2]):
        raise SystemExit("FAIL: expected three VibrationEffect call sites, each version-gated")
    if src["platform"].count('"(J)V"') < 2:
        raise SystemExit("FAIL: phone and controller API-22 haptics must use the legacy vibrate(long) call")

    # NativeActivity's Java subclass is intentionally a SAF result bridge;
    # Android lifecycle/input events are delivered through android-activity/winit.
    require(src["activity"], "extends android.app.NativeActivity", "NativeActivity base")
    require(src["activity"], "onActivityResult", "legacy SAF result callback")
    for forbidden in ("requestPermissions(", "checkSelfPermission(", "onRequestPermissionsResult("):
        if forbidden in src["activity"]:
            raise SystemExit(f"FAIL: Java Activity unexpectedly calls {forbidden}")
    require(src["android_main"], "with_android_app", "winit Android event loop")
    require(src["android_main"], "enable_motion_axis", "Android motion axis registration")
    require(src["android_main"], "native_ime::initialize", "IME initialization on NativeActivity create")
    require(src["game"], "NamedKey::BrowserBack", "Android BACK key navigation mapping")
    require(src["launcher"], "fn resumed(&mut self", "winit activity resume callback")
    require(src["launcher"], "fn suspended(&mut self", "winit activity suspend callback")
    require(src["launcher"], "WindowEvent::Focused(false)", "launcher focus loss")
    require(src["launcher"], "horizon_client::android_runtime::clear_gamepads()", "launcher focus cleanup")
    require(src["launcher_pages"], "TouchPhase::Cancelled", "launcher touch cancellation")

    # Press/release and cancellation must converge on the same input cleanup.
    require(src["input"], "TouchPhase::Started", "touch press")
    require(src["input"], "TouchPhase::Ended", "touch release")
    require(src["input"], "TouchPhase::Cancelled", "touch cancellation")
    require(src["input"], "android_release_touch_keys(true)", "cancelled touch key release")
    require(src["input"], "pub(super) fn android_release_touch_keys", "central touch release path")
    require(src["game"], "WindowEvent::Focused(false)", "focus loss handling")
    require(src["game"], "self.android_release_touch_keys(true)", "focus loss releases held touch inputs")
    require(src["game"], "horizon_client::android_runtime::clear_gamepads()", "focus loss clears gamepads")
    require(src["game"], "WindowEvent::Occluded(backgrounded)", "background state handling")
    require(src["game"], "if *backgrounded {\n                self.android_release_touch_keys(true);", "occlusion releases held touch inputs")
    require(src["game"], "fn suspended(&mut self", "winit surface suspension")
    require(src["game"], "horizon_client::android_runtime::clear_keypad();", "suspension clears virtual keypad holds")
    require(src["pad"], "if !self.focused", "unfocused touch/keypad cleanup")
    require(src["pad"], "clear_gamepads()", "unfocused controller cleanup")

    # Preserve multi-device controller edges, axis semantics and disconnect cleanup.
    require(src["gamepad"], "96 => Button::South", "Android controller A")
    require(src["gamepad"], "97 => Button::East", "Android controller B keycode")
    require(src["gamepad"], "pub fn remove(&mut self, id: i32)", "per-device state removal")
    require(src["gamepad"], "fn android_back_key_is_not_a_controller_button()", "back-key collision regression test")
    if "97 | 4 => Button::East" in src["gamepad"]:
        raise SystemExit("FAIL: Android KEYCODE_BACK (4) is still mapped to controller East")
    require(src["gamepad"], "d.pending.set(b, true)", "short press edge retention")
    require(src["gamepad"], "fn a_short_press_survives_until_one_poll_and_disconnect_clears_it()", "controller short press regression test")
    require(src["gamepad"], "fn android_y_is_inverted_and_hats_do_not_erase_key_dpad()", "controller axis and D-pad regression test")
    require(src["gamepad"], "fn disconnecting_one_controller_preserves_the_other()", "per-device disconnect regression test")
    require(src["runtime"], "DeviceEvent::Removed", "device disconnect handling")
    require(src["runtime"], "pub fn remove_gamepad(id: i32)", "per-device disconnect API")
    require(src["runtime"], "devices.remove(id)", "per-device disconnect state removal")
    require(src["game"], "remove_gamepad(", "game disconnect routes exact device id")
    require(src["platform"], "set_native_gamepads(&controllers)", "native gamepad source filtering")
    require(src["platform"], "retain_gamepads(&ids)", "device retention")
    require(src["touch"], "sprint_toggle_survives_finger_release_and_clears_on_focus_loss", "touch toggle lifecycle regression test")
    require(src["touch_ui"], "tap_release_cancel_and_second_finger", "touch tap/cancel regression test")
    print("PASS: API-22 permission and WindowInsets calls are version-gated.")
    print("PASS: NativeActivity/winit, touch press/release/cancel, focus/background cleanup and gamepad edges are present.")
    print("LIMITATION: static source verification only; no Rust/NDK/APK/device execution performed.")


if __name__ == "__main__":
    main()
