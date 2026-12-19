from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import sys
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-trait-object.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-renderer-trait-") as temp:
        target = pathlib.Path(temp)
        files = (
            "crates/horizon-client/src/game.rs",
            "crates/horizon-client/src/game/control.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
        )
        for relative in files:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        # Recreate the pre-slice state from the generated source so this test
        # exercises first insertion as well as the second-pass idempotence.
        game_path = target / files[0]
        game = game_path.read_text(encoding="utf-8")
        trait_start = game.index("pub(crate) trait GameRendererBackend:")
        trait_methods_start = game.index("    fn set_flat_draws(", trait_start)
        trait_methods_end = game.index("    fn display_changed(", trait_methods_start)
        game = game[:trait_methods_start] + game[trait_methods_end:]
        wgpu_start = game.index("impl GameRendererBackend for Renderer {")
        wgpu_methods_start = game.index("    fn set_flat_draws(", wgpu_start)
        wgpu_methods_end = game.index("    fn display_changed(", wgpu_methods_start)
        game = game[:wgpu_methods_start] + game[wgpu_methods_end:]
        game_path.write_text(game, encoding="utf-8")

        backend_path = target / files[2]
        backend = backend_path.read_text(encoding="utf-8")
        native_start = backend.index("impl GameRendererBackend for Gles2GameBackend {")
        native_methods_start = backend.index("    fn set_flat_draws(", native_start)
        native_methods_end = backend.index("    fn display_changed(", native_methods_start)
        backend_path.write_text(
            backend[:native_methods_start] + backend[native_methods_end:],
            encoding="utf-8",
        )

        control_path = target / files[1]
        control = control_path.read_text(encoding="utf-8")
        control_start = control.index('            "section-draws" => {')
        control_end = control.index('            "sculk" =>', control_start)
        original_arms = """            "section-draws" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("flat") => r.set_flat_draws(true)?,
                    Some("indirect") => r.set_flat_draws(false)?,
                    Some(other) => return Err(format!("unknown section draw mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "flat": r.flat_draws() })))
            }
            "section-indirect" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    Some("on") => r.set_indirect_draws(true)?,
                    Some("off") => r.set_indirect_draws(false)?,
                    _ => return Err("section-indirect on|off".into()),
                }
                Ok(Some(json!({ "ok": true, "indirect": r.multi_draw })))
            }
            "sky-order" => {
                let on = match arg(1)? {
                    "early" => false,
                    "late" => true,
                    _ => return Err("sky-order early|late".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_late_sky(on)?;
                ok()
            }
            "settled-terrain" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("settled-terrain on|off".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_settled_terrain(on)?;
                ok()
            }
            "static-cutout" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("static-cutout on|off".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_static_cutout(on)?;
                ok()
            }
            "terrain-passes" => {
                let on = match arg(1)? {
                    "single" => false,
                    "split" => true,
                    _ => return Err("terrain-passes single|split".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_opaque_terrain(on)?;
                ok()
            }
            "section-cull" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => r.set_section_cull(true)?,
                    Some("off") => r.set_section_cull(false)?,
                    Some(other) => return Err(format!("unknown section cull mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "cull": r.section_cull() })))
            }
            "section-sides" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => r.set_section_sides(true),
                    Some("off") => r.set_section_sides(false),
                    Some(other) => return Err(format!("unknown section sides mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "sides": r.section_sides() })))
            }
"""
        control_path.write_text(control[:control_start] + original_arms + control[control_end:], encoding="utf-8")

        command = [sys.executable, str(PATCHER), str(target)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "Game renderer trait patcher rejected fixture: " + first.stdout + first.stderr)

        def hashes() -> dict[str, str]:
            return {
                str(path.relative_to(target)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(target.rglob("*")) if path.is_file()
            }

        first_hashes = hashes()
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "Game renderer trait patcher is not idempotent: " + second.stdout + second.stderr)
        require(first_hashes == hashes(), "Game renderer trait patcher changed generated files on its second pass")

        game = (target / files[0]).read_text(encoding="utf-8")
        control = (target / files[1]).read_text(encoding="utf-8")
        backend = (target / files[2]).read_text(encoding="utf-8")
        methods = (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
            "set_late_sky", "set_settled_terrain", "set_static_cutout",
            "set_opaque_terrain", "set_section_cull", "section_cull",
            "set_section_sides", "section_sides",
        )
        signatures = (
            "fn set_flat_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_indirect_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_late_sky(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_settled_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_static_cutout(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_opaque_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_section_cull(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_section_sides(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
        )
        trait_start = game.index("pub(crate) trait GameRendererBackend:")
        trait_end = game.index("\n}\n", trait_start)
        trait = game[trait_start:trait_end]
        wgpu_start = game.index("impl GameRendererBackend for Renderer {")
        wgpu_end = game.index("\n}\n", wgpu_start)
        wgpu = game[wgpu_start:wgpu_end]
        native_start = backend.index("impl GameRendererBackend for Gles2GameBackend {")
        native_end = backend.index("\n}\n", native_start)
        native = backend[native_start:native_end]

        for method in methods:
            require(trait.count(f"fn {method}(") == 1, "Trait method is missing or duplicated: " + method)
            require(wgpu.count(f"fn {method}(") == 1, "WGPU forwarding method is missing or duplicated: " + method)
            require(native.count(f"fn {method}(") == 1, "GLES2 rejection method is missing or duplicated: " + method)
            start = native.index(f"fn {method}(")
            end = native.index("\n    }", start)
            require("Err(horizon_render_api::RenderBackendError::new(" in native[start:end],
                    "GLES2 must explicitly reject unsupported control: " + method)
            require("Ok(" not in native[start:end],
                    "GLES2 must not report fake success or default state: " + method)
        require(all(signature in trait for signature in signatures),
                "The backend capability signatures must all return explicit fallible Results")

        require("renderer: Option<Renderer>" in game, "Game renderer ownership must remain concrete WGPU")
        require("renderer: Option<Box<dyn GameRendererBackend>>" not in game,
                "Debug-control migration must not change Game.renderer ownership")
        for method in methods:
            require(f"super::GameRendererBackend::{method}(" in control,
                    "Control socket does not dispatch through backend capability: " + method)
        require("r.multi_draw" not in control, "Control socket still reads WGPU multi_draw directly")

    print("Android 5 Game renderer debug-control patcher and idempotence: PASS")


if __name__ == "__main__":
    main()
