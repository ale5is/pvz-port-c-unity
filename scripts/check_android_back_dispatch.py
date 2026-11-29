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


def main():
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
