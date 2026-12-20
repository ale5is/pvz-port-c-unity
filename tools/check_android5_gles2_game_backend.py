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
game_patcher = (Path(__file__).resolve().parents[1] / "patches/horizon-078/renderer-gles2-game-backend.py").read_text(encoding="utf-8")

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
    (game, "fn matches_sprite_layout(&self, layers: u32) -> bool;", "backend sprite-layout capability"),
    (game, "fn set_world_assets(\n        &mut self,\n        pack: &PackResources,", "backend CPU world-asset installation"),
    (game, "fn update_occlusion(\n        &mut self,\n        camera: [f64; 3],", "generation-aware backend occlusion update"),
    (render_api, "fn metrics(&self) -> RendererMetrics;", "backend-neutral metrics snapshot"),
    (render_api, "fn take_gpu_times(&mut self) -> Vec<f32>", "backend-neutral GPU sample drain"),
    (render_api, "fn take_latest_gpu_time(&mut self) -> Option<f32>", "backend-neutral latest GPU sample"),
    (render_api, "fn request_screenshot(", "backend-neutral screenshot request capability"),
    (game, "fn apply_ui_settings(", "backend UI settings hook"),
    (game, "fn visible_block_entities(", "GameRendererBackend block-entity iterator"),
    (game, "Renderer::visible_block_entities(self, fade_seconds)", "WGPU block-entity iterator adapter"),
    (game, "fn block_entity_revision(&self) -> u64;", "resident block-entity revision contract"),
    (game, "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));", "allocation-free block-entity visitor contract"),
    (game, "Renderer::block_entity_revision(self)", "WGPU block-entity revision adapter"),
    (game, "Renderer::block_entities(self)", "WGPU resident block-entity visitor adapter"),
    (game, "Renderer::screen_size(self)", "WGPU screen-size adapter"),
    (game, "Renderer::display_changed(self)", "WGPU display-change adapter"),
    (game, "Renderer::wants_water_plane(self)", "WGPU water-plane adapter"),
    (game, "Renderer::set_pass_timing(self, on)", "WGPU pass-timing adapter"),
    (game, "Renderer::native_shadow(self)", "WGPU native-shadow adapter"),
    (game, "Renderer::invalidate_menu_blur(self)", "WGPU blur invalidation adapter"),
    (game, "Renderer::has_cached_menu_blur(self, radius)", "WGPU blur cache adapter"),
    (game, "Renderer::set_detailed_gpu_timing(self, enabled)", "WGPU detailed timing adapter"),
    (game, "Renderer::matches_sprite_layout(self, layers)", "WGPU sprite-layout compatibility adapter"),
    (game, "Renderer::set_world_assets(\n            self,\n            &assets.pixels,", "WGPU world-asset installation adapter"),
    (egl, 'include!("gles2_game_runtime_adapter.rs");', "Runtime adapter include"),
    (backend, "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>", "borrowed Frame implementation"),
    (backend, "drawn_sections: None,", "honest unsupported visibility metric"),
    (backend, "last_encode_ns: 0,", "honest unsupported GPU encode timing"),
    (backend, "backend_name: self.backend_name(),", "native backend identity label"),
    (backend, "integrated_gpu: true,", "mobile integrated GPU capability"),
    (backend, "is_gles: true,", "native GLES backend capability"),
    (backend, "is_vulkan: false,", "native GLES is not Vulkan"),
    (backend, "fn recreate(\n        &mut self,\n        window: Arc<Window>,", "native GLES backend recreation capability"),
    (backend, "super::gles2_egl::Runtime::new(&window)", "native EGL context recreation"),
    (backend, "self.runtime.suspend(generation)", "native Runtime suspension before backend replacement"),
    (backend, "self.runtime.resume(generation, &self.window)", "native Runtime rollback after backend replacement failure"),
    (backend, "GameRendererBackend::configure_hud(self, &gui.atlas)", "HUD atlas restoration after native Runtime rollback"),
    (backend, "fn resource_pack_reload_supported(&self) -> bool", "native resource-pack reload policy"),
    (backend, "impl GameSplitBackend for Gles2GameBackend {}", "native split-screen rejection through defaults"),
    (backend, "fn display_changed(&mut self) -> bool", "native display-change implementation"),
    (backend, "fn wants_water_plane(&self) -> bool", "native water-plane capability"),
    (backend, "fn set_pass_timing(&mut self, _on: bool)", "native timing implementation"),
    (backend, "fn native_shadow(&self) -> bool", "native shadow capability"),
    (backend, "fn invalidate_menu_blur(&mut self)", "native menu blur invalidation"),
    (backend, "fn has_cached_menu_blur(&self, _radius: f32) -> bool", "native menu blur cache query"),
    (backend, "fn set_detailed_gpu_timing(&mut self, _enabled: bool)", "native detailed timing control"),
    (backend, "fn apply_ui_settings(", "native UI settings hook"),
    (backend, "fn window_generation(&self) -> horizon_render_api::WindowGeneration", "object-safe current EGL generation accessor"),
    (backend, "fn visible_block_entities(", "object-safe block-entity iterator"),
    (backend, "self.runtime.visible_block_entities(fade_seconds)", "native block-entity residency adapter"),
    (backend, "fn block_entity_revision(&self) -> u64", "native block-entity revision adapter"),
    (backend, "self.runtime.block_entity_revision()", "native block-entity revision forwarding"),
    (backend, "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32))", "native allocation-free block-entity visitor"),
    (backend, "self.runtime.visit_block_entities(visitor)", "native resident block-entity visitor forwarding"),
    (backend, "pub(crate) fn initialize_world_assets(", "native world atlas initialization"),
    (backend, "fn matches_sprite_layout(&self, _layers: u32) -> bool", "native in-place atlas-layout capability"),
    (backend, "fn set_world_assets(\n        &mut self,\n        pack: &PackResources,", "native backend world-asset operation"),
    (backend, "self.initialize_world_assets(pack)", "native block-atlas reinitialization"),
    (backend, "fn update_occlusion(\n        &mut self,\n        camera: [f64; 3],", "native Game occlusion adapter"),
    (backend, "NativeTerrainStreamBackend::update_native_occlusion(", "generation-scoped GLES2 occlusion update"),
    (backend, "&pack.render.pixels,", "live block atlas pixel handoff"),
    (backend, "pack.render.texture_layers", "live block atlas layer count"),
    (backend, "&INITIAL_LIGHTMAP,", "initial lightmap for pre-frame Runtime setup"),
    (backend, "32768.0,", "native terrain UV fixed-point scale"),
    (backend, "&pack.render.animations,", "resource-pack animation metadata handoff to Runtime"),
    (backend, "layout.min_y(), layout.sections() as u32", "public ColumnLayout accessors for native world layout"),
    (backend, ".render_game_frame(\n                frame,\n                hud,\n                atlas,\n                gamma,\n                fullbright,\n                self.animated_textures,\n                framebuffer_size,", "native Game frame dispatch"),
    (egl, "sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,", "CachedAssets animation metadata ownership"),
    (egl, "sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker,", "Runtime animation tracker ownership"),
    (egl, "sprite_animation_updates: Vec<horizon_client_render::gles2_terrain::AnimatedSpriteUpdate>,", "reusable animation update staging"),
    (egl, "cached_animations.extend_from_slice(sprite_animations);", "resource-pack animation definitions copied into recovery-owned assets"),
    (egl, "sprite_animations: cached_animations,", "cached animation definitions installed with the atlas"),
    (egl, "decode_frame_v1_u64(native_frame_fields.field(63)?, 63)", "validated full-width Frame v1 tick decode"),
    (egl, "self.sprite_animation_tracker.collect_updates(", "vanilla tick animation evaluation"),
    (egl, "self.update_atlas_layer(generation, update.layer, &update.pixels)", "owner-thread animated atlas upload"),
    (egl, "self.sprite_animation_tracker.abort_updates();", "failed upload retry semantics"),
    (egl, "self.sprite_animation_tracker.commit_updates();", "successful batch acknowledgement"),
    (egl, "if animated_textures {\n            self.update_sprite_animations(frame_ticks)?;\n        }", "live animated-texture setting and Frame tick dispatch"),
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
if '"pub mod occlusion;\\n"' not in game_patcher or "Expose Horizon's exact cave-occlusion graph to the native Runtime" not in game_patcher:
    raise SystemExit("GLES2 Game backend patcher must expose the exact upstream Occlusion implementation")

