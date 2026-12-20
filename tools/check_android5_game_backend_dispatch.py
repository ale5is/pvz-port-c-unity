#!/usr/bin/env python3
"""Verify all Game frame submissions use the shared backend contract."""
import re
import sys
from pathlib import Path
if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_backend_dispatch.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
repo_root = Path(__file__).resolve().parents[1]
api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
native_build = (repo_root / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
for marker in ("pub trait RenderBackend<Frame>", "fn render_frame("):
    if marker not in api:
        raise SystemExit(f"FAIL: backend API missing {marker}")
for marker in ("pub struct RendererMetrics", "pub drawn_sections: Option<usize>,", "fn metrics(&self) -> RendererMetrics;"):
    if marker not in api:
        raise SystemExit(f"FAIL: backend metrics contract missing {marker}")
normal = "horizon_render_api::RenderBackend::render_frame(renderer, &frame)"
loading = "renderer.render_game_frame(\n                        &loading_frame(&hud), &hud, &self.gui.atlas,"
# One ordinary frame uses RenderBackend::render_frame; the live Game frame
# uses GameRendererBackend::render_game_frame so its HUD and atlas travel with it.
if game.count(normal) != 1:
    raise SystemExit(f"FAIL: expected 1 generic backend-dispatched normal frame, got {game.count(normal)}")
if game.count(loading) != 5:
    raise SystemExit(f"FAIL: expected 5 GameRendererBackend loading frames with HUD, got {game.count(loading)}")
framebuffer_args = (
    game.count("self.settings.extras.fullbright, renderer.screen_size(),")
    + game.count("self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),")
)
if framebuffer_args != 6:
    raise SystemExit(
        "FAIL: five loading frames and one live Game frame must pass physical framebuffer dimensions "
        f"through the backend screen-size capability; got {framebuffer_args}"
    )
screenshot = "horizon_render_api::RenderBackend::request_screenshot("
if game.count(screenshot) != 1 or "renderer.request_screenshot(" in game:
    raise SystemExit("FAIL: Game screenshot request does not use the backend-neutral API")
if game.count("renderer.render_game_frame(\n                    &frame, &hud, &self.gui.atlas, self.settings.gamma,") != 1 or "self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer)," not in game:
    raise SystemExit("FAIL: live Game frame and HUD are not submitted exactly once through the backend handle")
for stale in ("renderer.render(&frame)", "renderer.render(&loading_frame(&hud))"):
    if stale in game:
        raise SystemExit(f"FAIL: concrete Game frame submission remains: {stale}")
owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game)
if not owner or "renderer: Option<Box<dyn GameRendererBackend>>" not in owner.group(2) or "renderer: Option<Renderer>" in owner.group(2):
    raise SystemExit("FAIL: Game must own the boxed WGPU/GLES2 backend")
guard_at = game.find("Game still lacks the complete native Frame pass graph")
runtime_take_at = game.find("self.gles2.take()")
if ("let renderer: Box<dyn GameRendererBackend>" not in game or runtime_take_at < 0
        or "game.renderer = Some(renderer);" not in game or guard_at < 0 or guard_at > runtime_take_at):
    raise SystemExit("FAIL: staged Loading Runtime transfer must remain behind the fail-closed Frame-graph guard")
loading_owner = re.search(r"(?ms)(^struct Loading \{\n)(.*?)(^\})", game)
if not loading_owner or "renderer: Option<Renderer>" not in loading_owner.group(2):
    raise SystemExit("FAIL: Loading must retain its concrete WGPU fallback until event-thread handoff")
pack_guard = "shader_pack_inputs_unsupported(&frame.pack)"
if "fn shader_pack_inputs_unsupported(pack: &horizon_client_render::frame::PackInputs) -> bool" not in native_build or pack_guard not in native_build:
    raise SystemExit("FAIL: native GLES2 must expose and use the pure Frame v1 field-57 fail-closed predicate")
if "fn shader_pack_inputs_fail_closed_before_frame_clear()" not in native_build:
    raise SystemExit("FAIL: native GLES2 field-57 pre-clear regression is missing")
render_start = native_build.rfind("pub(crate) fn render_terrain_and_hud(")
guard_at = native_build.find(pack_guard, render_start)
begin_frame_at = native_build.find("self.begin_frame(generation, frame_clear)?;", guard_at)
if render_start < 0 or guard_at < render_start or begin_frame_at < 0 or guard_at > begin_frame_at:
    raise SystemExit("FAIL: field-57 shader-pack rejection must precede GLES2 framebuffer clear")
print("PASS: both ordinary frames use RenderBackend and all 5 Game loading frames carry their HUD through GameRendererBackend.")
print("PASS: Game owns a boxed backend; Loading keeps native Runtime transfer fail-closed while frame submissions use the shared backend contract.")
print("PASS: active shader-pack field-57 inputs are rejected before the native GLES2 framebuffer clear.")
print("LIMITATION: complete Horizon Frame graph coverage and Android device validation remain separate requirements.")
