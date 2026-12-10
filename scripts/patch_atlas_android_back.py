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
                    && crate::game::atlas_mod::screen_open()))
        {
"""
ANCHOR = """            self.pad.touch.clear();
            crate::platform::hide();
            if let Err(e) = self.pad_back() {
"""
MARKER = "// Pavo: Android system Back and Escape share Atlas map close."
INSERT = f"""{MARKER}
            let atlas_back = self.native_on("atlas")
                && crate::game::atlas_mod::screen_open();
            let android_back =
                event.logical_key == winit::keyboard::Key::Named(winit::keyboard::NamedKey::BrowserBack)
                || (atlas_back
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
                if atlas_back {{
                    self.android_release_atlas_touch_keys();
                    // Follow Atlas' navigation hierarchy using Android Back.
                    let close_requested = crate::game::atlas_mod::with(|state| {{
                        use crate::game::atlas_mod::{{Action, Mode}};
                        match &state.mode {{
                            Mode::Map => state.act(Action::Close, None),
                            Mode::Settings(_) => state.act(Action::SettingsBack, None),
                            Mode::List => state.act(Action::ListBack, None),
                            Mode::Edit(_) => state.act(Action::Cancel, None),
                            Mode::Closed => {{}}
                        }}
                        state.take_close()
                    }});
                    if close_requested {{
                        self.pause_menu = false;
                        self.screen = crate::game::Screen::Playing;
                        self.capture(true);
                    }}
                    return;
                }}
                crate::platform::hide();
                if let Err(e) = self.pad_back() {{
                    log::warn!("Android Back: {{e}}");
                }}
                return;
            }}
"""

TOUCH_CALL = ".draw(&mut hud, &self.gui.atlas, self.pad_in_menu());"
TOUCH_CALL_PATCHED = ".draw(&mut hud, &self.gui.atlas, self.pad_in_menu() && !crate::game::atlas_mod::screen_open());"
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
    marker = "Pavo: Atlas hides the gameplay touch overlays while its map is open."
    if marker in source:
        if source.count(marker) != 1:
            raise SystemExit("Atlas touch overlay marker occurs more than once.")
        return source, False

    anchors = [
        "            self.android_sync_pointer();\n            // Draw the virtual mouse pointer",
        "            if self.pad.touch_ui.virtual_mouse {\n                horizon_client::touch_ui::draw_pointer(",
        "            if (in_menu || !self.ui.hide_gui)",
        "            if !self.settings.keypad.enabled && (in_menu || !self.ui.hide_gui) {",
        "            let touch_controls_hidden = !crate::touch_visible()\n                && self.pad.touch.hud_opacity_scale <= 0.01\n                && self.pad.touch.editor.is_none();",
        "                self.pad.touch_ui.goy_mode = self.pad.touch.settings.control_style",
        "                    .draw(&mut hud, &self.gui.atlas, self.pad_in_menu());",
    ]
    counts = [source.count(anchor) for anchor in anchors]
    if counts != [1, 1, 1, 1, 1, 1, 1]:
        raise SystemExit(f"Expected unique Atlas touch overlay anchors, found {counts}.")

    source = source.replace(
        anchors[0],
        "            self.android_sync_pointer();\n"
        "            let atlas_screen_open = crate::game::atlas_mod::screen_open();\n"
        "            // Draw the virtual mouse pointer",
        1,
    )
    source = source.replace(
        anchors[1],
        "            if self.pad.touch_ui.virtual_mouse && !atlas_screen_open {\n"
        "                horizon_client::touch_ui::draw_pointer(",
        1,
    )
    source = source.replace(
        anchors[2],
        "            if !atlas_screen_open && (in_menu || !self.ui.hide_gui)",
        1,
    )
    source = source.replace(
        anchors[3],
        "            if !atlas_screen_open && !self.settings.keypad.enabled && (in_menu || !self.ui.hide_gui) {",
        1,
    )
    source = source.replace(
        anchors[4],
        "            let touch_controls_hidden = crate::game::atlas_mod::screen_open()\n"
        "                || (!crate::touch_visible()\n"
        "                    && self.pad.touch.hud_opacity_scale <= 0.01\n"
        "                    && self.pad.touch.editor.is_none());",
        1,
    )
    # The separate touch utility strip owns the P/More controls and floating pod.
    source = source.replace(
        anchors[5],
        "                if !crate::game::atlas_mod::screen_open() {\n"
        "                    self.pad.touch_ui.goy_mode = self.pad.touch.settings.control_style",
        1,
    )
    source = source.replace(
        anchors[6],
        "                    .draw(&mut hud, &self.gui.atlas, self.pad_in_menu());",
        1,
    )
    floating = """                self.pad.touch_ui.draw_floating_menu(
                    &mut hud,
                    &self.gui.atlas,
                    &self.pad.touch.settings,
                );
"""
    if source.count(floating) != 1:
        raise SystemExit("Expected one touch floating-menu draw block.")
    source = source.replace(floating, floating + "                }\n", 1)
    return source.replace(
        "            let atlas_screen_open = crate::game::atlas_mod::screen_open();",
        "            // " + marker + "\n            let atlas_screen_open = crate::game::atlas_mod::screen_open();",
        1,
    ), True

def patch_input_text(source: str) -> tuple[str, bool]:
    touch_marker = "Pavo: Atlas blocks generic touch-HUD actions while its map is open."
    ime_marker = "Pavo: Atlas consumes Android IME text before the generic keyboard poll."
    changed = False

    if touch_marker not in source:
        first = ".action(batch.width, batch.height, point, self.pad_in_menu())"
        second = "            && let Some(action) = self\n                .pad\n                .touch_ui\n                .action(b.width, b.height, p, self.pad_in_menu())"
        if source.count(first) != 1 or source.count(second) != 1:
            raise SystemExit(
                "Expected one pointer auxiliary action and one touch action call, found "
                f"{source.count(first)} and {source.count(second)}."
            )
        source = source.replace(
            first,
            first + ".filter(|_| !crate::game::atlas_mod::screen_open())",
            1,
        )
        source = source.replace(
            second,
            "            // " + touch_marker + "\n"
            "            && !crate::game::atlas_mod::screen_open()\n"
            + second,
            1,
        )
        changed = True
    elif source.count(touch_marker) != 1:
        raise SystemExit("Atlas touch input marker occurs more than once.")

    if ime_marker not in source:
        ime_anchor = "pub(super) fn android_poll_keyboard(&mut self) {\n        self.android_custom_events();"
        if source.count(ime_anchor) != 1:
            raise SystemExit(
                "Expected one Android keyboard polling entry point, "
                f"found {source.count(ime_anchor)}."
            )
        ime_replacement = (
            "pub(super) fn android_poll_keyboard(&mut self) {\n"
            "        // " + ime_marker + "\n"
            "        crate::game::atlas_android_ime::poll(self);\n"
            "        self.android_custom_events();"
        )
        source = source.replace(ime_anchor, ime_replacement, 1)
        changed = True
    elif source.count(ime_marker) != 1:
        raise SystemExit("Atlas Android IME marker occurs more than once.")

    drag_marker = "Pavo: the CursorMoved event below feeds the shared frame drag path once."
    if drag_marker not in source:
        menu_anchor = """    pub(super) fn android_menu_touch(
        &mut self,
        t: &Touch,
        events: &dyn super::event_loop::EventLoopCtl,
        id: WindowId,
    ) {
        self.android_sync_pointer();
        if self.pad.touch_ui.virtual_mouse {
"""
        direct_anchor = "        let direct = self.pad.touch_ui.direct_pointer(t.id, p, t.phase);"
        if source.count(menu_anchor) != 1 or source.count(direct_anchor) != 1:
            raise SystemExit(
                "Expected one Android menu-touch entry and one direct-pointer decision, found "
                f"{source.count(menu_anchor)} and {source.count(direct_anchor)}."
            )
        source = source.replace(
            menu_anchor,
            """    pub(super) fn android_menu_touch(
        &mut self,
        t: &Touch,
        events: &dyn super::event_loop::EventLoopCtl,
        id: WindowId,
    ) {
        self.android_sync_pointer();
        // Pavo: Atlas routes finger drags through the map's pointer capture.
        let atlas_screen_open = crate::game::atlas_mod::screen_open();
        if self.pad.touch_ui.virtual_mouse && !atlas_screen_open {
""",
            1,
        )
        source = source.replace(
            direct_anchor,
            """        // Pavo: the CursorMoved event below feeds the shared frame drag path once.
        // Do not pan here as well: atlas_bridge::frame already consumes its cursor delta.
        let direct = atlas_screen_open || self.pad.touch_ui.direct_pointer(t.id, p, t.phase);""",
            1,
        )
        changed = True
    elif source.count(drag_marker) != 1:
        raise SystemExit("Atlas touch-drag marker occurs more than once.")

    cancel_marker = "Pavo: cancel Atlas pointer capture when Android cancels a finger drag."
    aux_start = source.find("pub(super) fn android_aux_touch(")
    menu_start = source.find("pub(super) fn android_menu_touch(", aux_start + 1)
    if aux_start < 0 or menu_start < 0:
        raise SystemExit("Could not isolate the pinned Android auxiliary-touch handler.")
    aux_source = source[aux_start:menu_start]
    if cancel_marker not in aux_source:
        cancel_anchor = "        if t.phase == TouchPhase::Cancelled {\n"
        if aux_source.count(cancel_anchor) != 1:
            raise SystemExit(
                "Expected one Android cancelled-touch branch inside android_aux_touch, "
                f"found {aux_source.count(cancel_anchor)}."
            )
        cancel_insert = cancel_anchor + """            // Pavo: cancel Atlas pointer capture when Android cancels a finger drag.
            if let Ok(mut pinch) = PAVO_ATLAS_PINCH.lock() {
                *pinch = PavoAtlasPinch::default();
            }
            if crate::game::atlas_mod::screen_open() {
                crate::game::atlas_mod::with(|state| {
                    state.release(0);
                    state.pointer_buttons.clear();
                });
            }
"""
        aux_source = aux_source.replace(cancel_anchor, cancel_insert, 1)
        source = source[:aux_start] + aux_source + source[menu_start:]
        changed = True
    elif aux_source.count(cancel_marker) != 1:
        raise SystemExit("Atlas cancelled-touch marker occurs more than once.")

    release_marker = "Pavo: release Atlas-owned virtual keys even when they are configured as custom keys."
    if release_marker not in source:
        release_anchor = """    pub(super) fn android_menu_touch(
"""
        if source.count(release_anchor) != 1:
            raise SystemExit("Expected one Android menu-touch method to insert Atlas key release helper.")
        helper = """    // Pavo: release Atlas-owned virtual keys even when they are configured as custom keys.
    pub(super) fn android_release_atlas_touch_keys(&mut self) {
        if let Ok(mut pinch) = PAVO_ATLAS_PINCH.lock() {
            *pinch = PavoAtlasPinch::default();
        }
        self.pad.touch_ui.clear_modifiers();
        self.pad.touch_ui.cancel_relative();
        for right in self.pad.touch_ui.release_all_mouse() {
            let button = if right { MouseButton::Right } else { MouseButton::Left };
            if let Err(error) = self.android_custom_mouse(button, false) {
                log::warn!("Release Atlas virtual mouse: {error}");
            }
        }
        self.android_custom_events();
        for key in self.pad.touch_ui.release_keys() {
            // android_key_up deliberately ignores configured custom keys.
            // Atlas is modal, so remove its held key state explicitly.
            self.physical_keys.remove(&key);
            self.keys.remove(&key);
            self.debug_key(key, KeyAction::Release);
        }
        // Run Horizon's normal non-cancelling release pass as well. It clears
        // the touch UI's internal held-key bookkeeping without resetting the
        // touch HUD configuration or cancelling the player's active touch HUD.
        self.android_release_touch_keys(false);
    }

"""
        source = source.replace(release_anchor, helper + release_anchor, 1)
        changed = True
    elif source.count(release_marker) != 1:
        raise SystemExit("Atlas touch-key release marker occurs more than once.")


    pinch_static_marker = "Pavo: JourneyMap two-finger pinch state."
    if pinch_static_marker not in source:
        import_anchor = "use winit::event::{Touch, TouchPhase};\n"
        if source.count(import_anchor) != 1:
            raise SystemExit("Expected one winit Touch import for JourneyMap pinch support.")
        static_block = """// Pavo: JourneyMap two-finger pinch state.
#[derive(Default)]
struct PavoAtlasPinch {
    points: std::collections::HashMap<u64, [f32; 2]>,
    last_distance: Option<f32>,
    active: bool,
}
static PAVO_ATLAS_PINCH: std::sync::LazyLock<std::sync::Mutex<PavoAtlasPinch>> =
    std::sync::LazyLock::new(|| std::sync::Mutex::new(PavoAtlasPinch::default()));

"""
        source = source.replace(import_anchor, import_anchor + static_block, 1)
        changed = True
    elif source.count(pinch_static_marker) != 1:
        raise SystemExit("JourneyMap pinch state marker occurs more than once.")

    pinch_method_marker = "Pavo: apply two-finger pinch to the JourneyMap world map."
    if pinch_method_marker not in source:
        menu_anchor = "    pub(super) fn android_menu_touch(\n"
        if source.count(menu_anchor) != 1:
            raise SystemExit("Expected one Android menu-touch method for JourneyMap pinch support.")
        pinch_method = """    // Pavo: apply two-finger pinch to the JourneyMap world map.
    fn android_atlas_pinch(
        &mut self,
        touch: &Touch,
        events: &dyn super::event_loop::EventLoopCtl,
        id: WindowId,
    ) -> bool {
        let map_open = crate::game::atlas_mod::with(|state| {
            matches!(&state.mode, crate::game::atlas_mod::Mode::Map)
        });
        let mut gesture = PAVO_ATLAS_PINCH
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        if !map_open {
            *gesture = PavoAtlasPinch::default();
            return false;
        }
        let Some(gui) = self.gui_scale() else {
            return false;
        };
        let point = [
            touch.location.x as f32 / gui.scale,
            touch.location.y as f32 / gui.scale,
        ];
        let was_active = gesture.active;
        match touch.phase {
            TouchPhase::Started => {
                gesture.points.insert(touch.id, point);
                if gesture.points.len() >= 2 {
                    gesture.active = true;
                }
            }
            TouchPhase::Moved => {
                if gesture.points.contains_key(&touch.id) {
                    gesture.points.insert(touch.id, point);
                }
            }
            TouchPhase::Ended | TouchPhase::Cancelled => {
                gesture.points.remove(&touch.id);
            }
        }
        // When one finger lifts, immediately return control to the
        // remaining finger. Keeping the gesture latched until every finger
        // lifts makes one-finger panning appear broken after a pinch.
        if gesture.active && gesture.points.len() < 2 {
            gesture.active = false;
            gesture.last_distance = None;
        }
        let active = gesture.active;
        let just_started = !was_active && active;
        let pinch = if active && gesture.points.len() >= 2 {
            let mut points = gesture.points.values();
            let a = *points.next().expect("two touch points");
            let b = *points.next().expect("two touch points");
            let distance = (a[0] - b[0]).hypot(a[1] - b[1]).max(12.0);
            let midpoint = [(a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5];
            let steps = gesture.last_distance.and_then(|previous| {
                if distance >= previous * 1.45 {
                    Some(1.0_f32)
                } else if distance <= previous / 1.45 {
                    Some(-1.0_f32)
                } else {
                    None
                }
            });
            // Keep the same anchor until a full zoom notch is crossed. This
            // makes slow finger movement accumulate instead of zooming on
            // every tiny MotionEvent.
            if steps.is_some() || gesture.last_distance.is_none() {
                gesture.last_distance = Some(distance);
            }
            steps.map(|value| (value, midpoint))
        } else {
            gesture.last_distance = None;
            None
        };
        if gesture.points.is_empty() {
            *gesture = PavoAtlasPinch::default();
        }
        drop(gesture);

        if active {
            if just_started {
                // End the first finger's one-pointer drag and clear winit's
                // synthetic pointer capture before switching to a pinch.
                let _ = self.android_menu_mouse(events, id, false, false);
                self.pad.touch_ui.cancel();
                crate::game::atlas_mod::with(|state| {
                    let held: Vec<i32> = state.pointer_buttons.iter().copied().collect();
                    for button in held {
                        state.release(button);
                    }
                    state.pointer_buttons.clear();
                });
            }
            if let Some((steps, midpoint)) = pinch {
                crate::game::atlas_mod::with(|state| {
                    let size = state.screen_size;
                    state.map.zoom(f64::from(steps), midpoint, size);
                });
            }
        }
        active
    }

"""
        source = source.replace(menu_anchor, pinch_method + menu_anchor, 1)
        changed = True
    elif source.count(pinch_method_marker) != 1:
        raise SystemExit("JourneyMap pinch method marker occurs more than once.")

    call_marker = "Pavo: dispatch pinch before the single-pointer virtual mouse path."
    if call_marker not in source:
        call_anchor = """        let atlas_screen_open = crate::game::atlas_mod::screen_open();
        if self.pad.touch_ui.virtual_mouse && !atlas_screen_open {
"""
        if source.count(call_anchor) != 1:
            raise SystemExit("Expected one patched Android menu-touch virtual-mouse branch.")
        source = source.replace(
            call_anchor,
            """        let atlas_screen_open = crate::game::atlas_mod::screen_open();
        // Pavo: dispatch pinch before the single-pointer virtual mouse path.
        if self.android_atlas_pinch(t, events, id) {
            return;
        }
        if self.pad.touch_ui.virtual_mouse && !atlas_screen_open {
""",
            1,
        )
        changed = True
    elif source.count(call_marker) != 1:
        raise SystemExit("JourneyMap pinch dispatch marker occurs more than once.")

    return source, changed

def self_test() -> None:
    fixture = "before\n" + OUTER + ANCHOR + "after\n"
    patched, changed = patch_text(fixture)
    assert changed
    assert patched.count(MARKER) == 1
    assert patched.index(OUTER_REPLACEMENT) < patched.index(MARKER)
    assert patched.index(MARKER) < patched.index("self.pad_back()")
    assert "NamedKey::BrowserBack" in patched
    assert "NamedKey::Escape" in patched
    assert "screen_open()" in patched
    assert "Mode::Settings(_) => state.act(Action::SettingsBack, None)" in patched
    assert "Mode::Map => state.act(Action::Close, None)" in patched
    assert "self.android_release_atlas_touch_keys();" in patched
    assert "state.take_close()" in patched
    assert "self.screen = crate::game::Screen::Playing" in patched
    assert "self.capture(true)" in patched
    again, changed_again = patch_text(patched)
    assert not changed_again and again == patched

    touch_fixture = """            self.android_sync_pointer();
            // Draw the virtual mouse pointer
            if self.pad.touch_ui.virtual_mouse {
                horizon_client::touch_ui::draw_pointer(
                    &mut hud,
                );
            }
            if (in_menu || !self.ui.hide_gui) {
                self.pad.touch.draw();
            }
            if !self.settings.keypad.enabled && (in_menu || !self.ui.hide_gui) {
                draw_goy_hud();
            }
            let touch_controls_hidden = !crate::touch_visible()
                && self.pad.touch.hud_opacity_scale <= 0.01
                && self.pad.touch.editor.is_none();
            self.android_sync_pointer();
            if self.pad.touch.editor.is_none() {
                self.pad.touch_ui.goy_mode = self.pad.touch.settings.control_style
                    == ControlStyle::GoyControl;
                self.pad
                    .touch_ui
                    .draw(&mut hud, &self.gui.atlas, self.pad_in_menu());
                self.pad.touch_ui.draw_floating_menu(
                    &mut hud,
                    &self.gui.atlas,
                    &self.pad.touch.settings,
                );
            }
"""
    touch_patched, touch_changed = patch_touch_text(touch_fixture)
    assert touch_changed
    assert touch_patched.count("screen_open()") == 3
    assert "if self.pad.touch_ui.virtual_mouse && !atlas_screen_open" in touch_patched
    assert "if !atlas_screen_open && (in_menu || !self.ui.hide_gui)" in touch_patched
    assert "let touch_controls_hidden = crate::game::atlas_mod::screen_open()" in touch_patched
    assert "if !crate::game::atlas_mod::screen_open()" in touch_patched
    touch_again, touch_changed_again = patch_touch_text(touch_patched)
    assert not touch_changed_again and touch_again == touch_patched

    input_fixture = """use winit::event::{Touch, TouchPhase};
let touched = self
            .pad
            .touch_ui
            .action(batch.width, batch.height, point, self.pad_in_menu())
            .is_some();
            && let Some(action) = self
                .pad
                .touch_ui
                .action(b.width, b.height, p, self.pad_in_menu())
pub(super) fn android_poll_keyboard(&mut self) {
        self.android_custom_events();
    }
    pub(super) fn android_aux_touch(
        &mut self,
        t: &Touch,
    ) -> Result<bool> {
        if t.phase == TouchPhase::Cancelled {
            self.pad.touch_ui.cancel();
            self.android_release_touch_keys(true);
            return Ok(true);
        }
    }
    pub(super) fn android_menu_touch(
        &mut self,
        t: &Touch,
        events: &dyn super::event_loop::EventLoopCtl,
        id: WindowId,
    ) {
        self.android_sync_pointer();
        if self.pad.touch_ui.virtual_mouse {
        let direct = self.pad.touch_ui.direct_pointer(t.id, p, t.phase);
"""
    input_patched, input_changed = patch_input_text(input_fixture)
    assert input_changed
    assert input_patched.count("screen_open()") == 4
    assert ".filter(|_| !crate::game::atlas_mod::screen_open())" in input_patched
    assert "&& !crate::game::atlas_mod::screen_open()" in input_patched
    assert "crate::game::atlas_android_ime::poll(self);" in input_patched
    assert "android_release_atlas_touch_keys" in input_patched
    assert "self.android_release_touch_keys(false);" in input_patched
    assert "self.keys.remove(&key);" in input_patched
    assert "let atlas_screen_open = crate::game::atlas_mod::screen_open();" in input_patched
    assert "if self.pad.touch_ui.virtual_mouse && !atlas_screen_open" in input_patched
    assert "let direct = atlas_screen_open || self.pad.touch_ui.direct_pointer(t.id, p, t.phase);" in input_patched
    assert "shared frame drag path once" in input_patched
    assert "state.drag(0, delta, p);" not in input_patched
    assert "state.release(0);" in input_patched
    assert "state.pointer_buttons.clear();" in input_patched
    assert "*pinch = PavoAtlasPinch::default();" in input_patched
    assert "PAVO_ATLAS_PINCH" in input_patched
    assert "fn android_atlas_pinch" in input_patched
    assert "self.android_menu_mouse(events, id, false, false)" in input_patched
    assert "if self.android_atlas_pinch(t, events, id)" in input_patched
    assert "state.map.zoom(f64::from(steps), midpoint, size);" in input_patched
    assert "self.pad.touch_ui.cancel();" in input_patched
    assert "distance >= previous * 1.45" in input_patched
    assert "distance <= previous / 1.45" in input_patched
    assert "gesture.active && gesture.points.len() < 2" in input_patched
    assert "gesture.last_distance = None;" in input_patched
    input_again, input_changed_again = patch_input_text(input_patched)
    assert not input_changed_again and input_again == input_patched
    print("Android Atlas patch self-test: passed (Back, touch overlays, single-path map swipes, IME routing; idempotent).")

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
