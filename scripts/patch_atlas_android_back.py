#!/usr/bin/env python3
"""Route Android Back to Atlas and hide the generic touch-menu Back while Atlas owns the screen."""
from pathlib import Path
import sys

OUTER = """        if matches!(&event,WindowEvent::KeyboardInput {event,..} if event.state==ElementState::Pressed && event.logical_key==winit::keyboard::Key::Named(winit::keyboard::NamedKey::BrowserBack))
        {
"""
OUTER_REPLACEMENT = """        if let WindowEvent::KeyboardInput { event, .. } = &event
            && event.state == ElementState::Pressed
            && (event.logical_key == winit::keyboard::Key::Named(winit::keyboard::NamedKey::BrowserBack)
                || (event.logical_key == winit::keyboard::Key::Named(winit::keyboard::NamedKey::Escape)
                    && self.native_on("atlas")
                    && crate::game::atlas_mod::with(|state| matches!(&state.mode, crate::game::atlas_mod::Mode::Map))))
        {
"""
ANCHOR = """            self.pad.touch.clear();
            crate::platform::hide();
            if let Err(e) = self.pad_back() {
"""
MARKER = "// Pavo: Android system Back and Escape share Atlas map close."
INSERT = f"""{MARKER}
            let atlas_map_back = self.native_on("atlas")
                && crate::game::atlas_mod::with(|state| {{
                    matches!(&state.mode, crate::game::atlas_mod::Mode::Map)
                }});
            let android_back =
                event.logical_key == winit::keyboard::Key::Named(winit::keyboard::NamedKey::BrowserBack)
                || (atlas_map_back
                    && event.logical_key == winit::keyboard::Key::Named(winit::keyboard::NamedKey::Escape));
            if android_back {{
                if crate::platform::active() {{
                    crate::platform::hide();
                    return;
                }}
                if self.pad.touch.editor.is_some() {{
                    if self.pad.touch.request_editor_back() {{
                        let _ = self.pad.touch.settings.save();
                        self.settings.touch = self.pad.touch.settings.clone();
                        self.pause = false;
                    }}
                    return;
                }}
                self.pad.touch.clear();
                crate::platform::hide();
                if atlas_map_back {{
                    // Match the system Back transition exactly for both Android
                    // navigation keys: consume Atlas' close request and leave
                    // the paused overlay, rather than reopening it next frame.
                    let close_requested = crate::game::atlas_mod::with(|state| {{
                        state.act(crate::game::atlas_mod::Action::Close, None);
                        state.take_close()
                    }});
                    if close_requested {{
                        self.pause_menu = false;
                        self.screen = crate::game::Screen::Playing;
                        self.capture(true);
                        return;
                    }}
                }}
                if let Err(e) = self.pad_back() {{
                    log::warn!("Android Back: {{e}}");
                }}
                return;
            }}
"""

TOUCH_CALL = "self.pad.touch_ui.draw(&mut hud, &self.gui.atlas, self.pad_in_menu());"
TOUCH_CALL_PATCHED = """self.pad.touch_ui.draw(
                    &mut hud,
                    &self.gui.atlas,
                    self.pad_in_menu() && !crate::game::atlas_mod::screen_open(),
                );"""
TOUCH_ACTION = ".action(batch.width, batch.height, point, self.pad_in_menu())"
TOUCH_ACTION_PATCHED = ".action(batch.width, batch.height, point, self.pad_in_menu() && !crate::game::atlas_mod::screen_open())"
TOUCH_ACTION_2 = ".action(b.width, b.height, p, self.pad_in_menu())"
TOUCH_ACTION_2_PATCHED = ".action(b.width, b.height, p, self.pad_in_menu() && !crate::game::atlas_mod::screen_open())"

def patch_text(source: str) -> tuple[str, bool]:
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise SystemExit("Android Atlas Back patch marker occurs more than once.")
        return source, False
    outer_count = source.count(OUTER)
    count = source.count(ANCHOR)
    if outer_count != 1 or count != 1:
        raise SystemExit(
            "Android Atlas Back patch: expected one pinned BrowserBack condition and pad_back anchor, "
            f"found condition={outer_count}, anchor={count}; refusing to modify another input path."
        )
    source = source.replace(OUTER, OUTER_REPLACEMENT, 1)
    return source.replace(ANCHOR, INSERT + ANCHOR, 1), True

