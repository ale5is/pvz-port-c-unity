#!/usr/bin/env python3
"""Check the generated event-thread GLES2 Game backend adapter boundary."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_gles2_game_backend.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
egl = (root / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
backend = (root / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")
runtime_adapter = (root / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs").read_text(encoding="utf-8")
render_api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")

required = (
    (game, 'include!("android/gles2_game_backend.rs");', "Game backend include"),
    (game, "renderer.render_game_frame(\n                    &frame, &hud, &self.gui.atlas, self.settings.gamma,", "live Game settings dispatch"),
    (game, "self.settings.extras.fullbright", "live fullbright setting"),
    (game, "fn screen_size(&self) -> [u32; 2];", "backend screen-size method"),
    (game, "fn camera_frustum(", "shared CPU camera-frustum method"),
    (game, "fn display_changed(&mut self) -> bool;", "backend display-change method"),
    (game, "fn wants_water_plane(&self) -> bool;", "backend water-plane capability"),
    (game, "fn set_pass_timing(&mut self, on: bool);", "backend pass-timing method"),
    (game, "fn native_shadow(&self) -> bool;", "native shadow capability"),
    (game, "fn invalidate_menu_blur(&mut self);", "menu blur invalidation"),
    (game, "fn has_cached_menu_blur(&self, radius: f32) -> bool;", "menu blur cache query"),
    (game, "fn set_detailed_gpu_timing(&mut self, enabled: bool);", "detailed GPU timing control"),
    (game, "fn apply_ui_settings(", "backend UI settings hook"),
    (game, "Renderer::screen_size(self)", "WGPU screen-size adapter"),
    (game, "Renderer::display_changed(self)", "WGPU display-change adapter"),
    (game, "Renderer::wants_water_plane(self)", "WGPU water-plane adapter"),
    (game, "Renderer::set_pass_timing(self, on)", "WGPU pass-timing adapter"),
    (game, "Renderer::native_shadow(self)", "WGPU native-shadow adapter"),
    (game, "Renderer::invalidate_menu_blur(self)", "WGPU blur invalidation adapter"),
    (game, "Renderer::has_cached_menu_blur(self, radius)", "WGPU blur cache adapter"),
    (game, "Renderer::set_detailed_gpu_timing(self, enabled)", "WGPU detailed timing adapter"),
    (egl, 'include!("gles2_game_runtime_adapter.rs");', "Runtime adapter include"),
    (backend, "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>", "borrowed Frame implementation"),
    (backend, "drawn_sections: None,", "honest unsupported visibility metric"),
    (backend, "last_encode_ns: 0,", "honest unsupported GPU encode timing"),
    (backend, "fn display_changed(&mut self) -> bool", "native display-change implementation"),
    (backend, "fn wants_water_plane(&self) -> bool", "native water-plane capability"),
    (backend, "fn set_pass_timing(&mut self, _on: bool)", "native timing implementation"),
    (backend, "fn native_shadow(&self) -> bool", "native shadow capability"),
    (backend, "fn invalidate_menu_blur(&mut self)", "native menu blur invalidation"),
    (backend, "fn has_cached_menu_blur(&self, _radius: f32) -> bool", "native menu blur cache query"),
    (backend, "fn set_detailed_gpu_timing(&mut self, _enabled: bool)", "native detailed timing control"),
    (backend, "fn apply_ui_settings(", "native UI settings hook"),
    (backend, "pub(crate) fn initialize_world_assets(", "native world atlas initialization"),
    (backend, "&pack.render.pixels,", "live block atlas pixel handoff"),
    (backend, "pack.render.texture_layers", "live block atlas layer count"),
    (backend, "&INITIAL_LIGHTMAP,", "initial lightmap for pre-frame Runtime setup"),
    (backend, "32768.0,", "native terrain UV fixed-point scale"),
    (backend, "sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,", "retained block sprite animation metadata"),
    (backend, "sprite_animation_states: Vec<Option<horizon_client_render::sprites::FrameBlend>>", "committed block animation states"),
    (backend, "self.sprite_animations.clone_from(&pack.render.animations);", "loaded resource-pack animation handoff"),
    (backend, "self.runtime.active_animated_layers()", "active terrain/LOD animation filtering"),
    (backend, "animation.blend(tick)", "upstream sprite animation clock"),
    (backend, "animation.resized_pixels(blend.frame, sprite_size, sprite_size)", "native sprite frame resampling"),
    (backend, ".update_atlas_layer(generation, animation.layer, &pixels)", "owner-thread animated atlas upload"),
    (backend, "active_layers.binary_search(&animation.layer)", "resident-layer animation filtering"),
    (backend, "u32::from(*current) * (1000 - blend.millis)", "vanilla integer interpolation weight"),
    (backend, "u32::from(next) * blend.millis + 500) / 1000", "vanilla rounded sprite interpolation"),
    (backend, "if self.animated_textures {\n            self.animate_block_textures(frame.ticks)?;\n        }", "live animated-texture setting dispatch"),
    (backend, ".render_game_frame(\n                frame,\n                hud,\n                atlas,\n                gamma,\n                fullbright,\n                self.animated_textures,\n                framebuffer_size,", "native Game frame dispatch"),
    (runtime_adapter, "horizon_client_render::hud::HudBatch", "correct HUD batch type"),
    (runtime_adapter, "gamma: f32,", "live gamma argument"),
    (runtime_adapter, "fullbright: bool,", "live fullbright argument"),
    (runtime_adapter, "animated_textures: bool,", "live texture animation setting"),
    (runtime_adapter, "self.render_terrain_and_hud(", "Runtime frame transaction"),
    (runtime_adapter, "            gamma,", "lightmap gamma propagation"),
    (runtime_adapter, "            fullbright,", "lightmap fullbright propagation"),
    (runtime_adapter, "if animated_textures { frame.ticks } else { 0 }", "animated HUD texture setting propagation"),
    (render_api, "pub drawn_sections: Option<usize>,", "optional visibility metric"),
    (render_api, "pub last_encode_ns: u64,", "backend-neutral encode timing"),
)
missing = [label for source, marker, label in required if marker not in source]
if missing:
    raise SystemExit("GLES2 Game backend contract is incomplete: " + ", ".join(missing))

if "frame.gamma" in runtime_adapter or "frame.fullbright" in runtime_adapter:
    raise SystemExit("Runtime frame adapter reads gamma/fullbright from nonexistent Frame fields")
if "Send" in backend or "Sync" in backend:
    raise SystemExit("GLES2 Game backend must remain event-thread-owned without Send/Sync bounds")
if "Android GLES2 world startup is blocked" not in game:
    raise SystemExit("Loading::finish guard was removed before the complete Frame graph is ready")
if "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh>" not in backend:
    raise SystemExit("GLES2 wrapper does not forward native terrain operations")
if "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh>" not in backend:
    raise SystemExit("GLES2 wrapper does not forward native LOD operations")
for marker in (
    "pub(crate) fn active_animated_layers(&self) -> Vec<u32>",
    "section.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "tile.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "retiring_lods.values()",
    "sprite_layers: Vec<u16>",
    "fn section_recovery_size(solid: usize, translucent: usize, ranges: usize, sprite_layers: usize)",
    "fn lod_recovery_size(solid: usize, translucent: usize, sprite_layers: usize)",
    "mesh.sprite_layers.len()",
    "sprite_layers.try_reserve_exact(mesh.sprite_layers.len())",
):
    if marker not in egl:
        raise SystemExit("GLES2 Runtime does not retain active sprite animation layers: " + marker)
gfx = (root / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
if "pub fn camera_frustum_for_screen(" not in gfx:
    raise SystemExit("WGPU/GLES2 shared CPU camera-frustum helper is missing")

print("Android 5 GLES2 Game backend adapter contract: OK (handoff remains fail-closed)")