if "frame.gamma" in runtime_adapter or "frame.fullbright" in runtime_adapter:
    raise SystemExit("Runtime frame adapter reads gamma/fullbright from nonexistent Frame fields")
if "Send" in backend or "Sync" in backend:
    raise SystemExit("GLES2 Game backend must remain event-thread-owned without Send/Sync bounds")
if "fn lod_distance_capped(&self, distance: u32)" in backend:
    raise SystemExit("GLES2 Game backend must inherit LOD policy from RenderBackend, not implement a duplicate GameRendererBackend method")
finish_start = game.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game.find("enum App {", finish_start)
finish = game[finish_start:finish_end] if finish_start >= 0 and finish_end > finish_start else ""
consume = finish.find("self.options.take()")
runtime_take = finish.find("self.gles2.take()")
boxed_renderer = finish.find("let renderer: Box<dyn GameRendererBackend>")
handoff = finish.find("game.renderer = Some(renderer);")
wgpu_fallback = finish.find("Box::new(build_wgpu_renderer!())")
game_handoff = finish.find("game.renderer = Some(renderer);")
guard = finish.find("Game still lacks the complete native Frame pass graph")
if (consume < 0 or runtime_take < 0 or boxed_renderer < 0
        or wgpu_fallback < 0 or handoff < 0 or game_handoff < handoff
        or guard < 0 or guard > runtime_take or guard > consume
        or "renderer.wait_idle();" not in finish
        or "renderer.suspend_surface();" not in finish
        or "RenderBackend::recreate_surface(previous)" not in finish
        or "drop(backend);" not in finish
        or finish.find("drop(backend);") > finish.find("Box::new(build_wgpu_renderer!())")
        or "drop(self.prepared_renderer.take())" not in finish):
    raise SystemExit("Loading::finish must retain the fail-closed Frame-graph guard before the staged EGL Runtime transfer")
