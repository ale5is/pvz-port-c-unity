#!/usr/bin/env python3
"""Verify the boxed Game backend, fail-closed GLES2 handoff and WGPU-only split contract."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_renderer_object.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
gles2_backend = (root / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")
options = (root / "crates/horizon-client/src/game/options.rs").read_text(encoding="utf-8")
remote = (root / "crates/horizon-client/src/game/remote.rs").read_text(encoding="utf-8")
chat = (root / "crates/horizon-client/src/game/chat.rs").read_text(encoding="utf-8")
control = (root / "crates/horizon-client/src/game/control.rs").read_text(encoding="utf-8")
shader_packs = (root / "crates/horizon-client/src/game/shader_packs.rs").read_text(encoding="utf-8")
native_shaders = (root / "crates/horizon-client/src/game/native_shaders.rs").read_text(encoding="utf-8")
native_hooks = (root / "crates/horizon-client/src/game/native_hooks.rs").read_text(encoding="utf-8")
saving = (root / "crates/horizon-client/src/game/saving.rs").read_text(encoding="utf-8")
block_entity_anims = (root / "crates/horizon-client/src/game/block_entity_anims.rs").read_text(encoding="utf-8")
render_tick = (root / "crates/horizon-client/src/game/render_tick.rs").read_text(encoding="utf-8")
render_api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")
split = (root / "crates/horizon-client/src/game/split.rs").read_text(encoding="utf-8")
split_windows = (root / "crates/horizon-client/src/game/split/windows.rs").read_text(encoding="utf-8")
split_players = (root / "crates/horizon-client/src/game/split/players.rs").read_text(encoding="utf-8")
packs = (root / "crates/horizon-client/src/game/packs.rs").read_text(encoding="utf-8")
split_backend = (root / "crates/horizon-client/src/game/split_backend.rs").read_text(encoding="utf-8")
gfx = (root / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
compositor = (root / "crates/horizon-client-render/src/gfx/compositor.rs").read_text(encoding="utf-8")

game_start = game.find("struct Game<'a> {")
game_end = game.find("\n}", game_start)
loading_start = game.find("struct Loading {")
loading_end = game.find("\n}", loading_start)
if min(game_start, game_end, loading_start, loading_end) < 0:
    raise SystemExit("FAIL: cannot isolate Game and Loading owners")
game_owner = game[game_start:game_end]
loading_owner = game[loading_start:loading_end]
game_impl_start = game.find("impl ApplicationHandler for Game<'_>")
game_impl_end = game.find("\nimpl ApplicationHandler for ", game_impl_start + 1)
game_impl = game[game_impl_start:game_impl_end] if game_impl_start >= 0 and game_impl_end > game_impl_start else ""

wgpu_impl_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_impl_end = game.find("\n}", wgpu_impl_start)
wgpu_impl = game[wgpu_impl_start:wgpu_impl_end] if wgpu_impl_start >= 0 and wgpu_impl_end > wgpu_impl_start else ""
factory_start = game.find("pub(super) fn build_game_renderer(")
factory_end = game.find("/// The loading screen's renderer:", factory_start)
game_factory = game[factory_start:factory_end] if factory_start >= 0 and factory_end > factory_start else ""
backend_trait_start = game.find("trait GameRendererBackend:")
backend_trait_end = game.find("\n}\n", backend_trait_start)
backend_trait = game[backend_trait_start:backend_trait_end] if backend_trait_start >= 0 and backend_trait_end > backend_trait_start else ""
control_status_start = control.find("fn control_status(&self) -> Value {")
control_status_end = control.find("\n    fn ", control_status_start + 1)
control_status = control[control_status_start:control_status_end] if control_status_start >= 0 and control_status_end > control_status_start else ""
shader_inputs_start = shader_packs.find("pub(super) fn shader_pack_inputs(")
shader_inputs_end = shader_packs.find("\n    }", shader_inputs_start)
shader_inputs = shader_packs[shader_inputs_start:shader_inputs_end] if shader_inputs_start >= 0 and shader_inputs_end > shader_inputs_start else ""
unsupported_start = shader_inputs.find("if !picked.is_empty()")
unsupported_end = shader_inputs.find("return PackInputs::default();", unsupported_start)
unsupported_guard = shader_inputs[unsupported_start:unsupported_end + len("return PackInputs::default();")] if unsupported_start >= 0 and unsupported_end >= 0 else ""
prepared_start = shader_packs.find("fn apply_prepared_shader_pack(")
prepared_end = shader_packs.find("\n    }", prepared_start)
prepared_shader_pack = shader_packs[prepared_start:prepared_end] if prepared_start >= 0 and prepared_end > prepared_start else ""
native_tick_start = native_shaders.find("pub(super) fn tick_native_shader_pack(")
native_tick_end = native_shaders.find("\n    }", native_tick_start)
native_shader_tick = native_shaders[native_tick_start:native_tick_end] if native_tick_start >= 0 and native_tick_end > native_tick_start else ""

required = {
    "Game owns the boxed polymorphic renderer backend": "renderer: Option<Box<dyn GameRendererBackend>>" in game_owner and "renderer: Option<Renderer>," not in game_owner,
    "The backend contract exposes mutable polymorphic recreation with PreparedTextures": "fn recreate(\n        &mut self,\n        window: Arc<Window>," in backend_trait and "prepared: Option<horizon_client_render::gfx::PreparedTextures>" in backend_trait and "fn recreate(\n        &mut self,\n        window: Arc<Window>," in wgpu_impl and "fn recreate(\n        &mut self,\n        window: Arc<Window>," in gles2_backend,
    "Trait and WGPU adapter each define exactly one recreation method": backend_trait.count("fn recreate(") == 1 and wgpu_impl.count("fn recreate(") == 1,
    "WGPU recreation preserves its previous background context and prepared textures": "fn recreate(\n        &mut self,\n        window: Arc<Window>," in wgpu_impl and "Some(self), prepared, api" in wgpu_impl,
    "WGPU refuses GLES2 recreation until the native Frame graph is complete": "Android GLES2 Game recreation remains disabled until the complete native Frame graph is implemented" in wgpu_impl,
    "GLES2 recreation suspends the previous Runtime, restores it on failure, and reuploads HUD": "self.runtime.suspend(generation)" in gles2_backend and "super::gles2_egl::Runtime::new(&window)" in gles2_backend and "self.runtime.resume(generation, &self.window)" in gles2_backend and "GameRendererBackend::configure_hud(self, &gui.atlas)" in gles2_backend,
    "Loading keeps its separate concrete WGPU fallback": "renderer: Option<Renderer>" in loading_owner,
    "Loading retains the native GLES2 Runtime until world handoff": "gles2: Option<super::gles2_egl::Runtime>" in loading_owner,
    "GameRendererBackend exposes the object-safe split contract": "+ GameSplitBackend" in backend_trait and "mod split_backend;" in game,
    "The split backend exposes opaque frame and compositor handles": "pub(crate) struct GameSplitFrame" in split_backend and "pub(crate) struct GameSplitCompositor" in split_backend,
    "The split backend separates one-shot device idle from frame pacing": "fn split_wait_idle(&mut self)" in split_backend and "fn split_wait_in_flight(&mut self)" in split_backend and "Renderer::wait_idle(self);" in split_backend,
    "GLES2 explicitly inherits unsupported split-screen defaults": "impl GameSplitBackend for Gles2GameBackend {}" in gles2_backend,
    "GLES2 live resource-pack reload remains disabled": "fn resource_pack_reload_supported(&self) -> bool" in gles2_backend and "false" in gles2_backend[gles2_backend.find("fn resource_pack_reload_supported"):gles2_backend.find("fn recreate(")],
    "WGPU live resource-pack reload remains enabled": "fn resource_pack_reload_supported(&self) -> bool" in wgpu_impl and "true" in wgpu_impl[wgpu_impl.find("fn resource_pack_reload_supported"):wgpu_impl.find("fn recreate(")],
    "The Game backend interface includes section clearing": "fn clear_sections(" in game,
    "The Game backend interface exposes sprite-layout compatibility": "fn matches_sprite_layout(&self, layers: u32) -> bool;" in backend_trait,
    "The Game backend interface accepts CPU-owned world assets": "fn set_world_assets(" in backend_trait and "prepared: Option<horizon_client_render::gfx::PreparedTextures>" in backend_trait,
    "The Game backend exposes generation-aware cave occlusion": "fn update_occlusion(" in backend_trait and "NativeTerrainStreamBackend::update_native_occlusion(" in backend_trait,
    "The Game backend composes the event-thread NativeGameRenderBackend contract": "horizon_render_api::NativeGameRenderBackend<" in game,
    "apply_ui_settings remains a required backend operation": "hdr_marker: &std::path::Path,\n    );" in backend_trait,
    "WGPU implements the section/layout operation": "Renderer::clear_sections(self, layout);" in game,
    "Game backend exposes visible block entities with an object-safe iterator": "fn visible_block_entities(" in backend_trait and "Renderer::visible_block_entities(self, fade_seconds)" in wgpu_impl,
    "Game backend exposes a revision for all resident block entities": "fn block_entity_revision(&self) -> u64;" in backend_trait and "Renderer::block_entity_revision(self)" in wgpu_impl,
    "Game backend visits all resident block entities without fade filtering or allocation": "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));" in backend_trait and "for (pos, state) in Renderer::block_entities(self)" in wgpu_impl,
    "Animated block entities use the backend revision and preserve sorted residency refresh": "super::GameRendererBackend::block_entity_revision(r)" in block_entity_anims and "super::GameRendererBackend::visit_block_entities(r, &mut |p, s|" in block_entity_anims and "present.sort_unstable_by_key(|(p, _)| *p);" in block_entity_anims and "self.be_anims.retain_present(&present);" in block_entity_anims and "self.be_anims.present_revision = Some(revision);" in block_entity_anims and "r.block_entity_revision()" not in block_entity_anims and "r.block_entities()" not in block_entity_anims,
    "Animated block-entity server fallback is preserved when renderer is absent": "let Some(r) = &self.renderer else {" in block_entity_anims and "self.tick_gateway_servers();" in block_entity_anims and "return;" in block_entity_anims,
    "Campfire particles visit all resident block entities without a per-tick collection": "super::GameRendererBackend::visit_block_entities(r, &mut |pos, state|" in render_tick and "std::iter::once(&block_entity)" in render_tick and "Vec<" not in render_tick[render_tick.find("if let Some(r) = &self.renderer {"):render_tick.find("// SpellParticle.isCloseToScopingPlayer")],
    "Campfire particle extraction remains conditional on renderer presence": "if let Some(r) = &self.renderer {" in render_tick,
    "Game backend stream defaults dispatch through native generation-aware traits": "NativeTerrainStreamBackend::upload_native_section(" in backend_trait and "NativeLodStreamBackend::queue_native_lod(" in backend_trait and "TerrainStreamBackend::upload_section(self" not in backend_trait and "LodStreamBackend::queue_lods(self" not in backend_trait,
    "WGPU implements the settings operation": "fn apply_ui_settings(" in wgpu_impl and "self.set_hdr(" in wgpu_impl,
    "WGPU applies live gamma/fullbright on every Game frame": "self.gamma = gamma;" in wgpu_impl and "self.fullbright = fullbright;" in wgpu_impl,
    "WGPU Game frame delegates through the neutral RenderBackend frame adapter": "horizon_render_api::RenderBackend::render_frame(self, frame)" in wgpu_impl,
    "HDR calibration uses a backend-neutral value tuple": "fn set_hdr_calibration(" in backend_trait and "_calibration: Option<(u32, f32, f32)>" in backend_trait,
    "Options applies renderer settings through GameRendererBackend": "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);" in options,
    "Options uses backend framebuffer size instead of WGPU config": "r.config.width" not in options and "r.config.height" not in options and (options.count("renderer.screen_size()") + options.count("super::GameRendererBackend::screen_size(renderer)") == 5),
    "Options routes HDR calibration through the backend-neutral contract": "super::GameRendererBackend::set_hdr_calibration(" in options and "(step.number(), nits, band)" in options and "horizon_client::gfx::HdrCalibration" not in options and "fn set_hdr_calibration(" in game,
    "WGPU implements the prepared backend capability boundary": "impl GameRendererBackend for Renderer" in game and "fn recreate(" in wgpu_impl,
    "Game renderer factory dispatches through the current backend and polymorphic fallback": "fn renderer_for(\n        &mut self," in game and ") -> Result<Box<dyn GameRendererBackend>>" in game and "self.renderer.as_mut()" in game and "GameRendererBackend::recreate(" in game and "build_game_renderer(" in game,
    "Empty-owner factory keeps GLES2 Game startup fail-closed": "pub(super) fn build_game_renderer(" in game and "Android GLES2 Game startup remains disabled until the complete native Frame graph is implemented" in game_factory and "Gles2GameBackend::new(runtime, window.clone())" not in game_factory,
    "Loading keeps Runtime transfer behind the fail-closed Frame-graph guard": "self.gles2.take()" in game and "let renderer: Box<dyn GameRendererBackend>" in game and "Game still lacks the complete native Frame pass graph" in game and game.find("Game still lacks the complete native Frame pass graph") < game.find("self.gles2.take()"),
    "Loading drains and fully suspends WGPU before GLES2 startup, restoring it before fallback": "renderer.wait_idle();" in game and "renderer.suspend_surface();" in game and "RenderBackend::recreate_surface(previous)" in game and "drop(self.prepared_renderer.take())" in game,
    "Loading handoff retains the WGPU fallback factory": "Box::new(build_wgpu_renderer!())" in game and "game.renderer = Some(renderer);" in game,
    "Failed GLES2 initialization drops EGL ownership before WGPU fallback": game.find("drop(backend);") >= 0 and game.find("drop(backend);") < game.find("Box::new(build_wgpu_renderer!())"),
    "Split enable/disable preserve renderer and compositor through rollback": "GameSplitBackend::split_take_back(old.as_ref(), &mut main.compositor)" in split and "GameSplitBackend::split_restore_compositor(old.as_ref(), &mut main.compositor)" in split,
    "Split enable waits for device idle before releasing the original surface": split.find("GameSplitBackend::split_wait_idle(old.as_mut());") >= 0 and split.find("GameSplitBackend::split_wait_idle(old.as_mut());") < split.find("GameSplitBackend::split_release_surface(old.as_mut())"),
    "Split disable waits for device idle before taking the compositor surface back": split.find("GameSplitBackend::split_wait_idle(old.as_mut());", split.find("fn disable(")) >= 0 and split.find("GameSplitBackend::split_wait_idle(old.as_mut());", split.find("fn disable(")) < split.find("GameSplitBackend::split_take_back(old.as_ref(), &mut main.compositor)"),
    "Split present keeps the normal in-flight pacing wait after compositor presentation": split.find("GameSplitBackend::split_present(") < split.find("GameSplitBackend::split_wait_in_flight(renderer.as_mut());"),
    "Guest disconnect drains the guest renderer before destruction": split_players.find("GameSplitBackend::split_wait_idle(renderer.as_mut());") >= 0 and split_players.find("GameSplitBackend::split_wait_idle(renderer.as_mut());") < split_players.find("self.guests.remove(k)"),
    "Split adapter restores the exact compositor returned by Err(Compositor)": "Err(inner) => {\n                compositor.inner = Some(inner);" in split_backend,
    "Split compositor restoration moves a recreated active surface back to spare": "Renderer::release_surface(self);\n            let mut inner = Renderer::compositor(self, compositor.window.clone())" in split_backend,
    "Split disable reinserts renderer and compositor after take_back failure": "if let Err(error) = GameSplitBackend::split_take_back(old.as_ref(), &mut main.compositor) {\n            self.host.renderer = Some(old);\n            self.surfaces.insert(0, main);" in split,
    "Renderer::take_back returns Err(compositor) without overwriting an occupied spare": "pub fn take_back(" in compositor and "if spare.is_some() {\n            return Err(compositor);" in compositor,
    "Split frame presentation and resize use opaque backend operations": "GameSplitBackend::split_frame(renderer)" in split and "GameSplitBackend::split_present(" in split and "GameSplitBackend::split_resize(" in split,
    "Split windows store opaque compositor handles": "GameSplitCompositor" in split_windows and "GameSplitBackend::split_compositor" in split_windows,
    "Players reject unsupported split before profile/options writes": "GameSplitBackend::split_supported(renderer.as_ref())?;" in split_players and split_players.index("GameSplitBackend::split_supported(renderer.as_ref())?") < split_players.index("let seat = self.free_seat()"),
    "Split guest renderer uses the polymorphic backend recreation factory": "GameRendererBackend::recreate(" in split_players and "build_renderer(" not in split_players,
    "WGPU pack reload preserves PreparedTextures through backend recreation": "GameRendererBackend::recreate(" in packs and "Some(textures)" in packs and "build_renderer(" not in packs,
    "GLES2 pack reload is rejected before destructive world-asset replacement": "Resource-pack reload is disabled on GLES2" in packs and "resource_pack_reload_supported" in packs,
    "All three world/dimension clears use the backend contract and propagate failures": game.count("GameRendererBackend::clear_sections(r, self.world.layout())") == 3 and game.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") == 3,
    "No direct concrete section clear remains": "r.clear_sections(self.world.layout())" not in game,
    "All five current build/loading HUD setup paths use the backend capability": game.count("GameRendererBackend::configure_hud(&mut renderer,") == 3 and game.count("GameRendererBackend::configure_hud(&mut prepared,") == 1 and game.count("GameRendererBackend::configure_hud(&mut backend,") == 1,
    "Game no longer accesses WGPU HUD/device fields directly": "renderer.hud" not in game and "renderer.device" not in game,
    "Sprite-layout reuse is queried through the backend capability": game.count("GameRendererBackend::matches_sprite_layout(\n                        renderer,\n                        loaded.pack.render.texture_layers,") == 1,
    "Loading installs world assets through the backend capability for WGPU and GLES2": game.count("GameRendererBackend::set_world_assets(") == 2,
    "Menu blur invalidation is backend-dispatched": game.count("GameRendererBackend::invalidate_menu_blur(renderer);") == 1,
    "Menu blur cache queries are backend-dispatched": game.count("GameRendererBackend::has_cached_menu_blur(renderer, r)") == 1,
    "Pass timing is backend-dispatched": game.count("GameRendererBackend::set_pass_timing(renderer, self.debug);") == 1,
    "All loading overlays query backend framebuffer dimensions": game.count("HudBatch::new(GameRendererBackend::screen_size(renderer))") == 4 and game.count("self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),") == 6 and all(marker not in game for marker in ("renderer.config.width", "renderer.config.height", "renderer.metrics().width", "renderer.metrics().height")),
    "Far-terrain range queries use the inherited RenderBackend capability": game.count("horizon_render_api::RenderBackend::lod_distance_capped(renderer,") == 2 and "GameRendererBackend::lod_distance_capped(" not in game and "renderer.info" not in game and "renderer.lod_distance_capped(" not in game,
    "Cave occlusion uses the generation-aware backend operation": game.count("GameRendererBackend::update_occlusion(") == 1 and "renderer.start_occlusion(" not in game and "renderer.update_occlusion(" not in game,
    "Frame timing and GPU samples use backend-neutral metrics": "horizon_render_api::RenderBackend::metrics(r).last_wait_ns" in game and "horizon_render_api::RenderBackend::metrics(r).last_encode_ns" in game and "horizon_render_api::RenderBackend::take_gpu_times(r)" in game and "&gpu_times" in game and all(marker not in game for marker in ("r.last_wait", "r.last_encode", "r.gpu_times", "renderer.last_wait", "renderer.gpu_times")),
    "World-icon screenshots use the backend request capability": "horizon_render_api::RenderBackend::request_screenshot(" in game and "renderer.set_screenshot_request(" not in game,
    "RenderBackend exposes the metrics snapshot and GPU sample drains": "fn metrics(&self) -> RendererMetrics;" in render_api and "fn take_gpu_times(&mut self) -> Vec<f32>" in render_api and "fn take_latest_gpu_time(&mut self) -> Option<f32>" in render_api,
    "Remote join/disconnect/dimension clears use the fallible Game backend": remote.count("super::GameRendererBackend::clear_sections(") == 3 and "renderer.clear_sections(self.world.layout())" not in remote and "r.clear_sections(self.world.layout())" not in remote,
    "Remote dimension changes propagate clear failures through packet handling": "fn enter_remote_dimension(\n        &mut self,\n        spawn: &play::SpawnInfo,\n        keep_world: bool,\n        reason: horizon_client::level_loading::Reason,\n    ) -> Result<()>" in remote and "self.enter_remote_dimension(&p.spawn, true, reason)?;" in remote and "horizon_client::level_loading::Reason::Other,\n                )?;" in remote,
    "Remote chunk removals queue and retry deferred evictions": remote.count("self.pending_column_evictions.extend(gone.iter().copied());") == 1 and remote.count("self.pending_column_evictions.insert((x, z));") == 1 and remote.count("self.flush_pending_column_evictions();") == 2,
    "Remote world resets clear deferred evictions only after fallible backend clears": remote.count("self.pending_column_evictions.clear();") == 3 and remote.count("super::GameRendererBackend::clear_sections(") == 3,
    "Chat screenshots use the backend request capability": "horizon_render_api::RenderBackend::request_screenshot(renderer, path.clone(), None, true)" in chat and "renderer.screenshot = Some(" not in chat,
    "Control socket screenshots use the backend request capability": "horizon_render_api::RenderBackend::request_screenshot(" in control and "renderer.screenshot = Some(" not in control,
    "Native screen hooks query backend framebuffer dimensions": "GameRendererBackend::screen_size(renderer)" in native_hooks and "renderer.config.width" not in native_hooks and "renderer.config.height" not in native_hooks,
    "Saving HUD queries backend framebuffer dimensions": "GameRendererBackend::screen_size(renderer)" in saving and "renderer.config.width" not in saving and "renderer.config.height" not in saving,
    "All WGPU-only debug-control methods are object-safe fallible capabilities": all(
        f"fn {method}(" in backend_trait
        for method in (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
            "set_late_sky", "set_settled_terrain", "set_static_cutout",
            "set_opaque_terrain", "set_section_cull", "section_cull",
            "set_section_sides", "section_sides",
        )
    ),
    "Debug-control setters and state queries return explicit backend Results": all(
        signature in backend_trait
        for signature in (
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
    ),
    "Control socket dispatches all eight debug controls through GameRendererBackend": all(
        f"super::GameRendererBackend::{method}(" in control
        for method in (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
            "set_late_sky", "set_settled_terrain", "set_static_cutout",
            "set_opaque_terrain", "set_section_cull", "section_cull",
            "set_section_sides", "section_sides",
        )
    ),
    "Control socket no longer reads or mutates concrete WGPU debug state": "r.multi_draw" not in control and all(
        f"r.{method}(" not in control
        for method in (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "set_late_sky",
            "set_settled_terrain", "set_static_cutout", "set_opaque_terrain",
            "set_section_cull", "section_cull", "set_section_sides", "section_sides",
        )
    ),
    "WGPU debug capabilities preserve Renderer behavior by forwarding exact operations": all(
        marker in wgpu_impl
        for marker in (
            "Renderer::set_flat_draws(self, on)",
            "Ok(Renderer::flat_draws(self))",
            "Renderer::set_indirect_draws(self, on)",
            "Ok(self.multi_draw)",
            "Renderer::set_late_sky(self, on)",
            "Renderer::set_settled_terrain(self, on)",
            "Renderer::set_static_cutout(self, on)",
            "Renderer::set_opaque_terrain(self, on)",
            "Renderer::set_section_cull(self, on)",
            "Ok(Renderer::section_cull(self))",
            "Renderer::set_section_sides(self, on)",
            "Ok(Renderer::section_sides(self))",
        )
    ),
    "GLES2 rejects every unsupported debug setter and state query": all(
        f"fn {method}(" in gles2_backend
        and "Err(horizon_render_api::RenderBackendError::new(" in gles2_backend[
            gles2_backend.find(f"fn {method}("):
            gles2_backend.find("\n    }", gles2_backend.find(f"fn {method}("))
        ]
        and "Ok(" not in gles2_backend[
            gles2_backend.find(f"fn {method}("):
            gles2_backend.find("\n    }", gles2_backend.find(f"fn {method}("))
        ]
        for method in (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
            "set_late_sky", "set_settled_terrain", "set_static_cutout",
            "set_opaque_terrain", "set_section_cull", "section_cull",
            "set_section_sides", "section_sides",
        )
    ),
    "GameRendererBackend exposes a backend-neutral diagnostics snapshot": "fn diagnostics(&self) -> GameRendererDiagnostics;" in backend_trait and "pub(crate) struct GameRendererDiagnostics" in game,
    "WGPU diagnostics preserve the existing allocator, adapter, draw and LOD measurements": all(
        marker in wgpu_impl
        for marker in (
            "self.device.generate_allocator_report()", "self.info.vendor", "self.info.driver_info",
            "self.config.present_mode", "self.drawn_sections", "self.section_draw_calls",
            "self.terrain_pass_draws", "self.culled_sections()", "self.uploaded_bytes",
            "self.section_vertex_bytes()", "self.lod_quads()", "self.lod_levels()",
        )
    ),
    "GLES2 diagnostics use backend-neutral identity and leave unavailable WGPU metrics absent": "fn diagnostics(&self) -> GameRendererDiagnostics" in gles2_backend and "RenderBackend::backend_info(self)" in gles2_backend and "RenderBackend::metrics(self)" in gles2_backend and "..GameRendererDiagnostics::default()" in gles2_backend,
    "Shader-pack support is an explicit WGPU/GLES2 backend capability": "fn shader_packs_supported(&self) -> bool;" in backend_trait and "fn shader_packs_supported(&self) -> bool" in wgpu_impl and "\n        true\n" in wgpu_impl and "fn shader_packs_supported(&self) -> bool" in gles2_backend and "\n        false\n" in gles2_backend,
    "Picked unsupported shader packs clear stale CPU metadata and lighting before returning": "let picked = active_pack(" in shader_inputs and unsupported_guard and shader_inputs.index("let picked = active_pack(") < unsupported_start < shader_inputs.index("let pack_lighting") and all(
        marker in unsupported_guard for marker in (
            "GameRendererBackend::shader_packs_supported(renderer)", "self.pack_ids = None;",
            "clear_pending_shader_job();", "if self.streaming.shader_pack_lighting {",
            "self.streaming.shader_pack_lighting = false;", "self.all_sections_changed();",
            "return PackInputs::default();",
        )
    ) and all(marker not in unsupported_guard for marker in (
        "renderer.pack_inputs()", "renderer.shader_pack_build_context()",
        "renderer.drop_shader_packs()", "renderer.set_shader_pack(",
    )),
    "Shader-pack input preflight precedes WGPU atlas allocation and queue submission": "GameRendererBackend::shader_packs_supported(renderer)" in shader_inputs and shader_inputs.index("shader_packs_supported") < shader_inputs.index("GameRendererBackend::pack_inputs(renderer)") and shader_inputs.index("shader_packs_supported") < shader_inputs.index("GameRendererBackend::shader_pack_builder(renderer)"),
    "Prepared shader-pack installation is gated before WGPU ID table and pipeline work": "shader_packs_supported" in prepared_shader_pack and prepared_shader_pack.index("shader_packs_supported") < prepared_shader_pack.index("block_id_table("),
    "Prepared shader-pack failure cleanup also gates the WGPU clear call": prepared_shader_pack.rfind("GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])") >= 0 and prepared_shader_pack.rfind("shader_packs_supported", 0, prepared_shader_pack.rfind("GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])")) >= 0,
    "Native shader-pack polling fails closed before fingerprint, file reads, install or LabPBR reload": "GameRendererBackend::shader_packs_supported(renderer)" in native_shader_tick and native_shader_tick.index("shader_packs_supported") < native_shader_tick.index("let now = Instant::now()") < native_shader_tick.index("fingerprint(path)") < native_shader_tick.index("Pack::read(path)") < native_shader_tick.index("set_native_shader_pack") < native_shader_tick.index("reload_packs()"),
    "Shader option and failure paths guard WGPU-only macros and pack mutations": all(
        "shader_packs_supported" in shader_packs[
            shader_packs.find("fn " + name + "("):
            shader_packs.find("\n    }", shader_packs.find("fn " + name + "("))
        ]
        and shader_packs[
            shader_packs.find("fn " + name + "("):
            shader_packs.find("\n    }", shader_packs.find("fn " + name + "("))
        ].index("shader_packs_supported") < shader_packs[
            shader_packs.find("fn " + name + "("):
            shader_packs.find("\n    }", shader_packs.find("fn " + name + "("))
        ].index(call)
        for name, call in (
            ("open_shader_options", "GameRendererBackend::define_pack_macros"),
            ("save_shader_options", "GameRendererBackend::drop_shader_packs"),
            ("shader_pack_failed", "GameRendererBackend::set_shader_pack"),
        )
    ),
    "Dropping a picked pack only calls the WGPU clear operation on supporting backends": "if super::GameRendererBackend::shader_packs_supported(renderer) {\n                    super::GameRendererBackend::drop_shader_packs(renderer);" in shader_inputs,
    "Shader-pack object-safe aliases erase the GPU artifact and own all worker inputs": "pub(crate) type BuiltShaderPack = Box<dyn std::any::Any + Send>;" in game and "dyn FnOnce(horizon_shaders::Post, Vec<i32>) -> BuiltShaderPack + Send" in game and "pub(crate) type NativeShaderPack = (" in game,
    "GameRendererBackend exposes every WGPU shader operation with GLES2-safe defaults": all(
        marker in backend_trait for marker in (
            "fn pack_inputs(&mut self) -> Option<horizon_shaders::GameInputs> { None }",
            "fn define_pack_macros(&self, _macros: &mut horizon_shaders::Macros) {}",
            "fn shader_pack_dimension(&self) -> Option<i32> { None }",
            "fn shader_pack_builder(&self) -> Option<ShaderPackBuilder> { None }",
            "fn has_active_shader_pack(&self) -> bool { false }",
            "fn drop_shader_packs(&mut self) {}",
            "Err(\"Native GLES2 does not support WGPU shader packs\".to_owned())",
        )
    ) and all(f"fn {method}(" in backend_trait for method in (
        "set_shader_pack", "install_built_shader_pack", "set_native_shader_pack",
    )),
    "Shader pack worker captures a Send builder and erases PackPost before crossing the channel": "let context = Renderer::shader_pack_build_context(self);" in wgpu_impl and "Some(Box::new(move |post, block_ids| {" in wgpu_impl and "Box::new(context.build(post, &block_ids))" in wgpu_impl and "built.downcast::<horizon_client::gfx::PackPost>().ok()?" in wgpu_impl,
    "Shader pack Game callsites dispatch every WGPU operation through GameRendererBackend": all(
        marker in shader_packs for marker in (
            "GameRendererBackend::set_shader_pack(",
            "GameRendererBackend::has_active_shader_pack(renderer)",
            "GameRendererBackend::drop_shader_packs(renderer)",
            "GameRendererBackend::shader_pack_dimension(r)",
            "GameRendererBackend::define_pack_macros(renderer, &mut macros)",
            "GameRendererBackend::pack_inputs(renderer)",
            "GameRendererBackend::shader_pack_builder(renderer)",
            "GameRendererBackend::install_built_shader_pack(",
        )
    ) and "renderer.set_shader_pack(" not in shader_packs and "renderer.shader_pack_build_context()" not in shader_packs and "renderer.install_built_shader_pack(" not in shader_packs and "renderer.pack_inputs()" not in shader_packs,
    "Native shader pack installation dispatches through GameRendererBackend": "GameRendererBackend::set_native_shader_pack(" in native_shaders and "renderer.set_native_shader_pack(" not in native_shaders,
    "Control status reads renderer diagnostics only through GameRendererBackend": "GameRendererBackend::diagnostics(r)" in control_status and all(
        marker not in control_status
        for marker in (
            "r.device.", "r.info.", "r.config.", "r.drawn_sections", "r.section_draws",
            "r.section_draw_calls", "r.terrain_pass_draws", "r.uploaded_bytes",
            "r.lod_quads()", "r.lod_levels()",
        )
    ),
    "Game section uploads and LOD revision checks use backend-neutral stream methods": "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)" in game and "GameRendererBackend::section_lod_revision(renderer)" in game and "renderer.upload_section(key, mesh, eye_in_section)" not in game and "renderer.section_lod_revision()" not in game,
    "Control status reports unsupported native LOD diagnostics as null": '"resident_quads": renderer_diagnostics.as_ref().map_or(Some(0), |d| d.lod_quads)' in control_status and '"levels": renderer_diagnostics.as_ref().map_or(Some(Vec::new()), |d| d.lod_levels.clone())' in control_status,
}
for label, passed in required.items():
    print(("PASS: " if passed else "FAIL: ") + label)
failed = [label for label, passed in required.items() if not passed]

for method in (
    "configure_hud", "screen_size", "display_changed", "wants_water_plane",
    "set_pass_timing", "native_shadow", "invalidate_menu_blur",
    "has_cached_menu_blur", "set_detailed_gpu_timing", "apply_ui_settings",
    "set_hdr_calibration", "render_game_frame", "clear_sections", "diagnostics", "shader_packs_supported",
    "visible_block_entities", "block_entity_revision", "visit_block_entities", "matches_sprite_layout", "set_world_assets",
    "pack_inputs", "define_pack_macros", "shader_pack_dimension", "set_shader_pack",
    "shader_pack_builder", "install_built_shader_pack", "has_active_shader_pack",
    "drop_shader_packs", "set_native_shader_pack",
):
    if f"fn {method}(" not in wgpu_impl:
        failed.append("WGPU GameRendererBackend implementation is missing " + method)
        print("FAIL: WGPU GameRendererBackend implementation is missing " + method)

for method in (
    "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
    "set_late_sky", "set_settled_terrain", "set_static_cutout",
    "set_opaque_terrain", "set_section_cull", "section_cull",
    "set_section_sides", "section_sides",
    "shader_packs_supported",
):
    if f"fn {method}(" not in backend_trait or f"fn {method}(" not in wgpu_impl or f"fn {method}(" not in gles2_backend:
        failed.append("Debug-control backend capability is incomplete: " + method)
        print("FAIL: Debug-control backend capability is incomplete: " + method)

if "fn lod_distance_capped(&self, distance: u32) -> u32" not in render_api:
    failed.append("Base RenderBackend contract is missing the inherited LOD distance policy")
    print("FAIL: Base RenderBackend contract is missing the inherited LOD distance policy")
if "fn lod_distance_capped(&self, distance: u32) -> u32;" in backend_trait:
    failed.append("GameRendererBackend must not redeclare the inherited RenderBackend LOD method")
    print("FAIL: GameRendererBackend must not redeclare the inherited RenderBackend LOD method")

# Game owns the backend object; Loading keeps its separate concrete WGPU fallback.
if "renderer: Option<Box<dyn GameRendererBackend>>" not in game_owner or "renderer: Option<Renderer>" in game_owner:
    failed.append("Game.renderer must own the boxed WGPU/GLES2 backend")
    print("FAIL: Game.renderer must own the boxed WGPU/GLES2 backend")
else:
    print("PASS: Game owns the boxed WGPU/GLES2 backend")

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
    if "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);" not in options_settings:
        failed.append("Game::apply_ui_settings does not delegate to GameRendererBackend")
        print("FAIL: Game::apply_ui_settings does not delegate to GameRendererBackend")
    else:
        print("PASS: Game::apply_ui_settings delegates all renderer configuration through GameRendererBackend")

finish_start = game.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game.find("\nenum App {", finish_start)
finish = game[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(renderer);")
runtime_take = finish.find("self.gles2.take()")
boxed_renderer = finish.find("let renderer: Box<dyn GameRendererBackend>")
wgpu_fallback = finish.find("Box::new(build_wgpu_renderer!())")
guard = finish.find("Game still lacks the complete native Frame pass graph")
if (consume < 0 or runtime_take < 0 or boxed_renderer < 0 or wgpu_fallback < 0 or handoff < 0
        or guard < 0 or guard > runtime_take or guard > consume
        or finish.find("renderer.wait_idle();") < 0
        or finish.find("renderer.suspend_surface();") < 0
        or finish.find("RenderBackend::recreate_surface(previous)") < 0
        or finish.find("drop(backend);") < 0
        or finish.find("drop(backend);") > finish.find("Box::new(build_wgpu_renderer!())")
        or finish.find("drop(self.prepared_renderer.take())") < 0):
    failed.append("Loading::finish must retain the fail-closed guard before staged Runtime transfer and preserve WGPU fallback")
    print("FAIL: Loading::finish must retain the fail-closed guard before staged Runtime transfer")
else:
    print("PASS: Loading::finish retains the fail-closed Frame-graph guard and WGPU fallback")

if failed:
    raise SystemExit("Game renderer object boundary is incomplete: " + "; ".join(failed))
print("PASS: boxed Game backend, fail-closed GLES2 startup, WGPU resource-pack reload and split-surface rollback are installed.")
