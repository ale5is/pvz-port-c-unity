#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build_android_port.py"
SPEC = importlib.util.spec_from_file_location("build_android_port", BUILDER)
if SPEC is None or SPEC.loader is None:
    raise SystemExit("Cannot load Android build patcher.")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

SOURCE = """        if matches!(&event,WindowEvent::KeyboardInput {event,..} if event.state==ElementState::Pressed && event.logical_key==winit::keyboard::Key::Named(winit::keyboard::NamedKey::BrowserBack))
        {
            if crate::platform::active() {
                crate::platform::hide();
                return;
            }
            if self.pad.touch.editor.is_some() {
                return;
            }
            self.pad.touch.clear();
            crate::platform::hide();
            if let Err(e) = self.pad_back() {
                log::warn!("Android Back: {e}");
            }
            return;
        }
"""


def check_atlas_state_handler():
    atlas = (ROOT / "mod/atlas.rs").read_text(encoding="utf-8")
    required = [
        "pub fn android_back(&mut self) -> bool",
        "self.close();",
        "pub(crate) fn android_back_api80(game: &mut crate::game::Game<'_>) -> bool",
        "m::with(|state| state.android_back())",
        '"key.keyboard.escape" => self.close_to_pause_menu(),',
        "fn android_back_closes_atlas_to_gameplay_without_opening_pause_menu()",
    ]
    missing = [item for item in required if item not in atlas]
    if missing:
        raise SystemExit("Atlas Android Back state handler is incomplete: " + ", ".join(missing))


def main():
    check_atlas_state_handler()
    with tempfile.TemporaryDirectory(prefix="pavo-android-back-") as tmp:
        stage = Path(tmp)
        game = stage / "crates/horizon-client/src/game.rs"
        game.parent.mkdir(parents=True)
        game.write_text(SOURCE, encoding="utf-8")

        MODULE.patch_android_back_dispatch(stage)
        patched = game.read_text(encoding="utf-8")
        expected = """            if crate::game::atlas_mod::bridge::android_back_api80(self) {
                return;
            }
            if let Err(e) = self.pad_back() {"""
        if patched.count(expected) != 1:
            raise SystemExit("Atlas Android Back dispatch was not inserted before pad_back.")

        MODULE.patch_android_back_dispatch(stage)
        if game.read_text(encoding="utf-8") != patched:
            raise SystemExit("Android Back patch is not idempotent.")

    print("Android Back dispatch regression check: PASS")


if __name__ == "__main__":
    main()
