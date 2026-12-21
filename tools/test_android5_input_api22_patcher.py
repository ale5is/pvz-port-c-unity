#!/usr/bin/env python3
"""Test API-22 input patching, idempotence and exact scope."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/android-api22-input.py"
sys.path.insert(0, str(ROOT / "tools"))
from check_android5_input_api22 import require_manifest_permission


def run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PATCHER), str(root)], text=True, capture_output=True)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pavo-api22-input-") as temporary:
        root = Path(temporary)
        gallery = root / "crates/horizon-client/src/android/gallery.rs"
        ime = root / "crates/horizon-client/src/android/native_ime.rs"
        gamepad = root / "crates/horizon-client-render/src/android_gamepad.rs"
        runtime = root / "crates/horizon-client-render/src/android_runtime.rs"
        game = root / "crates/horizon-client/src/game.rs"
        platform = root / "crates/horizon-client/src/android/platform.rs"
        manifest = root / "packaging/android/AndroidManifest.xml"
        gallery.parent.mkdir(parents=True, exist_ok=True)
        ime.parent.mkdir(parents=True, exist_ok=True)
        gamepad.parent.mkdir(parents=True, exist_ok=True)
        runtime.parent.mkdir(parents=True, exist_ok=True)
        game.parent.mkdir(parents=True, exist_ok=True)
        platform.parent.mkdir(parents=True, exist_ok=True)
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text('''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.VIBRATE" />
</manifest>
''', encoding="utf-8")
        require_manifest_permission(manifest, "android.permission.VIBRATE")
        manifest.write_text('''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
</manifest>
''', encoding="utf-8")
        try:
            require_manifest_permission(manifest, "android.permission.VIBRATE")
        except SystemExit as error:
            assert "missing exact uses-permission 'android.permission.VIBRATE'" in str(error)
        else:
            raise AssertionError("checker accepted a manifest without android.permission.VIBRATE")
        gallery.write_text('''if sdk <= 28
            && !permission(env, activity)?
            && !PERMISSION_PENDING.swap(true, Ordering::Relaxed)
        {
            request_permissions()?;
        }
        let legacy = if sdk <= 28 { old_storage() } else { None };
        if request.sdk <= 28 {
        let deadline = Instant::now();
        while !permission(&mut env, request.activity.as_obj())? { wait(); }
        }
''', encoding="utf-8")
        gamepad.write_text('''pub fn button(code: u32) -> Option<Button> {
    Some(match code {
        97 | 4 => Button::East,
        _ => return None,
    })
}
pub struct Devices;
impl Devices {
    pub fn retain(&mut self, ids: &[i32]) {
        self.devices.retain(|id, _| ids.contains(id));
        if self.active.is_some_and(|id| !ids.contains(&id)) {
            self.active = None;
        }
    }
}
#[cfg(test)]
mod tests {
    #[test]
    fn drift_neutral_and_repeats_do_not_select_another_controller() {}
}
''', encoding="utf-8")
        runtime.write_text('''pub fn gamepad_event(id: i32, event: &DeviceEvent) -> bool {
    let activity = {
        let mut devices = GAMEPADS.lock().unwrap();
        match *event {
            DeviceEvent::Removed => {
                devices.clear();
                false
            }
            _ => false,
        }
    };
    activity
}
pub fn clear_gamepads() {
    GAMEPADS.lock().unwrap().clear();
}
''', encoding="utf-8")
        game.write_text('''if matches!(event, DeviceEvent::Removed) {
    self.android_release_touch_keys(true);
    self.physical_keys.clear();
    self.physical_buttons.clear();
    self.keys.clear();
    self.modifiers = winit::keyboard::ModifiersState::empty();
    self.toggles = Default::default();
    self.left = false;
    self.right = false;
            horizon_client::android_runtime::clear_gamepads();
            horizon_client::android_runtime::clear_keypad();
    self.capture(false);
    return;
}
        // Preserve the text session; Android hides its window on real backgrounding.
        self.android_release_touch_keys(true);
        self.capture(false);
        if let WindowEvent::Occluded(backgrounded) = &event {
            self.backgrounded = *backgrounded;
            if *backgrounded && self.title.is_none() && self.screen == Screen::Playing {
                self.screen = Screen::Paused;
            }
        }
''', encoding="utf-8")
        platform.write_text('''    with_vibrator(|env, service| {
        let effect = env
            .call_static_method(
                "android/os/VibrationEffect",
                "createOneShot",
                "(JI)Landroid/os/VibrationEffect;",
                &[
                    JValue::Long(i64::from(pulse.millis.min(1000))),
                    JValue::Int(amplitude),
                ],
            )?
            .l()?;
        env.call_method(
            service,
            "vibrate",
            "(Landroid/os/VibrationEffect;)V",
            &[JValue::Object(&effect)],
        )?;
        VIBRATING.with(|v| v.set(true));
    });
        let effect = env
            .call_static_method(
                "android/os/VibrationEffect",
                "createOneShot",
                "(JI)Landroid/os/VibrationEffect;",
                &[
                    JValue::Long(i64::from(pulse.millis.min(1000))),
                    JValue::Int(amplitude),
                ],
            )?
            .l()?;
        env.call_method(
            &vibrator,
            "vibrate",
            "(Landroid/os/VibrationEffect;)V",
            &[JValue::Object(&effect)],
        )?;
''', encoding="utf-8")
        ime.write_text('''                    let unrelated = (|| -> jni::errors::Result<()> {
                        Ok(())
                    })();
                    let result = (|| -> jni::errors::Result<()> {
                        let insets = env
                            .call_method(
                                &self.native,
                                "getRootWindowInsets",
                                "()Landroid/view/WindowInsets;",
                                &[],
                            )?
                            .l()?;
                        if !insets.is_null() {
                            let sdk = env
                                .get_static_field("android/os/Build$VERSION", "SDK_INT", "I")?
                                .i()?;
                            if !self.immersive.load(Ordering::Acquire) && sdk >= 30 {
                                let navigation = env
                                    .call_method(
                                        &insets,
                                        "getInsets",
                                        "(I)Landroid/graphics/Insets;",
                                        &[JValue::Int(2)],
                                    )?
                                    .l()?;
                                for (i, field) in
                                    ["left", "top", "right", "bottom"].into_iter().enumerate()
                                {
                                    safe[i] = env.get_field(&navigation, field, "I")?.i()?.max(0) as u32;
                                }
                            }
                            if self.avoid_cutout.load(Ordering::Acquire) && sdk >= 28 {
                                let cutout = env
                                    .call_method(
                                        &insets,
                                        "getDisplayCutout",
                                        "()Landroid/view/DisplayCutout;",
                                        &[],
                                    )?
                                    .l()?;
                                if !cutout.is_null() {
                                    for (i, method) in [
                                        "getSafeInsetLeft",
                                        "getSafeInsetTop",
                                        "getSafeInsetRight",
                                        "getSafeInsetBottom",
                                    ]
                                    .into_iter()
                                    .enumerate()
                                    {
                                        safe[i] = safe[i].max(
                                            env.call_method(&cutout, method, "()I", &[])?
                                                .i()?
                                                .max(0)
                                                as u32,
                                        );
                                    }
                                }
                            }
                        }
                        Ok(())
                    })();
''', encoding="utf-8")
        first = run(root)
        if first.returncode:
            raise AssertionError(f"patch failed: {first.stdout}\n{first.stderr}")
        patched_gallery = gallery.read_text(encoding="utf-8")
        patched_ime = ime.read_text(encoding="utf-8")
        assert "if (23..=28).contains(&sdk)" in patched_gallery
        assert "if (23..=28).contains(&request.sdk)" in patched_gallery
        assert "let legacy = if sdk <= 28" in patched_gallery
        assert patched_ime.index("if sdk >= 23 {") < patched_ime.index('"getRootWindowInsets"')
        assert patched_ime.count('"getRootWindowInsets"') == 1
        assert "if !insets.is_null() {\n                                if !self.immersive" in patched_ime
        insets_call = patched_ime.index('"getRootWindowInsets"')
        ime_closure_start = patched_ime.rindex(
            "let result = (|| -> jni::errors::Result<()> {", 0, insets_call,
        )
        ime_closure_end = patched_ime.index("})();", ime_closure_start) + len("})();")
        ime_closure = patched_ime[ime_closure_start:ime_closure_end]
        assert ime_closure.count("{") == ime_closure.count("}"), "native IME insets closure must remain balanced"
        assert "97 => Button::East" in gamepad.read_text(encoding="utf-8")
        assert "97 | 4 => Button::East" not in gamepad.read_text(encoding="utf-8")
        assert "android_back_key_is_not_a_controller_button" in gamepad.read_text(encoding="utf-8")
        assert "fn disconnecting_one_controller_preserves_the_other" in gamepad.read_text(encoding="utf-8")
        assert "devices.remove(id)" in runtime.read_text(encoding="utf-8")
        assert "pub fn remove_gamepad(id: i32)" in runtime.read_text(encoding="utf-8")
        assert "remove_gamepad(" in game.read_text(encoding="utf-8")
        assert "self.android_release_touch_keys(true);\n        horizon_client::android_runtime::clear_gamepads();" in game.read_text(encoding="utf-8")
        assert "if *backgrounded {\n                self.android_release_touch_keys(true);" in game.read_text(encoding="utf-8")
        assert "if sdk >= 26" in platform.read_text(encoding="utf-8")
        assert platform.read_text(encoding="utf-8").count('"(J)V"') == 2
        assert platform.read_text(encoding="utf-8").count('"android/os/VibrationEffect"') == 2
        second = run(root)
        if second.returncode:
            raise AssertionError(f"second patch failed: {second.stdout}\n{second.stderr}")
        assert gallery.read_text(encoding="utf-8") == patched_gallery
        assert ime.read_text(encoding="utf-8") == patched_ime
        patched_gamepad = gamepad.read_text(encoding="utf-8")
        assert "97 => Button::East" in patched_gamepad
        assert "android_back_key_is_not_a_controller_button" in patched_gamepad
        second_gamepad = patched_gamepad
        patched_runtime = runtime.read_text(encoding="utf-8")
        patched_game = game.read_text(encoding="utf-8")
        patched_platform = platform.read_text(encoding="utf-8")

        # A changed upstream anchor must fail before silently writing a partial patch.
        broken = root / "broken"
        (broken / "crates/horizon-client/src/android").mkdir(parents=True)
        (broken / "crates/horizon-client/src/android/gallery.rs").write_text("changed upstream\n", encoding="utf-8")
        (broken / "crates/horizon-client/src/android/native_ime.rs").write_text("changed upstream\n", encoding="utf-8")
        failed = run(broken)
        assert failed.returncode != 0
        assert (broken / "crates/horizon-client/src/android/gallery.rs").read_text(encoding="utf-8") == "changed upstream\n"
        assert gamepad.read_text(encoding="utf-8") == second_gamepad
        assert runtime.read_text(encoding="utf-8") == patched_runtime
        assert game.read_text(encoding="utf-8") == patched_game
        assert platform.read_text(encoding="utf-8") == patched_platform
    print("PASS: API-22 input patch applies, preserves legacy storage/haptics, is idempotent and rejects drift.")


if __name__ == "__main__":
    main()