if "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh>" not in backend:
    raise SystemExit("GLES2 wrapper does not forward native terrain operations")
if "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh>" not in backend:
    raise SystemExit("GLES2 wrapper does not forward native LOD operations")
terrain_api = (root / "crates/horizon-client-render/src/gles2_terrain.rs").read_text(encoding="utf-8")
for marker in (
    "pub struct AnimatedSpriteUpdate {",
    "pub struct Gles2SpriteAnimationTracker {",
    "let blend = animation.blend(tick);",
    "active_layers.binary_search(&animation.layer).is_ok()",
    "pub fn commit_updates(&mut self)",
    "pub fn abort_updates(&mut self)",
    "blend_animation_rgba_into(&mut update.pixels, current, next, blend.millis)?;",
):
    if marker not in terrain_api:
        raise SystemExit("GLES2 terrain animation CPU adapter is missing: " + marker)
for marker in (
    "pub(crate) fn active_animated_layers(&self) -> Vec<u32>",
    "fn window_generation(&self) -> WindowGeneration",
    "self.renderer.draw_hud(frame, framebuffer_size)?;",
    "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
    "chunk_fade_ms: u64,",
    "let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;",
    "let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;",
    "frame_section_distance, chunk_fade_ms, true, false",
    "frame_section_distance, chunk_fade_ms, false, true",
    "cloud_mesh: horizon_client_render::clouds::Gles2Mesh",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),",
    "cloud_texture: (u32, u32, Vec<bool>)",
    "let frame_clouds = super::gles2_native::decode_frame_v1_clouds(",
    "let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;",
    "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
    "self.renderer.prepare_clouds(&self.cloud_mesh.vertices)",
    "})?;",
    "self.renderer.draw_clouds(",
    "frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end)",
    "pub(crate) fn visible_block_entities(",
    "block_entity_revision: u64,",
    "block_entity_revision: 0,",
    "fn next_block_entity_revision(current: u64) -> Result<u64, String>",
    "fn visit_cached_block_entities<'a>(",
    "pub(crate) fn block_entity_revision(&self) -> u64",
    "pub(crate) fn visit_block_entities(",
    "visit_cached_block_entities(self.cached_sections.values(), visitor);",
    "self.block_entity_revision = next_block_entity_revision;",
    "self.block_entity_revision = revision;",
    "section.block_entities.iter()",
    "uploaded_at: std::time::Instant",
    "section.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "tile.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "retiring_lods.values()",
    "sprite_layers: Vec<u16>",
    "fn section_recovery_size(\n    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,\n)",
    "fn lod_recovery_size(solid: usize, translucent: usize, sprite_layers: usize)",
    "mesh.sprite_layers.len()",
    "sprite_layers.try_reserve_exact(mesh.sprite_layers.len())",
    "mesh.block_entities.len()",
    "block_entities.try_reserve_exact(mesh.block_entities.len())",
    "block_entities: Vec<([i32; 3], u32)>",
):
    if marker not in egl:
        raise SystemExit("GLES2 Runtime HUD/frame path is missing: " + marker)
native_rs = (root / "crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
for marker in (
    "type Gles2CloudVertex = horizon_client_render::clouds::Gles2Vertex;",
    "fn pavo_gles2_prepare_clouds(",
    "fn pavo_gles2_draw_clouds(",
    "pub(crate) fn prepare_clouds(",
    "pub(crate) fn draw_clouds(",
    "pub(crate) struct FrameV1Clouds",
    "pub(crate) fn decode_frame_v1_clouds(",
):
    if marker not in native_rs:
        raise SystemExit("GLES2 native cloud FFI is missing " + marker)
gfx = (root / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
if "pub fn camera_frustum_for_screen(" not in gfx:
    raise SystemExit("WGPU/GLES2 shared CPU camera-frustum helper is missing")
clouds_api = (root / "crates/horizon-client-render/src/clouds.rs").read_text(encoding="utf-8")
for marker in (
    "pub struct Uniform {", "pub offset: [f32; 4],", "pub colors: [[f32; 4]; 4],",
    "pub struct Mesh {", "pub struct Gles2Vertex {", "pub struct Gles2Mesh {",
    "pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;",
    "pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;",
    "pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;",
    "pub fn prepare(&mut self, input: &Input<'_>) -> Result<(bool, Uniform), String>",
    "let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);",
    "key.radius = (effective_range * 16 + 11) / 12;",
    "cell_count > MAX_NATIVE_CLOUD_CELLS",
    "vertex_count > MAX_NATIVE_CLOUD_VERTICES",
    "range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets",
):
    if marker not in clouds_api:
        raise SystemExit("Native GLES2 cloud mesh API is missing " + marker)

print("Android 5 GLES2 Game backend adapter contract: OK (boxed Game owner and live Runtime handoff)")
