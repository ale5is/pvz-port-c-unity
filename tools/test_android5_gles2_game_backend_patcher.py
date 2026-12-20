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
        clouds = target / "crates/horizon-client-render/src/clouds.rs"
        native_rs = target / "crates/horizon-android/gles2_native.rs"
        backend = target / "crates/horizon-client/src/android/gles2_game_backend.rs"
        runtime_adapter = target / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs"
        game.parent.mkdir(parents=True)
        egl.parent.mkdir(parents=True)
        gfx.parent.mkdir(parents=True)
        clouds.parent.mkdir(parents=True, exist_ok=True)
        native_rs.parent.mkdir(parents=True, exist_ok=True)
        backend.parent.mkdir(parents=True, exist_ok=True)
        game.write_text("""trait GameRendererBackend {
    fn screen_size(&self) -> [u32; 2];
    fn matches_sprite_layout(&self, layers: u32) -> bool;
    fn set_world_assets(
        &mut self,
        pack: &PackResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
    ) -> Result<(), horizon_render_api::RenderBackendError>;
    fn update_occlusion(
        &mut self,
        camera: [f64; 3],
        distance: f32,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::update_native_occlusion(
            self, generation, camera, distance,
        )
    }
    fn camera_frustum(&self);
    fn display_changed(&mut self) -> bool;
    fn wants_water_plane(&self) -> bool;
    fn set_pass_timing(&mut self, on: bool);
    fn native_shadow(&self) -> bool;
    fn invalidate_menu_blur(&mut self);
    fn has_cached_menu_blur(&self, radius: f32) -> bool;
    fn set_detailed_gpu_timing(&mut self, enabled: bool);
    fn visible_block_entities(&self, fade_seconds: f32) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_>;
    fn block_entity_revision(&self) -> u64;
    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));
    fn apply_ui_settings(&mut self, settings: &Settings, path: &std::path::Path);
    fn render_game_frame(&mut self, _gamma: f32, _fullbright: bool, _size: [u32; 2]);
}
impl GameRendererBackend for Renderer {
    fn screen_size(&self) -> [u32; 2] { Renderer::screen_size(self) }
    fn matches_sprite_layout(&self, layers: u32) -> bool { Renderer::matches_sprite_layout(self, layers) }
    fn set_world_assets(&mut self, pack: &PackResources, prepared: Option<horizon_client_render::gfx::PreparedTextures>) -> Result<(), horizon_render_api::RenderBackendError> { Renderer::set_world_assets(self, pack, prepared) }
    fn display_changed(&mut self) -> bool { Renderer::display_changed(self) }
    fn wants_water_plane(&self) -> bool { Renderer::wants_water_plane(self) }
    fn set_pass_timing(&mut self, on: bool) { Renderer::set_pass_timing(self, on) }
    fn native_shadow(&self) -> bool { Renderer::native_shadow(self) }
    fn invalidate_menu_blur(&mut self) { Renderer::invalidate_menu_blur(self) }
    fn has_cached_menu_blur(&self, radius: f32) -> bool { Renderer::has_cached_menu_blur(self, radius) }
    fn set_detailed_gpu_timing(&mut self, enabled: bool) { Renderer::set_detailed_gpu_timing(self, enabled) }
    fn visible_block_entities(&self, fade_seconds: f32) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> { Box::new(Renderer::visible_block_entities(self, fade_seconds)) }
    fn block_entity_revision(&self) -> u64 { Renderer::block_entity_revision(self) }
    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32)) {
        for (position, state) in Renderer::block_entities(self) { visitor(position, *state); }
    }
}
let _ = (self.settings.gamma, self.settings.extras.fullbright,);
""", encoding="utf-8")
        egl.write_text("""struct CachedSection {
    sprite_layers: Vec<u16>,
    block_entities: Vec<([i32; 3], u32)>,
    uploaded_at: std::time::Instant,
}
fn section_recovery_size(
    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,
) {}
fn draw_sections(chunk_fade_ms: u64, _other: bool) {}
struct Gles2CloudVertex;
fn pavo_gles2_prepare_clouds() {}
fn pavo_gles2_draw_clouds() {}
pub(crate) struct FrameV1Clouds;
pub(crate) fn decode_frame_v1_clouds() {}
impl Gles2NativeRenderer {
    pub(crate) fn prepare_clouds(&mut self) {}
    pub(crate) fn draw_clouds(&mut self) {}
}
struct Runtime {
    cloud_mesh: horizon_client_render::clouds::Gles2Mesh,
    cloud_vbo: horizon_client_render::clouds::CloudVboResidency,
    cloud_texture: (u32, u32, Vec<bool>),
    cached_sections: std::collections::HashMap<[i32; 3], CachedSection>,
    block_entity_revision: u64,
}
impl Runtime {
    fn window_generation(&self) -> WindowGeneration { todo!() }
    fn upload_frame_hud(&mut self, frame: &HudFrame, framebuffer_size: [u32; 2]) -> Result<(), String> {
        self.renderer.draw_hud(frame, framebuffer_size)?;
        Ok(())
    }
    fn render_game_frame(&mut self, generation: WindowGeneration, frame_hud: HudFrame, framebuffer_size: [u32; 2]) -> Result<(), String> {
        self.draw_hud(generation, &frame_hud, framebuffer_size)?;
        Ok(())
    }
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
    pub(crate) fn visible_block_entities(&self, _fade_seconds: f32) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(self.cached_sections.values().flat_map(|section| section.block_entities.iter()))
    }
    pub(crate) fn block_entity_revision(&self) -> u64 { self.block_entity_revision }
    pub(crate) fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32)) {
        visit_cached_block_entities(self.cached_sections.values(), visitor);
    }
    fn retain_block_entities(&mut self, mesh: &SectionMesh) {
        let _ = mesh.block_entities.len();
        let mut block_entities = Vec::new();
        let _ = block_entities.try_reserve_exact(mesh.block_entities.len());
    }
    fn render_sections(&mut self, frame: &Frame) {
        let _cloud_texture_default = Runtime {
            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),
            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),
            cloud_texture: (0, 0, Vec::new()),
        };
        let frame_detail_distance = 0.0;
        let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;
        let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;
        self.draw_sections(frame_section_distance, chunk_fade_ms, true, false);
        self.draw_sections(frame_section_distance, chunk_fade_ms, false, true);
        let radius = horizon_client_render::clouds::radius_cells(12);
        let _ = horizon_client_render::clouds::cells(radius).count();
        let frame_clouds = super::gles2_native::decode_frame_v1_clouds(field, &mut self.cloud_texture)?;
        let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;
        self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {
            self.renderer.prepare_clouds(&self.cloud_mesh.vertices)
        })?;
        let frame_fog_data = None;
        let cloud_fog_end = frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end);
        self.renderer.draw_clouds(&mvp, &uniform.offset, &uniform.colors, &white_uv, cloud_fog_end)?;
    }
}
impl Drop for Runtime {
}
fn visit_cached_block_entities<'a>(sections: impl Iterator<Item = &'a CachedSection>, visitor: &mut dyn FnMut(&[i32; 3], u32)) {
    for section in sections { for (position, state) in &section.block_entities { visitor(position, *state); } }
}
""", encoding="utf-8")
        gfx.write_text("mod occlusion;\n/// Vanilla's `Projection`:\n", encoding="utf-8")
        clouds.write_text("""pub(crate) struct Uniform {
    offset: [f32; 4],
    colors: [[f32; 4]; 4],
}
pub(crate) struct Mesh {
    key: Option<MeshKey>,
    pub vertices: Vec<crate::mesher::Vertex>,
}
#[cfg(test)]
mod tests {
}
""", encoding="utf-8")
        native_rs.write_text("""type Gles2CloudVertex = horizon_client_render::clouds::Gles2Vertex;
fn pavo_gles2_prepare_clouds() {}
fn pavo_gles2_draw_clouds() {}
pub(crate) struct FrameV1Clouds;
pub(crate) fn decode_frame_v1_clouds() {}
impl Gles2NativeRenderer {
    pub(crate) fn prepare_clouds(&mut self) {}
    pub(crate) fn draw_clouds(&mut self) {}
}
""", encoding="utf-8")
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
        require("pub mod occlusion;" in gfx.read_text(encoding="utf-8"),
                "Horizon's exact cave-occlusion graph was not exposed to the native Runtime")
        require("cloud_vertices" not in egl_text,
                "GLES2 Runtime must not retain a duplicate expanded cloud staging vector")
        for marker in (
            "block_entity_revision: u64,",
            "pub(crate) fn block_entity_revision(&self) -> u64",
            "pub(crate) fn visit_block_entities(",
            "visit_cached_block_entities(self.cached_sections.values(), visitor);",
        ):
            require(marker in egl_text, "GLES2 Runtime block-entity residency missing " + marker)

        backend = backend.read_text(encoding="utf-8")
        runtime = runtime_adapter.read_text(encoding="utf-8")
        clouds_text = clouds.read_text(encoding="utf-8")
        for marker in (
            "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>",
            "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh>",
            "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh>",
            "impl GameRendererBackend for Gles2GameBackend",
            "fn sprite_layout_matches(&self, layers: u32) -> bool",
            "std::result::Result<(), horizon_render_api::RenderBackendError>",
            "fn window_generation(&self)",
            "fn visible_block_entities(",
            "self.runtime.visible_block_entities(fade_seconds)",
            "fn block_entity_revision(&self) -> u64",
            "self.runtime.block_entity_revision()",
            "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32))",
            "self.runtime.visit_block_entities(visitor)",
            ".resume(generation, &self.window)",
            ".render_game_frame(\n                frame,\n                hud,\n                atlas,\n                gamma,\n                fullbright,\n                self.animated_textures,\n                framebuffer_size,",
            "pub(crate) fn initialize_world_assets(",
            "&pack.render.pixels,",
            "&INITIAL_LIGHTMAP,",
            "32768.0,",
            "&pack.render.animations,",
            "layout.min_y(), layout.sections() as u32",
            "NativeTerrainStreamBackend::update_native_occlusion(",
            "drawn_sections: None,",
            "last_encode_ns: 0,",
            "backend_name: self.backend_name(),",
            "integrated_gpu: true,",
            "is_gles: true,",
            "is_vulkan: false,",
        ):
            require(marker in backend, "GLES2 Game adapter template missing " + marker)
        require(
            ") -> Result<(), horizon_render_api::RenderBackendError>" not in backend,
            "GLES2 native trait implementations must use the explicit RenderBackend Result type",
        )
        require(
            all(marker not in backend for marker in (
                "sprite_animation_states", "animate_block_textures", "frame.ticks",
            )),
            "Terrain sprite animation must be owned by Runtime and consume Frame v1 field63",
        )
        for marker in (
            "pub(crate) fn is_suspended(&self)",
            "pub(crate) fn render_game_frame(",
            "prepare_frame_v1_template(",
            "gamma: f32,",
            "fullbright: bool,",
            "frame.environment_fog.map(|(start, end)| [start, end])",
            "self.render_terrain_and_hud(",
        ):
            require(marker in runtime, "GLES2 Runtime adapter template missing " + marker)
        for marker in (
            "pub struct Uniform {", "pub offset: [f32; 4],", "pub colors: [[f32; 4]; 4],",
            "pub struct Mesh {", "pub struct Gles2Vertex {", "pub struct Gles2Mesh {",
            "pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;",
            "pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;",
            "pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;",
            "pub fn prepare(&mut self, input: &Input<'_>) -> Result<(bool, Uniform), String>",
            "let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);",
            "key.radius = (effective_range * 16 + 11) / 12;",
            "vertex_count > MAX_NATIVE_CLOUD_VERTICES",
            "compact_gles2_cloud_geometry_matches_upstream_fast_and_fancy_meshes",
            "range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets",
            "compact_gles2_cloud_mesh_rejects_camera_cells_that_overflow_neighbour_coordinates",
        ):
            require(marker in clouds_text, "Cloud CPU mesh API was not exposed: " + marker)
        require("frame.gamma" not in runtime and "frame.fullbright" not in runtime,
                "Runtime adapter must use live Game settings, not nonexistent Frame fields")

    print("Android 5 GLES2 Game backend patcher fixture and idempotence: PASS")


if __name__ == "__main__":
    main()
