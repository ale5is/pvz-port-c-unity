#!/usr/bin/env python3
"""Verify the staged backend contract and concrete WGPU owner without weakening the GLES2 gate."""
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
debug_lines = (root / "crates/horizon-client/src/game/debug_lines.rs").read_text(encoding="utf-8")
debug_keys = (root / "crates/horizon-client/src/game/debug_keys.rs").read_text(encoding="utf-8")
smartf3 = (root / "crates/horizon-client/src/game/android_bundled/smartf3/native.rs").read_text(encoding="utf-8")
runtime = (root / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
android_input = (root / "crates/horizon-client/src/game/android_input.rs").read_text(encoding="utf-8")
render_api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")

debug_chunk_start = debug_lines.find("    fn debug_chunk_render_line(")
debug_entity_start = debug_lines.find("    fn debug_entity_render_line(", debug_chunk_start)
debug_chunk = debug_lines[debug_chunk_start:debug_entity_start] if debug_chunk_start >= 0 and debug_entity_start > debug_chunk_start else ""
saving_start = saving.find("    pub(super) fn render_closing_save(")
saving_end = saving.find("\n    }", saving_start)
saving_frame = saving[saving_start:saving_end] if saving_start >= 0 and saving_end > saving_start else ""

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
backend_trait_start = game.find("trait GameRendererBackend:")
backend_trait_end = game.find("\n}\n", backend_trait_start)
backend_trait = game[backend_trait_start:backend_trait_end] if backend_trait_start >= 0 and backend_trait_end > backend_trait_start else ""
control_status_start = control.find("fn control_status(&self) -> Value {")
control_status_end = control.find("\n    fn ", control_status_start + 1)
control_status = control[control_status_start:control_status_end] if control_status_start >= 0 and control_status_end > control_status_start else ""
performance_start = android_input.find("pub(super) fn android_performance_context(&self) -> serde_json::Value {")
performance_end = android_input.find("\n    }", performance_start)
performance_context = android_input[performance_start:performance_end] if performance_start >= 0 and performance_end > performance_start else ""
system_start = debug_keys.find("pub(super) fn debug_system_lines(")
system_end = debug_keys.find("\n    /// `DebugEntryTps`", system_start)
system_specs = debug_keys[system_start:system_end] if system_start >= 0 and system_end > system_start else ""
performance_start = debug_keys.find("pub(super) fn debug_performance_lines(")
performance_end = debug_keys.find("\n    /// `DebugEntrySystemSpecs`", performance_start)
performance_lines = debug_keys[performance_start:performance_end] if performance_start >= 0 and performance_end > performance_start else ""
debug_system_start = debug_lines.find('"system_specs" => {')
debug_system_end = debug_lines.find('\n                "tps" =>', debug_system_start)
debug_system_lines = debug_lines[debug_system_start:debug_system_end] if debug_system_start >= 0 and debug_system_end > debug_system_start else ""
smartf3_system_start = smartf3.find("fn smartf3_system(&self, framebuffer: [i32; 2]) -> sf::System {")
smartf3_system_end = smartf3.find("\n    /// `simple_performance_impactors`", smartf3_system_start)
smartf3_system = smartf3[smartf3_system_start:smartf3_system_end] if smartf3_system_start >= 0 and smartf3_system_end > smartf3_system_start else ""
smartf3_rendering_start = smartf3.find("fn smartf3_rendering(&self) -> Vec<String> {")
smartf3_rendering_end = smartf3.find("\n    /// The block at `pos`", smartf3_rendering_start)
smartf3_rendering = smartf3[smartf3_rendering_start:smartf3_rendering_end] if smartf3_rendering_start >= 0 and smartf3_rendering_end > smartf3_rendering_start else ""
fps_start = debug_keys.find("pub(super) fn debug_fps_line(")
fps_end = debug_keys.find("\n    /// `DebugEntrySimplePerformanceImpactors`", fps_start)
fps_line = debug_keys[fps_start:fps_end] if fps_start >= 0 and fps_end > fps_start else ""
smartf3_fps_start = smartf3.find("fn smartf3_fps(&self) -> sf::Fps {")
smartf3_fps_end = smartf3.find("\n    /// `DebugEntryTps`", smartf3_fps_start)
smartf3_fps = smartf3[smartf3_fps_start:smartf3_fps_end] if smartf3_fps_start >= 0 and smartf3_fps_end > smartf3_fps_start else ""
lightmap_update_start = runtime.find("pub(crate) fn update_lightmap(")
lightmap_update_end = runtime.find("\n    /// Collect and upload the visible terrain animation layers", lightmap_update_start)
lightmap_update = runtime[lightmap_update_start:lightmap_update_end] if lightmap_update_start >= 0 and lightmap_update_end > lightmap_update_start else ""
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
    "Game retains concrete WGPU ownership until legacy consumers are migrated": "renderer: Option<Renderer>" in game_owner and "renderer: Option<Box<dyn GameRendererBackend>>" not in game_owner,
    "The backend contract exposes a recreation capability for the future native owner": "fn recreate(\n        &self,\n        window: Arc<Window>," in backend_trait and "fn recreate(\n        &self,\n        window: Arc<Window>," in wgpu_impl and "fn recreate(\n        &self,\n        window: Arc<Window>," in gles2_backend,
    "WGPU recreation preserves its previous background context": "fn recreate(\n        &self,\n        window: Arc<Window>," in wgpu_impl and "Some(self)," in wgpu_impl,
    "GLES2 recreation creates a new EGL Runtime on the event thread": "fn recreate(\n        &self,\n        window: Arc<Window>," in gles2_backend and "super::gles2_egl::Runtime::new(&window)" in gles2_backend,
    "Loading keeps its separate concrete WGPU fallback": "renderer: Option<Renderer>" in loading_owner,
    "Loading retains the native GLES2 Runtime until world handoff": "gles2: Option<super::gles2_egl::Runtime>" in loading_owner,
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
    "Animated block-entity ticks use the active backend and preserve server fallback when no backend exists": "let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) else {" in block_entity_anims and "self.tick_gateway_servers();" in block_entity_anims and "return;" in block_entity_anims and "let Some(r) = &self.renderer else {" not in block_entity_anims,
    "Campfire particles visit all resident block entities without a per-tick collection": "super::GameRendererBackend::visit_block_entities(r, &mut |pos, state|" in render_tick and "std::iter::once(&block_entity)" in render_tick and "Vec<" not in render_tick[render_tick.find("if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {"):render_tick.find("// SpellParticle.isCloseToScopingPlayer")],
    "Campfire particle extraction uses the active backend, including native GLES2": "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {" in render_tick and "if let Some(r) = &self.renderer {" not in render_tick,
    "Game backend stream defaults dispatch through native generation-aware traits": "NativeTerrainStreamBackend::upload_native_section(" in backend_trait and "NativeLodStreamBackend::queue_native_lod(" in backend_trait and "TerrainStreamBackend::upload_section(self" not in backend_trait and "LodStreamBackend::queue_lods(self" not in backend_trait,
    "WGPU implements the settings operation": "fn apply_ui_settings(" in wgpu_impl and "self.set_hdr(" in wgpu_impl,
    "WGPU applies live gamma/fullbright on every Game frame": "self.gamma = gamma;" in wgpu_impl and "self.fullbright = fullbright;" in wgpu_impl,
    "WGPU Game frame delegates through the neutral RenderBackend frame adapter": "horizon_render_api::RenderBackend::render_frame(self, frame)" in wgpu_impl,
    "HDR calibration uses a backend-neutral value tuple": "fn set_hdr_calibration(" in backend_trait and "_calibration: Option<(u32, f32, f32)>" in backend_trait,
    "Options applies renderer settings through GameRendererBackend": "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);" in options,
    "Options uses backend framebuffer size instead of WGPU config": "r.config.width" not in options and "r.config.height" not in options and (options.count("renderer.screen_size()") + options.count("super::GameRendererBackend::screen_size(renderer)") == 5),
    "Options routes HDR calibration through the backend-neutral contract": "super::GameRendererBackend::set_hdr_calibration(" in options and "(step.number(), nits, band)" in options and "horizon_client::gfx::HdrCalibration" not in options and "fn set_hdr_calibration(" in game,
    "WGPU implements the prepared backend capability boundary": "impl GameRendererBackend for Renderer" in game and "fn recreate(" in wgpu_impl,
    "Game renderer recreation preserves the concrete WGPU context while the native backend is installed separately": "fn renderer_for(\n        &self," in game and ") -> Result<Renderer>" in game and "self.renderer.as_ref()" in game and "Gles2GameBackend::new(runtime, window.clone())" in game,
    "Loading initializes and transfers its existing EGL Runtime": "Gles2GameBackend::initialize_runtime_world_assets(" in game and game.count("self.gles2.take()") == 1 and "game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))" in game,
    "Loading handoff keeps Android renderer-free and retains the desktop WGPU fallback": "game.renderer = None;" in game and "game.renderer = renderer;" in game and '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' in game,
    "All three world/dimension clears use the backend contract and propagate failures": game.count("GameRendererBackend::clear_sections(r, self.world.layout())") == 3 and game.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") == 3,
    "No direct concrete section clear remains": "r.clear_sections(self.world.layout())" not in game,
    "All current build/loading HUD setup uses the backend capability": game.count("GameRendererBackend::configure_hud(&mut renderer,") == 4,
    "Game no longer accesses WGPU HUD/device fields directly": "renderer.hud" not in game and "renderer.device" not in game,
    "Sprite-layout reuse is queried through the backend capability": game.count("GameRendererBackend::matches_sprite_layout(\n                        renderer,\n                        loaded.pack.render.texture_layers,") == 1,
    "Loading installs desktop world assets through the backend capability and preflights native assets in place": game.count("GameRendererBackend::set_world_assets(") == 1 and "Gles2GameBackend::initialize_runtime_world_assets(" in game,
    "Menu blur invalidation is backend-dispatched": game.count("GameRendererBackend::invalidate_menu_blur(renderer);") == 1,
    "Menu blur cache queries are backend-dispatched": game.count("GameRendererBackend::has_cached_menu_blur(renderer, r)") == 1,
    "Pass timing is backend-dispatched": game.count("GameRendererBackend::set_pass_timing(renderer, self.debug);") == 1,
    "All loading overlays query backend framebuffer dimensions": game.count("HudBatch::new(GameRendererBackend::screen_size(renderer))") == 4 and game.count("self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),") == 6 and all(marker not in game for marker in ("renderer.config.width", "renderer.config.height", "renderer.metrics().width", "renderer.metrics().height")),
    "Far-terrain range queries use the inherited RenderBackend capability": game.count("horizon_render_api::RenderBackend::lod_distance_capped(renderer,") == 2 and "GameRendererBackend::lod_distance_capped(" not in game and "renderer.info" not in game and "renderer.lod_distance_capped(" not in game,
    "Cave occlusion uses the generation-aware backend operation": game.count("GameRendererBackend::update_occlusion(") == 1 and "renderer.start_occlusion(" not in game and "renderer.update_occlusion(" not in game,
    "Frame timing and GPU samples use backend-neutral metrics": "horizon_render_api::RenderBackend::metrics(r).last_wait_ns" in game and "horizon_render_api::RenderBackend::metrics(r).last_encode_ns" in game and "horizon_render_api::RenderBackend::take_gpu_times(r)" in game and "&gpu_times" in game and all(marker not in game for marker in ("r.last_wait", "r.last_encode", "r.gpu_times", "renderer.last_wait", "renderer.gpu_times")),
    "Chunk-count debug line uses optional backend metrics and displays unknown honestly": "horizon_render_api::RenderBackend::metrics(r).drawn_sections" in debug_chunk and 'map_or_else(|| "?".to_owned(), |count| count.to_string())' in debug_chunk and "r.drawn_sections" not in debug_chunk,
    "Closing-save screen submits its HUD frame through the HUD-aware backend contract": "let screen_size = super::GameRendererBackend::screen_size(renderer);" in saving_frame and "super::GameRendererBackend::render_game_frame(" in saving_frame and "&loading_frame(&hud)" in saving_frame and "&hud" in saving_frame and "&self.gui.atlas" in saving_frame and "self.settings.gamma" in saving_frame and "self.settings.extras.fullbright" in saving_frame and "screen_size" in saving_frame and "renderer.render(" not in saving_frame and "RenderBackend::render_frame" not in saving_frame,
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
    "F3 System Specs uses a cheap backend adapter-identity capability": (
        "fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo;" in backend_trait
        and "pub(crate) struct GameRendererSystemInfo" in game
        and "GameRendererBackend::system_info(r, self.settings.horizon.hdr)" in system_specs
        and all(marker in system_specs for marker in (
            "info.gpu.as_deref()", "info.vendor", "info.device_type.as_deref()",
            "info.backend.as_deref()", "info.driver.as_deref()", "info.hdr_line",
        ))
        and all(marker not in system_specs for marker in (
            "r.info", "r.hdr_line()", "GameRendererBackend::diagnostics(r)",
        ))
    ),
    "F3 Terrain Rendering reports unsupported indirect state as unknown": (
        "GameRendererBackend::indirect_draws(r)" in performance_lines
        and all(marker in performance_lines for marker in (
            "Ok(true) => \"multidrawindirect\"", "Ok(false) => \"naive\"", "Err(_) => \"unknown\"",
        ))
        and "r.multi_draw" not in performance_lines
    ),
    "F3 shader-pack timing is optional and queried only while the overlay is enabled": (
        "if self.debug" in debug_system_lines
        and "GameRendererBackend::shader_pass_times(r)" in debug_system_lines
        and "r.shader_pass_times()" not in debug_system_lines
    ),
    "F3 present-mode and lightmap consumers use optional backend capabilities": (
        "fn present_mode_label(&self) -> Option<&'static str>;" in backend_trait
        and "fn lightmap_pixels(&self) -> Option<&[u8; 1024]>;" in backend_trait
        and "super::GameRendererBackend::present_mode_label(r)" in fps_line
        and "super::GameRendererBackend::lightmap_pixels(r)" in debug_keys
        and "&& let Some(pixels) = super::GameRendererBackend::lightmap_pixels(r)" in debug_keys
        and all(marker not in fps_line for marker in ("r.config.present_mode", "wgpu::PresentMode"))
        and "&r.lightmap_pixels" not in debug_keys
        and "GameRendererBackend::diagnostics" not in fps_line
    ),
    "WGPU preserves all four exact F3 present-mode suffixes and borrows its CPU lightmap": (
        "fn present_mode_label(&self) -> Option<&'static str>" in wgpu_impl
        and all(marker in wgpu_impl for marker in (
            'wgpu::PresentMode::Immediate => " (immediate)"',
            'wgpu::PresentMode::Mailbox => " (mailbox)"',
            'wgpu::PresentMode::Fifo => " (fifo)"',
            'wgpu::PresentMode::FifoRelaxed => " (fifo relaxed)"',
            "_ => return None", "Some(&self.lightmap_pixels)",
        ))
    ),
    "GLES2 reports no present mode and borrows only a valid cached CPU lightmap": (
        "fn present_mode_label(&self) -> Option<&'static str>" in gles2_backend
        and "        None" in gles2_backend[gles2_backend.find("fn present_mode_label("):gles2_backend.find("fn lightmap_pixels(")]
        and "self.runtime.lightmap_pixels()" in gles2_backend
        and "pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]>" in runtime
        and "lightmap_valid: bool" in runtime
        and "lightmap_valid: false" in runtime
        and "if !self.lightmap_valid" in runtime[runtime.find("pub(crate) fn lightmap_pixels(&self)"):runtime.find("pub(crate) fn update_lightmap(")]
        and "initialized" not in runtime[runtime.find("pub(crate) fn lightmap_pixels(&self)"):runtime.find("pub(crate) fn update_lightmap(")]
        and "self.cached_assets.as_ref()?.lightmap.as_ref().try_into().ok()" in runtime
        and "glReadPixels" not in runtime[runtime.find("pub(crate) fn lightmap_pixels(&self)"):runtime.find("pub(crate) fn update_lightmap(")]
        and "self.lightmap_valid = true;" in lightmap_update
        and lightmap_update.count("self.lightmap_valid = true;") == 2
        and "if assets.lightmap.as_ref() == rgba" in lightmap_update
        and lightmap_update.index("self.lightmap_valid = true;") < lightmap_update.index("return Ok(());", lightmap_update.index("if assets.lightmap.as_ref() == rgba"))
        and lightmap_update.index("self.renderer.update_lightmap(rgba)?;") < lightmap_update.index("assets.lightmap = replacement;") < lightmap_update.index("self.lightmap_valid = true;", lightmap_update.index("assets.lightmap = replacement;"))
        and "lightmap_valid = false" not in lightmap_update
        and "lightmap_valid = false" not in runtime
    ),
    "SmartF3 present-mode and lightmap consumers use optional backend capabilities": (
        "super::super::GameRendererBackend::present_mode_label(r)" in smartf3_fps
        and "super::super::GameRendererBackend::lightmap_pixels(r)" in smartf3
        and "&& let Some(pixels) = super::super::GameRendererBackend::lightmap_pixels(r)" in smartf3
        and all(marker not in smartf3_fps for marker in ("r.config.present_mode", "wgpu::PresentMode"))
        and "&r.lightmap_pixels" not in smartf3
        and "GameRendererBackend::diagnostics" not in smartf3_fps
    ),
    "GameRendererBackend exposes optional shader-pass timing with honest GLES2 absence": (
        "fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>;" in backend_trait
        and "Some(Renderer::shader_pass_times(self))" in wgpu_impl
        and "fn shader_pass_times(&self) -> Option<Vec<(String, f32)>> { None }" in gles2_backend
    ),
    "SmartF3 System Specs uses the same backend identity snapshot": (
        "super::super::GameRendererBackend::system_info(r, false)" in smartf3_system
        and "r.info" not in smartf3_system
    ),
    "SmartF3 performance and shader timing use backend capabilities": (
        "super::super::GameRendererBackend::indirect_draws(r)" in smartf3_rendering
        and "super::super::GameRendererBackend::shader_pass_times(r)" in smartf3_rendering
        and all(marker in smartf3_rendering for marker in (
            "Ok(true) => \"multidrawindirect\"", "Ok(false) => \"naive\"", "Err(_) => \"unknown\"",
        ))
        and "r.multi_draw" not in smartf3_rendering
        and "r.shader_pass_times()" not in smartf3_rendering
    ),
    "WGPU adapter identity preserves existing vendor, backend, driver, device type and HDR line": all(
        marker in wgpu_impl for marker in (
            "fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo",
            "vendor: Some(self.info.vendor)", "format!(\"{:?}\", self.info.backend)",
            "self.info.driver_info", "wgpu::DeviceType::IntegratedGpu",
            "hdr_line: include_hdr.then(|| Renderer::hdr_line(self))",
        )
    ),
    "GLES2 adapter identity reports only known GPU/backend fields": (
        "fn system_info(&self, _include_hdr: bool) -> GameRendererSystemInfo" in gles2_backend
        and "RenderBackend::backend_info(self)" in gles2_backend
        and "gpu: Some(info.name)" in gles2_backend
        and "backend: Some(info.backend_name)" in gles2_backend
        and "..GameRendererSystemInfo::default()" in gles2_backend
    ),
    "WGPU diagnostics preserve the existing allocator, adapter, draw and LOD measurements": all(
        marker in wgpu_impl
        for marker in (
            "self.device.generate_allocator_report()", "self.info.vendor", "self.info.driver_info",
            "self.config.present_mode", "self.drawn_sections", "self.section_draw_calls",
            "self.terrain_pass_draws", "self.culled_sections()", "self.uploaded_bytes",
            "self.section_vertex_bytes()", "self.lod_quads()", "self.lod_levels()",
        )
    ),
    "WGPU diagnostics preserve Android performance timing and GPU-stage telemetry": all(
        marker in wgpu_impl for marker in (
            "self.last_wait.as_secs_f32() * 1000.0",
            "self.device.features().contains(wgpu::Features::TIMESTAMP_QUERY_INSIDE_ENCODERS)",
            "self.gpu_stage_distributions()", "self.gpu_stage_times()",
        )
    ) and all(marker in game for marker in (
        "wait_ms: Option<f32>", "gpu_encoder_timestamps_supported: Option<bool>",
        "gpu_stage_distributions: Option<Vec<(&'static str, f32, f32, f32, usize)>>",
        "gpu_stages: Option<Vec<(&'static str, f32, f32, usize)>>",
    )),
    "Android performance context uses the optional backend snapshot without direct WGPU reads": (
        "super::GameRendererBackend::diagnostics(r)" in performance_context
        and all(marker in performance_context for marker in (
            "diagnostics.gpu_stage_distributions", "diagnostics.gpu_stages",
            "diagnostics.gpu_encoder_timestamps_supported", "diagnostics.gpu_allocated_bytes",
            "diagnostics.gpu_reserved_bytes", "diagnostics.wait_ms",
        ))
        and all(marker not in performance_context for marker in (
            "r.device.", "r.info.", "r.config.", "r.section_vertex_bytes()",
            "r.world_render_size()", "r.last_wait", "r.gpu_stage_distributions()",
            "r.gpu_stage_times()", "r.section_draw_calls", "r.drawn_sections",
            "r.resident_sections()", "r.uploaded_bytes",
        ))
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
    "Shader-pack input preflight precedes WGPU atlas allocation and queue submission": "GameRendererBackend::shader_packs_supported(renderer)" in shader_inputs and shader_inputs.index("shader_packs_supported") < shader_inputs.index("GameRendererBackend::pack_inputs(renderer)") and shader_packs.index("GameRendererBackend::shader_pack_builder(renderer)", shader_packs.index("pub(super) fn shader_pack_inputs(")) < shader_packs.index("build_shader_pack(prepared.post, table)"),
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

# Keep the WGPU owner concrete while direct WGPU-only Game services remain.
if "renderer: Option<Renderer>" not in game_owner or "renderer: Option<Box<dyn GameRendererBackend>>" in game_owner:
    failed.append("Game must keep its concrete WGPU owner until all legacy consumers are migrated")
    print("FAIL: Game must keep its concrete WGPU owner until all legacy consumers are migrated")
else:
    print("PASS: Game keeps its concrete WGPU owner while the backend contract is prepared")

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
preflight = finish.find("Gles2GameBackend::initialize_runtime_world_assets(")
consume = finish.find("self.options.take()")
start_game = finish.find("start_game(")
runtime_take = finish.find("self.gles2.take()")
native_handoff = finish.find("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))")
wgpu_fallback = finish.find('#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());')
desktop_handoff = finish.find("game.renderer = renderer;")
android_handoff = finish.find("game.renderer = None;")
if not (0 <= preflight < consume < start_game < runtime_take < native_handoff):
    failed.append("Loading::finish must initialize the Runtime before state consumption and transfer it once after start_game")
    print("FAIL: Loading::finish does not preserve single-owner Runtime ordering")
elif wgpu_fallback < 0 or desktop_handoff < wgpu_fallback or android_handoff < 0:
    failed.append("Loading::finish must preserve desktop WGPU and isolate Android GLES2 ownership")
    print("FAIL: Loading::finish does not cfg-isolate the desktop WGPU and Android GLES2 owners")
elif '#[cfg(not(target_os = "android"))]\n        {' in finish:
    failed.append("Loading::finish shared startup remains hidden behind a desktop-only cfg block")
    print("FAIL: Loading::finish shared startup remains hidden behind a desktop-only cfg block")
else:
    print("PASS: Loading::finish initializes and transfers one EGL Runtime after start_game; desktop WGPU remains intact")

if failed:
    raise SystemExit("Game renderer object boundary is incomplete: " + "; ".join(failed))
print("PASS: backend contract and WGPU adapter are installed; Android Game receives the event-thread GLES2 owner.")
