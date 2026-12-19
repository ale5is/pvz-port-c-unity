#!/usr/bin/env python3
"""Patch API-22 permission, insets, haptics and Android controller lifecycle."""
import sys
from pathlib import Path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if source.count(new) == 1:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one source anchor, found {count}")
    return source.replace(old, new, 1)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: android-api22-input.py <horizon-source-root>")
    root = Path(sys.argv[1]).resolve()
    gallery = root / "crates/horizon-client/src/android/gallery.rs"
    ime = root / "crates/horizon-client/src/android/native_ime.rs"
    gamepad = root / "crates/horizon-client-render/src/android_gamepad.rs"
    runtime = root / "crates/horizon-client-render/src/android_runtime.rs"
    game = root / "crates/horizon-client/src/game.rs"
    platform = root / "crates/horizon-client/src/android/platform.rs"
    gallery_source = gallery.read_text(encoding="utf-8")
    ime_source = ime.read_text(encoding="utf-8")
    gamepad_source = gamepad.read_text(encoding="utf-8")
    runtime_source = runtime.read_text(encoding="utf-8")
    game_source = game.read_text(encoding="utf-8")
    platform_source = platform.read_text(encoding="utf-8")

    gallery_source = replace_once(
        gallery_source,
        "if sdk <= 28\n            && !permission(env, activity)?",
        "if (23..=28).contains(&sdk)\n            && !permission(env, activity)?",
        "gallery runtime permission guard",
    )
    gallery_source = replace_once(
        gallery_source,
        "if request.sdk <= 28 {\n        let deadline",
        "if (23..=28).contains(&request.sdk) {\n        let deadline",
        "gallery worker permission polling guard",
    )

    ime_source = replace_once(
        ime_source,
        """                    let result = (|| -> jni::errors::Result<()> {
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
""",
        """                    let result = (|| -> jni::errors::Result<()> {
                        let sdk = env
                            .get_static_field("android/os/Build$VERSION", "SDK_INT", "I")?
                            .i()?;
                        if sdk >= 23 {
                            let insets = env
                                .call_method(
                                    &self.native,
                                    "getRootWindowInsets",
                                    "()Landroid/view/WindowInsets;",
                                    &[],
                                )?
                                .l()?;
                            if !insets.is_null() {
""",
        "native IME root-insets API guard",
    )
    insets_call = ime_source.find('"getRootWindowInsets"')
    closure_start = ime_source.rfind(
        "let result = (|| -> jni::errors::Result<()> {", 0, insets_call,
    )
    closure_end = ime_source.find("})();", closure_start)
    if insets_call < 0 or closure_start < 0 or closure_end < 0:
        raise SystemExit("native IME API-23 guard: could not isolate the insets closure")
    closure = ime_source[closure_start:closure_end + len("})();")]
    opens = closure.count("{")
    closes = closure.count("}")
    if opens == closes + 1:
        ok_anchor = "                        Ok(())"
        if closure.count(ok_anchor) != 1:
            raise SystemExit("native IME API-23 guard: could not locate the closure return after the API-23 block")
        closure = closure.replace(ok_anchor, "                        }\n" + ok_anchor, 1)
    elif opens != closes:
        raise SystemExit(f"native IME API-23 guard: unexpected brace imbalance ({opens} opens, {closes} closes)")
    if closure.count("if sdk >= 23 {") != 1:
        raise SystemExit("native IME API-23 guard: expected exactly one SDK 23+ block")
    if closure.index("if sdk >= 23 {") > closure.index('"getRootWindowInsets"'):
        raise SystemExit("native IME API-23 guard: getRootWindowInsets is not protected by the SDK check")
    if opens == closes + 1:
        ime_source = ime_source[:closure_start] + closure + ime_source[closure_end + len("})();"):]
    insets_call = ime_source.find('"getRootWindowInsets"')
    closure_start = ime_source.rfind(
        "let result = (|| -> jni::errors::Result<()> {", 0, insets_call,
    )
    closure_end = ime_source.find("})();", closure_start)
    closure = ime_source[closure_start:closure_end + len("})();")]
    if closure.count("{") != closure.count("}"):
        raise SystemExit(
            "native IME API-23 guard: generated insets closure has unbalanced braces "
            f"({closure.count('{')} opens, {closure.count('}')} closes):\n{closure}"
        )
    insets_anchor = "                            if !insets.is_null() {\n"
    if closure.count(insets_anchor) != 1:
        raise SystemExit("native IME API-23 guard: could not locate the nested insets body")
    close_markers = (
        "\n                        }\n                        }\n                        Ok(())",
        "\n                            }\n                        }\n                        Ok(())",
    )
    close_marker = next((marker for marker in close_markers if marker in closure), None)
    if close_marker is None:
        raise SystemExit("native IME API-23 guard: could not locate the insets/SDK closure boundary")
    body_start = closure.index(insets_anchor) + len(insets_anchor)
    body_end = closure.index(close_marker, body_start)
    body = closure[body_start:body_end]
    first_body_line = body.splitlines()[0] if body else ""
    body_indent = len(first_body_line) - len(first_body_line.lstrip(" "))
    if body_indent == 28:
        body = "".join(
            ("    " + line) if line.strip() else line
            for line in body.splitlines(keepends=True)
        )
    elif body_indent != 32:
        raise SystemExit("native IME API-23 guard: unexpected nested insets body indentation")
    closure = (
        closure[:body_start]
        + body
        + "\n                            }\n                        }\n                        Ok(())"
        + closure[body_end + len(close_marker):]
    )
    ime_source = ime_source[:closure_start] + closure + ime_source[closure_end + len("})();"):]

    gamepad_source = replace_once(
        gamepad_source,
        "97 | 4 => Button::East,",
        "97 => Button::East,",
        "Android controller B keycode mapping",
    )
    gamepad_source = replace_once(
        gamepad_source,
        """    pub fn retain(&mut self, ids: &[i32]) {
        self.devices.retain(|id, _| ids.contains(id));
        if self.active.is_some_and(|id| !ids.contains(&id)) {
            self.active = None;
        }
    }
""",
        """    pub fn remove(&mut self, id: i32) {
        self.devices.remove(&id);
        if self.active == Some(id) {
            self.active = self.devices.keys().next_back().copied();
        }
    }
    pub fn retain(&mut self, ids: &[i32]) {
        self.devices.retain(|id, _| ids.contains(id));
        if self.active.is_some_and(|id| !ids.contains(&id)) {
            self.active = self.devices.keys().next_back().copied();
        }
    }
""",
        "per-device controller removal and active fallback",
    )
    gamepad_test = """    #[test]
    fn android_back_key_is_not_a_controller_button() {
        assert_eq!(button(4), None);
        assert_eq!(button(97), Some(Button::East));
    }
    #[test]
    fn disconnecting_one_controller_preserves_the_other() {
        let mut d = Devices::default();
        d.key(1, 96, true);
        d.key(2, 97, true);
        d.remove(2);
        assert_eq!(d.active_id(), Some(1));
        assert!(d.state().held(Button::South));
        assert!(!d.state().held(Button::East));
    }
"""
    if gamepad_source.count(gamepad_test) == 0:
        gamepad_source = replace_once(
            gamepad_source,
            "    #[test]\n    fn drift_neutral_and_repeats_do_not_select_another_controller() {",
            gamepad_test + "    #[test]\n    fn drift_neutral_and_repeats_do_not_select_another_controller() {",
            "Android back/controller keycode regression test",
        )
    elif gamepad_source.count(gamepad_test) != 1:
        raise SystemExit("Android back/controller keycode regression test: unexpected duplicate")

    runtime_source = replace_once(
        runtime_source,
        """            DeviceEvent::Removed => {
                devices.clear();
                false
            }
""",
        """            DeviceEvent::Removed => {
                devices.remove(id);
                false
            }
""",
        "Android runtime per-device disconnect",
    )
    runtime_source = replace_once(
        runtime_source,
        """pub fn clear_gamepads() {
    GAMEPADS.lock().unwrap().clear();
}
""",
        """pub fn clear_gamepads() {
    GAMEPADS.lock().unwrap().clear();
}
pub fn remove_gamepad(id: i32) {
    GAMEPADS.lock().unwrap().remove(id);
}
""",
        "Android runtime per-device removal API",
    )
    game_source = replace_once(
        game_source,
        """            horizon_client::android_runtime::clear_gamepads();
            horizon_client::android_runtime::clear_keypad();
""",
        """            horizon_client::android_runtime::remove_gamepad(
                winit::platform::android::native_device_id(device),
            );
            horizon_client::android_runtime::clear_keypad();
""",
        "Game per-device disconnect cleanup",
    )
    game_source = replace_once(
        game_source,
        """        // Preserve the text session; Android hides its window on real backgrounding.
        self.android_release_touch_keys(true);
        self.capture(false);
""",
        """        // Preserve the text session; Android hides its window on real backgrounding.
        self.android_release_touch_keys(true);
        horizon_client::android_runtime::clear_gamepads();
        horizon_client::android_runtime::clear_keypad();
        self.capture(false);
""",
        "Game suspension input release",
    )
    game_source = replace_once(
        game_source,
        """        if let WindowEvent::Occluded(backgrounded) = &event {
            self.backgrounded = *backgrounded;
            if *backgrounded && self.title.is_none() && self.screen == Screen::Playing {
""",
        """        if let WindowEvent::Occluded(backgrounded) = &event {
            self.backgrounded = *backgrounded;
            if *backgrounded {
                self.android_release_touch_keys(true);
                horizon_client::android_runtime::clear_gamepads();
                horizon_client::android_runtime::clear_keypad();
            }
            if *backgrounded && self.title.is_none() && self.screen == Screen::Playing {
""",
        "Game occlusion input release",
    )
    platform_source = replace_once(
        platform_source,
        """    with_vibrator(|env, service| {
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
""",
        """    with_vibrator(|env, service| {
        let sdk = env
            .get_static_field("android/os/Build$VERSION", "SDK_INT", "I")?
            .i()?;
        if sdk >= 26 {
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
        } else {
            env.call_method(
                service,
                "vibrate",
                "(J)V",
                &[JValue::Long(i64::from(pulse.millis.min(1000)))],
            )?;
        }
        VIBRATING.with(|v| v.set(true));
""",
        "API-26 phone vibration effect guard",
    )
    platform_source = replace_once(
        platform_source,
        """        let effect = env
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
""",
        """        if sdk >= 26 {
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
        } else {
            env.call_method(
                &vibrator,
                "vibrate",
                "(J)V",
                &[JValue::Long(i64::from(pulse.millis.min(1000)))],
            )?;
        }
""",
        "API-26 vibration effect fallback guard",
    )

    gallery.write_text(gallery_source, encoding="utf-8", newline="\n")
    ime.write_text(ime_source, encoding="utf-8", newline="\n")
    gamepad.write_text(gamepad_source, encoding="utf-8", newline="\n")
    runtime.write_text(runtime_source, encoding="utf-8", newline="\n")
    game.write_text(game_source, encoding="utf-8", newline="\n")
    platform.write_text(platform_source, encoding="utf-8", newline="\n")
    print("PASS: API-22 permissions, IME insets, haptics and controller lifecycle adaptations applied.")


if __name__ == "__main__":
    main()
