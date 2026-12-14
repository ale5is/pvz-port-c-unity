#!/usr/bin/env python3
"""Install the event-thread-owned GLES2 Game backend adapter."""
from __future__ import annotations

import pathlib
import sys


HERE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
if ROOT is None or not ROOT.is_dir():
    raise SystemExit("usage: renderer-gles2-game-backend.py <patched-horizon-078-root>")


def once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one insertion anchor, found {count}")
    return source.replace(old, new, 1)


def install_template(
    source: pathlib.Path,
    target: pathlib.Path,
    legacy_markers: tuple[str, ...],
) -> None:
    content = source.read_text(encoding="utf-8")
    if target.exists():
        existing = target.read_text(encoding="utf-8")
        if existing == content:
            return
        if not all(marker in existing for marker in legacy_markers):
            raise SystemExit(f"refusing to overwrite an unrecognized adapter file: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


game = ROOT / "crates/horizon-client/src/game.rs"
egl = ROOT / "crates/horizon-client/src/android/gles2_egl.rs"
gfx = ROOT / "crates/horizon-client-render/src/gfx.rs"
if not game.is_file() or not egl.is_file() or not gfx.is_file():
    raise SystemExit("Game/Runtime sources are missing; run renderer-game-object.py and GLES2 native build first")

install_template(
    HERE / "game/gles2_game_backend.rs",
    ROOT / "crates/horizon-client/src/android/gles2_game_backend.rs",
    (
        "impl<'frame> horizon_render_api::RenderBackend<",
        "impl GameRendererBackend for Gles2GameBackend {",
        "fn render_game_frame(",
    ),
)
install_template(
    HERE / "game/gles2_game_runtime_adapter.rs",
    ROOT / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs",
    (
        "pub(crate) fn render_game_frame(",
        "self.render_terrain_and_hud(",
    ),
)

game_source = game.read_text(encoding="utf-8")
required_game_contract = (
    "fn screen_size(&self) -> [u32; 2];",
    "fn camera_frustum(",
    "fn display_changed(&mut self) -> bool;",
    "fn wants_water_plane(&self) -> bool;",
    "fn set_pass_timing(&mut self, on: bool);",
    "fn native_shadow(&self) -> bool;",
    "fn invalidate_menu_blur(&mut self);",
    "fn has_cached_menu_blur(&self, radius: f32) -> bool;",
    "fn set_detailed_gpu_timing(&mut self, enabled: bool);",
    "fn apply_ui_settings(",
    "_gamma: f32,",
    "_fullbright: bool,",
    "self.settings.gamma,",
    "self.settings.extras.fullbright,",
    "Renderer::screen_size(self)",
    "Renderer::display_changed(self)",
    "Renderer::wants_water_plane(self)",
    "Renderer::set_pass_timing(self, on)",
    "Renderer::native_shadow(self)",
    "Renderer::invalidate_menu_blur(self)",
    "Renderer::has_cached_menu_blur(self, radius)",
    "Renderer::set_detailed_gpu_timing(self, enabled)",
)
missing_game = [marker for marker in required_game_contract if marker not in game_source]
if missing_game:
    raise SystemExit("GameRendererBackend does not expose the complete native call surface: " + ", ".join(missing_game))
game_source = once(
    game_source,
    "impl GameRendererBackend for Renderer {",
    'include!("android/gles2_game_backend.rs");\n\nimpl GameRendererBackend for Renderer {',
    "GameRendererBackend implementation insertion",
)
game.write_text(game_source, encoding="utf-8")

egl_source = egl.read_text(encoding="utf-8")
for marker in (
    "pub(crate) fn active_animated_layers(&self) -> Vec<u32>",
    "section.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "tile.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "retiring_lods.values()",
):
    if marker not in egl_source:
        raise SystemExit("GLES2 Runtime sprite-animation residency support is missing " + marker)
egl_source = once(
    egl_source,
    "impl Drop for Runtime {",
    'include!("gles2_game_runtime_adapter.rs");\n\nimpl Drop for Runtime {',
    "Runtime adapter insertion",
)
egl.write_text(egl_source, encoding="utf-8")

gfx_source = gfx.read_text(encoding="utf-8")
frustum_helper = """/// Backend-neutral CPU frustum shared by WGPU and native GLES2 Game culling.
pub fn camera_frustum_for_screen(
    fov_degrees: f32,
    yaw: f32,
    pitch: f32,
    bob: glam::Mat4,
    depth_far: f32,
    aspect: f32,
) -> Frustum {
    let view = View::screen(yaw, pitch, fov_degrees, aspect, depth_far);
    let views = ViewSet::single(view);
    Frustum { planes: frustum(views.cull().view_proj(bob)) }
}

"""
gfx_source = once(
    gfx_source,
    "/// Vanilla's `Projection`:",
    frustum_helper + "/// Vanilla's `Projection`:",
    "backend-neutral camera frustum helper",
)
gfx.write_text(gfx_source, encoding="utf-8")

backend_source = (ROOT / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")
runtime_adapter = (ROOT / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs").read_text(encoding="utf-8")
for marker in (
    "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>",
    "drawn_sections: None,",
    "last_encode_ns: 0,",
    "last_size: [u32; 2],",
    "fn screen_size(&self) -> [u32; 2]",
    "fn display_changed(&mut self) -> bool",
    "fn wants_water_plane(&self) -> bool",
    "fn set_pass_timing(&mut self, _on: bool)",
    "fn native_shadow(&self) -> bool",
    "fn invalidate_menu_blur(&mut self)",
    "fn has_cached_menu_blur(&self, _radius: f32) -> bool",
    "fn set_detailed_gpu_timing(&mut self, _enabled: bool)",
    "fn apply_ui_settings(",
    "self.animated_textures,",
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
    "gamma: f32,",
    "fullbright: bool,",
    "animated_textures: bool,",
):
    if marker not in backend_source:
        raise SystemExit("GLES2 Game backend template is missing " + marker)
if "pub fn camera_frustum_for_screen(" not in gfx_source:
    raise SystemExit("Shared CPU camera-frustum helper was not installed")
for marker in (
    "horizon_client_render::hud::HudBatch",
    "horizon_client_render::hud::HudAtlas",
    "gamma: f32,",
    "fullbright: bool,",
    "            gamma,",
    "            fullbright,",
):
    if marker not in runtime_adapter:
        raise SystemExit("GLES2 Runtime frame adapter is missing " + marker)
if "frame.gamma" in runtime_adapter or "frame.fullbright" in runtime_adapter:
    raise SystemExit("GLES2 Runtime frame adapter must use live Game settings, not nonexistent Frame fields")

print("Installed event-thread GLES2 RenderBackend/GameRendererBackend adapter; Loading::finish remains guarded.")
