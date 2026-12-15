#!/usr/bin/env python3
"""Verify the staged backend contract and concrete WGPU owner without weakening the GLES2 gate."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_renderer_object.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
options = (root / "crates/horizon-client/src/game/options.rs").read_text(encoding="utf-8")
render_api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")

game_start = game.find("struct Game<'a> {")
game_end = game.find("\n}", game_start)
loading_start = game.find("struct Loading {")
loading_end = game.find("\n}", loading_start)
if min(game_start, game_end, loading_start, loading_end) < 0:
    raise SystemExit("FAIL: cannot isolate Game and Loading owners")
game_owner = game[game_start:game_end]
loading_owner = game[loading_start:loading_end]
game_impl_start = game.find("impl ApplicationHandler for Game<'_>")
game_impl_end = game.find("\nstruct Loading {", game_impl_start + 1)
game_impl = game[game_impl_start:game_impl_end] if game_impl_start >= 0 and game_impl_end > game_impl_start else ""

wgpu_impl_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_impl_end = game.find("\n}", wgpu_impl_start)
wgpu_impl = game[wgpu_impl_start:wgpu_impl_end] if wgpu_impl_start >= 0 and wgpu_impl_end > wgpu_impl_start else ""
backend_trait_start = game.find("trait GameRendererBackend:")
backend_trait_end = game.find("\n}\n", backend_trait_start)
backend_trait = game[backend_trait_start:backend_trait_end] if backend_trait_start >= 0 and backend_trait_end > backend_trait_start else ""

required = {
    "Game owns the object-safe event-thread backend slot": "renderer: Option<Box<dyn GameRendererBackend + 'a>>" in game_owner and "renderer: Option<Renderer>" not in game_owner,
    "Loading keeps its separate concrete WGPU fallback": "renderer: Option<Renderer>" in loading_owner,
    "Loading retains the native GLES2 Runtime until world handoff": "gles2: Option<super::gles2_egl::Runtime>" in loading_owner,
    "The Game backend interface includes section clearing": "fn clear_sections(" in game,
    "The Game backend composes the event-thread NativeGameRenderBackend contract": "horizon_render_api::NativeGameRenderBackend<" in game,
    "apply_ui_settings remains a required backend operation": "hdr_marker: &std::path::Path,\n    );" in backend_trait,
    "WGPU implements the section/layout operation": "Renderer::clear_sections(self, layout);" in game,
    "Game backend exposes visible block entities with an object-safe iterator": "fn visible_block_entities(" in backend_trait and "Renderer::visible_block_entities(self, fade_seconds)" in wgpu_impl,
    "Game backend stream defaults dispatch through native generation-aware traits": "NativeTerrainStreamBackend::upload_native_section(" in backend_trait and "NativeLodStreamBackend::queue_native_lod(" in backend_trait and "TerrainStreamBackend::upload_section(self" not in backend_trait and "LodStreamBackend::queue_lods(self" not in backend_trait,
    "WGPU implements the settings operation": "fn apply_ui_settings(" in wgpu_impl and "self.set_hdr(" in wgpu_impl,
    "WGPU applies live gamma/fullbright on every Game frame": "self.gamma = gamma;" in wgpu_impl and "self.fullbright = fullbright;" in wgpu_impl,
    "WGPU Game frame delegates through the neutral RenderBackend frame adapter": "horizon_render_api::RenderBackend::render_frame(self, frame)" in wgpu_impl,
    "HDR calibration uses a backend-neutral value tuple": "fn set_hdr_calibration(" in backend_trait and "_calibration: Option<(u32, f32, f32)>" in backend_trait,
    "Options applies renderer settings through GameRendererBackend": "renderer.apply_ui_settings(s, &hdr_marker);" in options,
    "Options uses backend framebuffer size instead of WGPU config": "r.config.width" not in options and "r.config.height" not in options and options.count("renderer.screen_size()") == 5,
    "Options routes HDR calibration through the backend-neutral contract": "r.set_hdr_calibration(" in options and "(step.number(), nits, band)" in options and "horizon_client::gfx::HdrCalibration" not in options and "fn set_hdr_calibration(" in game,
    "The Game ApplicationHandler installs its WGPU fallback through one boxed backend owner": game_impl.count("self.renderer = Some(Box::new(r));") == 1 and "self.renderer = Some(r);" not in game_impl,
    "The native handoff guard remains before any state consumption": "Game still lacks the complete native Frame pass graph and event-thread backend handoff" in game,
    "Loading handoff boxes the WGPU fallback at the backend boundary": "game.renderer = Some(Box::new(renderer));" in game and "game.renderer = Some(renderer);" not in game,
    "All three world/dimension clears use the dereferenced backend contract and propagate failures": game.count("GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())") == 3 and game.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") == 3,
    "No direct concrete section clear remains": "r.clear_sections(self.world.layout())" not in game,
}
for label, passed in required.items():
    print(("PASS: " if passed else "FAIL: ") + label)
failed = [label for label, passed in required.items() if not passed]

for method in (
    "configure_hud", "screen_size", "display_changed", "wants_water_plane",
    "set_pass_timing", "native_shadow", "invalidate_menu_blur",
    "has_cached_menu_blur", "set_detailed_gpu_timing", "apply_ui_settings",
    "set_hdr_calibration", "render_game_frame", "clear_sections",
    "visible_block_entities",
):
    if f"fn {method}(" not in wgpu_impl:
        failed.append("WGPU GameRendererBackend implementation is missing " + method)
        print("FAIL: WGPU GameRendererBackend implementation is missing " + method)

if "fn lod_distance_capped(&self, distance: u32) -> u32" not in render_api:
    failed.append("Base RenderBackend contract is missing the inherited LOD distance policy")
    print("FAIL: Base RenderBackend contract is missing the inherited LOD distance policy")
if "fn lod_distance_capped(&self, distance: u32) -> u32;" in backend_trait:
    failed.append("GameRendererBackend must not redeclare the inherited RenderBackend LOD method")
    print("FAIL: GameRendererBackend must not redeclare the inherited RenderBackend LOD method")

# Loading remains concrete, but Game itself owns only the object-safe backend;
# this is what allows a future !Send GLES2 Runtime to remain on the EGL thread.
if "renderer: Option<Renderer>" in game_owner or "renderer: Option<Box<dyn GameRendererBackend + 'a>>" not in game_owner:
    failed.append("Game renderer owner is not the object-safe event-thread backend slot")
    print("FAIL: Game renderer owner is not the object-safe event-thread backend slot")
else:
    print("PASS: Game renderer owner is object-safe and has no concrete WGPU renderer field")

renderer_for_start = game.find("fn renderer_for(")
renderer_for_end = game.find("\n    fn apply_settings(", renderer_for_start)
renderer_for = game[renderer_for_start:renderer_for_end] if renderer_for_start >= 0 and renderer_for_end > renderer_for_start else ""
if "self.renderer.as_ref()" in renderer_for or "            None,\n            None,\n            rendering_api(&self.settings)," not in renderer_for:
    failed.append("Game::renderer_for still reaches through the object slot for a concrete WGPU previous renderer")
    print("FAIL: Game::renderer_for still reaches through the object slot for a concrete WGPU previous renderer")
else:
    print("PASS: Game::renderer_for creates a backend only when no current owner exists; it does not downcast to WGPU")

options_settings_start = options.find("pub(super) fn apply_ui_settings(&mut self)")
options_settings_end = options.find("\n    }", options_settings_start)
options_settings = options[options_settings_start:options_settings_end] if options_settings_start >= 0 and options_settings_end > options_settings_start else ""
for stale in (
    "r.gamma", "r.fullbright", "r.improved_transparency", "r.set_present_mode(",
    "r.animated_textures", "r.screenshot_quality", "r.set_mipmap_levels(",
    "r.set_texture_filtering(", "r.set_world_post(", "r.set_hdr(",
):
    if stale in options_settings:
        failed.append("Game::apply_ui_settings still accesses concrete WGPU state: " + stale)
        print("FAIL: Game::apply_ui_settings still accesses concrete WGPU state: " + stale)
        break
else:
    if "renderer.apply_ui_settings(s, &hdr_marker);" not in options_settings:
        failed.append("Game::apply_ui_settings does not delegate to GameRendererBackend")
        print("FAIL: Game::apply_ui_settings does not delegate to GameRendererBackend")
    else:
        print("PASS: Game::apply_ui_settings delegates all renderer configuration through GameRendererBackend")

finish_start = game.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game.find("\nenum App {", finish_start)
finish = game[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
guard = finish.find("Game still lacks the complete native Frame pass graph and event-thread backend handoff")
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(Box::new(renderer));")
if guard < 0 or consume < 0 or handoff < 0 or guard > consume or guard > handoff:
    failed.append("Loading::finish no longer blocks before consuming state or handing off the incomplete GLES2 backend")
    print("FAIL: Loading::finish must remain fail-closed before consuming state and handoff")
else:
    print("PASS: Loading::finish still blocks the incomplete GLES2 Game handoff")

if failed:
    raise SystemExit("Game renderer object boundary is incomplete: " + "; ".join(failed))
print("PASS: backend contract and WGPU adapter are installed; Game remains fail-closed and is not yet a playable GLES2 renderer.")
