from __future__ import annotations

import pathlib
import hashlib
import subprocess
import sys
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-gles2-game-backend.py"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-gles2-game-backend-") as temp:
        target = pathlib.Path(temp)
        game = target / "crates/horizon-client/src/game.rs"
        egl = target / "crates/horizon-client/src/android/gles2_egl.rs"
        gfx = target / "crates/horizon-client-render/src/gfx.rs"
        backend = target / "crates/horizon-client/src/android/gles2_game_backend.rs"
        runtime_adapter = target / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs"
        game.parent.mkdir(parents=True)
        egl.parent.mkdir(parents=True)
        gfx.parent.mkdir(parents=True)
        backend.parent.mkdir(parents=True, exist_ok=True)
        game.write_text("""trait GameRendererBackend {
    fn screen_size(&self) -> [u32; 2];
    fn camera_frustum(&self);
    fn display_changed(&mut self) -> bool;
    fn wants_water_plane(&self) -> bool;
    fn set_pass_timing(&mut self, on: bool);
    fn native_shadow(&self) -> bool;
    fn invalidate_menu_blur(&mut self);
    fn has_cached_menu_blur(&self, radius: f32) -> bool;
    fn set_detailed_gpu_timing(&mut self, enabled: bool);
    fn apply_ui_settings(&mut self, settings: &Settings, path: &std::path::Path);
    fn render_game_frame(&mut self, _gamma: f32, _fullbright: bool, _size: [u32; 2]);
}
impl GameRendererBackend for Renderer {
    fn screen_size(&self) -> [u32; 2] { Renderer::screen_size(self) }
    fn display_changed(&mut self) -> bool { Renderer::display_changed(self) }
    fn wants_water_plane(&self) -> bool { Renderer::wants_water_plane(self) }
    fn set_pass_timing(&mut self, on: bool) { Renderer::set_pass_timing(self, on) }
    fn native_shadow(&self) -> bool { Renderer::native_shadow(self) }
    fn invalidate_menu_blur(&mut self) { Renderer::invalidate_menu_blur(self) }
    fn has_cached_menu_blur(&self, radius: f32) -> bool { Renderer::has_cached_menu_blur(self, radius) }
    fn set_detailed_gpu_timing(&mut self, enabled: bool) { Renderer::set_detailed_gpu_timing(self, enabled) }
}
let _ = (self.settings.gamma, self.settings.extras.fullbright,);
""", encoding="utf-8")
        egl.write_text("""impl Runtime {
    pub(crate) fn active_animated_layers(&self) -> Vec<u32> {
        let mut layers = Vec::new();
        for section in self.cached_sections.values() {
            layers.extend(section.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for tile in self.cached_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for (tile, _) in self.retiring_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        layers
    }
}
impl Drop for Runtime {
}
""", encoding="utf-8")
        gfx.write_text("/// Vanilla's `Projection`:\n", encoding="utf-8")
        backend.write_text("""impl<'frame> horizon_render_api::RenderBackend<Frame<'frame>> for Gles2GameBackend {}
impl GameRendererBackend for Gles2GameBackend {
    fn render_game_frame(&mut self) {}
}
""", encoding="utf-8")
        runtime_adapter.write_text("""pub(crate) fn render_game_frame(&mut self) {
    self.render_terrain_and_hud();
}
""", encoding="utf-8")

        command = [sys.executable, str(PATCHER), str(target)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "GLES2 Game backend patcher rejected fixture: " + first.stdout + first.stderr)
        def hashes() -> dict[str, str]:
            return {
                str(path.relative_to(target)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(target.rglob("*")) if path.is_file()
            }
        first_hashes = hashes()
        # The second pass must be byte-idempotent across every generated file.
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "GLES2 Game backend patcher is not idempotent: " + second.stdout + second.stderr)
        require(first_hashes == hashes(), "GLES2 Game backend patcher changed generated files on its second pass")

        game_text = game.read_text(encoding="utf-8")
        egl_text = egl.read_text(encoding="utf-8")
        require(game_text.count('include!("android/gles2_game_backend.rs");') == 1,
                "Game backend include was not installed exactly once")
        require(egl_text.count('include!("gles2_game_runtime_adapter.rs");') == 1,
                "Runtime helper include was not installed exactly once")

        backend = backend.read_text(encoding="utf-8")
        runtime = runtime_adapter.read_text(encoding="utf-8")
        for marker in (
            "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>",
            "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh>",
            "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh>",
            "impl GameRendererBackend for Gles2GameBackend",
            "fn window_generation(&self)",
            ".resume(generation, &self.window)",
            ".render_game_frame(\n                frame,\n                hud,\n                atlas,\n                gamma,\n                fullbright,\n                self.animated_textures,\n                framebuffer_size,",
            "pub(crate) fn initialize_world_assets(",
            "&pack.render.pixels,",
            "&INITIAL_LIGHTMAP,",
            "32768.0,",
            "sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,",
            "sprite_animation_states: Vec<Option<horizon_client_render::sprites::FrameBlend>>",
            "self.sprite_animations.clone_from(&pack.render.animations);",
            "self.runtime.active_animated_layers()",
            "animation.blend(tick)",
            "animation.resized_pixels(blend.frame, sprite_size, sprite_size)",
            ".update_atlas_layer(generation, animation.layer, &pixels)",
            "active_layers.binary_search(&animation.layer)",
            "u32::from(*current) * (1000 - blend.millis)",
            "u32::from(next) * blend.millis + 500) / 1000",
            "if self.animated_textures {\n            self.animate_block_textures(frame.ticks)?;\n        }",
            "drawn_sections: None,",
            "last_encode_ns: 0,",
        ):
            require(marker in backend, "GLES2 Game adapter template missing " + marker)
        for marker in (
            "pub(crate) fn is_suspended(&self)",
            "pub(crate) fn render_game_frame(",
            "prepare_frame_v1_template(",
            "gamma: f32,",
            "fullbright: bool,",
            "self.render_terrain_and_hud(",
        ):
            require(marker in runtime, "GLES2 Runtime adapter template missing " + marker)
        require("frame.gamma" not in runtime and "frame.fullbright" not in runtime,
                "Runtime adapter must use live Game settings, not nonexistent Frame fields")

    print("Android 5 GLES2 Game backend patcher fixture and idempotence: PASS")


if __name__ == "__main__":
    main()