def patch_touch_text(source: str) -> tuple[str, bool]:
    if "Pavo: Atlas owns the touch-menu Back slot." in source:
        if source.count("Pavo: Atlas owns the touch-menu Back slot.") != 1:
            raise SystemExit("Atlas touch Back marker occurs more than once.")
        return source, False
    if source.count(TOUCH_CALL) != 1:
        raise SystemExit(f"Expected one touch HUD draw call, found {source.count(TOUCH_CALL)}.")
    source = source.replace(
        TOUCH_CALL,
        "// Pavo: Atlas owns the touch-menu Back slot.\n                " + TOUCH_CALL_PATCHED,
        1,
    )
    if source.count(TOUCH_ACTION) != 1 or source.count(TOUCH_ACTION_2) != 1:
        raise SystemExit(
            "Expected one auxiliary and one direct touch action call, found "
            f"{source.count(TOUCH_ACTION)} and {source.count(TOUCH_ACTION_2)}."
        )
    source = source.replace(TOUCH_ACTION, TOUCH_ACTION_PATCHED, 1)
    source = source.replace(TOUCH_ACTION_2, TOUCH_ACTION_2_PATCHED, 1)
    return source, True

def patch_input_text(source: str) -> tuple[str, bool]:
    if "screen_open()" in source:
        if source.count("screen_open()") != 2:
            raise SystemExit("Atlas touch Back hit-test patch is only partially applied.")
        return source, False
    if source.count(TOUCH_ACTION) != 1 or source.count(TOUCH_ACTION_2) != 1:
        raise SystemExit(
            "Expected one auxiliary and one direct touch action call, found "
            f"{source.count(TOUCH_ACTION)} and {source.count(TOUCH_ACTION_2)}."
        )
    source = source.replace(TOUCH_ACTION, TOUCH_ACTION_PATCHED, 1)
    source = source.replace(TOUCH_ACTION_2, TOUCH_ACTION_2_PATCHED, 1)
    return source, True

def self_test() -> None:
    fixture = "before\n" + OUTER + ANCHOR + "after\n"
    patched, changed = patch_text(fixture)
    assert changed
    assert patched.count(MARKER) == 1
    assert patched.index(OUTER_REPLACEMENT) < patched.index(MARKER)
    assert patched.index(MARKER) < patched.index("self.pad_back()")
    assert "NamedKey::BrowserBack" in patched
    assert "NamedKey::Escape" in patched
    assert "Mode::Map" in patched and "Action::Close" in patched
    assert "state.take_close()" in patched
    assert "self.screen = crate::game::Screen::Playing" in patched
    assert "self.capture(true)" in patched
    again, changed_again = patch_text(patched)
    assert not changed_again and again == patched

    touch_fixture = (
        TOUCH_CALL + "\n"
        + TOUCH_ACTION + "\n"
        + TOUCH_ACTION_2 + "\n"
    )
    touch_patched, touch_changed = patch_touch_text(touch_fixture)
    assert touch_changed
    assert touch_patched.count("screen_open()") == 3
    assert "Pavo: Atlas owns the touch-menu Back slot." in touch_patched
    touch_again, touch_changed_again = patch_touch_text(touch_patched)
    assert not touch_changed_again and touch_again == touch_patched
    print("Android Atlas Back patch self-test: passed (system Back + touch Back draw/hit-test, map-only, idempotent).")

def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_atlas_android_back.py HORIZON_SOURCE | --self-test")
    root = Path(sys.argv[1]).resolve()
    game = root / "crates/horizon-client/src/game.rs"
    android_input = root / "crates/horizon-client/src/game/android_input.rs"
    if not game.is_file() or not android_input.is_file():
        raise SystemExit(f"Pinned Horizon game sources not found under: {root}")

    source = game.read_text(encoding="utf-8")
    patched, changed = patch_text(source)
    if changed:
        game.write_text(patched, encoding="utf-8")

    source = game.read_text(encoding="utf-8")
    touch_patched, touch_changed = patch_touch_text(source)
    if touch_changed:
        game.write_text(touch_patched, encoding="utf-8")

    source = android_input.read_text(encoding="utf-8")
    input_patched, input_changed = patch_input_text(source)
    if input_changed:
        android_input.write_text(input_patched, encoding="utf-8")

    print(
        "Android Atlas Back: system Back/Escape interception and touch Back suppression " +
        "(draw + hit-test) installed."
    )

if __name__ == "__main__":
    main()
