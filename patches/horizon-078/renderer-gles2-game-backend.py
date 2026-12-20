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
runtime_adapter = ROOT / "crates/horizon-client/src/android/gles2_game_runtime_adapter.rs"
gfx = ROOT / "crates/horizon-client-render/src/gfx.rs"
clouds = ROOT / "crates/horizon-client-render/src/clouds.rs"
native_rs = ROOT / "crates/horizon-android/gles2_native.rs"
if not game.is_file() or not egl.is_file() or not gfx.is_file() or not clouds.is_file() or not native_rs.is_file():
    raise SystemExit("Game/Runtime sources are missing; run renderer-game-object.py and GLES2 native build first")

gfx_source = gfx.read_text(encoding="utf-8")
gfx_source = once(
    gfx_source,
    "mod occlusion;\n",
    "pub mod occlusion;\n",
    "Expose Horizon's exact cave-occlusion graph to the native Runtime",
)
gfx.write_text(gfx_source, encoding="utf-8")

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

gles2_backend_template = (HERE / "game/gles2_game_backend.rs").read_text(encoding="utf-8")
for marker in (
    "fn resource_pack_reload_supported(&self) -> bool",
    "prepared: Option<horizon_client_render::gfx::PreparedTextures>",
    "let generation = self.runtime.window_generation();",
    "self.runtime.suspend(generation)",
    "self.runtime.resume(generation, &self.window)",
    "GameRendererBackend::configure_hud(self, &gui.atlas)",
    "impl GameSplitBackend for Gles2GameBackend {}",
):
    if marker not in gles2_backend_template:
        raise SystemExit("GLES2 Game backend template is missing polymorphic lifecycle capability: " + marker)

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
    "fn matches_sprite_layout(&self, layers: u32) -> bool;",
    "fn set_world_assets(\n        &mut self,\n        pack: &PackResources,",
    "fn update_occlusion(\n        &mut self,\n        camera: [f64; 3],",
    "NativeTerrainStreamBackend::update_native_occlusion(",
    "fn visible_block_entities(",
    "fn block_entity_revision(&self) -> u64;",
    "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));",
    "Renderer::block_entity_revision(self)",
    "Renderer::block_entities(self)",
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
    "Renderer::visible_block_entities(self, fade_seconds)",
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
    "block_entity_revision: u64,",
    "pub(crate) fn block_entity_revision(&self) -> u64",
    "pub(crate) fn visit_block_entities(",
    "visit_cached_block_entities(self.cached_sections.values(), visitor);",
    "section.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "tile.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "retiring_lods.values()",
    "fn window_generation(&self) -> WindowGeneration",
    "self.renderer.draw_hud(frame, framebuffer_size)?;",
    "chunk_fade_ms: u64,",
    "let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;",
    "let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;",
    "frame_section_distance, chunk_fade_ms, true, false",
    "frame_section_distance, chunk_fade_ms, false, true",
    "cloud_mesh: horizon_client_render::clouds::Gles2Mesh",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency",
    "cloud_texture: (u32, u32, Vec<bool>)",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default()",
    "cloud_texture: (0, 0, Vec::new())",
    "let frame_clouds = super::gles2_native::decode_frame_v1_clouds(",
    "let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;",
    "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
    "self.renderer.prepare_clouds(&self.cloud_mesh.vertices)",
    "})?;",
    "self.renderer.draw_clouds(",
    "frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end)",
    "pub(crate) fn visible_block_entities(",
    "section.block_entities.iter()",
    "uploaded_at: std::time::Instant",
    "mesh.block_entities.len()",
    "block_entities.try_reserve_exact(mesh.block_entities.len())",
    "block_entities: Vec<([i32; 3], u32)>",
    "fn section_recovery_size(\n    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,\n)",
):
    if marker not in egl_source:
        raise SystemExit("GLES2 Runtime sprite-animation residency support is missing " + marker)
runtime_adapter_source = runtime_adapter.read_text(encoding="utf-8")
for marker in (
    "let animated_hud_ticks = if animated_textures { frame.ticks } else { 0 };",
    "animated_hud_ticks,",
    "self.render_terrain_and_hud(",
    "animated_textures: bool,",
):
    if marker not in runtime_adapter_source:
        raise SystemExit("GLES2 Runtime adapter animation/frame handoff is missing " + marker)
egl_source = once(
    egl_source,
    "impl Drop for Runtime {",
    'include!("gles2_game_runtime_adapter.rs");\n\nimpl Drop for Runtime {',
    "Runtime adapter insertion",
)
egl.write_text(egl_source, encoding="utf-8")

native_rs_source = native_rs.read_text(encoding="utf-8")
for marker in (
    "type Gles2CloudVertex = horizon_client_render::clouds::Gles2Vertex;",
    "fn pavo_gles2_prepare_clouds(",
    "fn pavo_gles2_draw_clouds(",
    "pub(crate) fn prepare_clouds(",
    "pub(crate) fn draw_clouds(",
    "pub(crate) struct FrameV1Clouds",
    "pub(crate) fn decode_frame_v1_clouds(",
):
    if marker not in native_rs_source:
        raise SystemExit("GLES2 native cloud FFI is missing " + marker)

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

clouds_source = clouds.read_text(encoding="utf-8")
clouds_source = once(clouds_source, "pub(crate) struct Uniform {", "pub struct Uniform {", "public cloud uniform type")
clouds_source = once(clouds_source, "    offset: [f32; 4],", "    pub offset: [f32; 4],", "public cloud offset")
clouds_source = once(clouds_source, "    colors: [[f32; 4]; 4],", "    pub colors: [[f32; 4]; 4],", "public cloud face palette")
clouds_source = once(clouds_source, "pub(crate) struct Mesh {", "pub struct Mesh {", "public cached cloud mesh")
for marker in ("pub struct Uniform {", "pub offset: [f32; 4],", "pub colors: [[f32; 4]; 4],", "pub struct Mesh {", "pub vertices: Vec<crate::mesher::Vertex>,"):
    if marker not in clouds_source:
        raise SystemExit("Cloud mesh API is missing " + marker)
native_cloud_mesh = """/// Compact cloud geometry for GLES2. It keeps only position and face shade,
/// avoiding the much larger generic entity Vertex while retaining Mesh::prepare order.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Gles2Vertex {
    pub position: [f32; 3],
    pub face_index: f32,
}

/// Low-memory GLES2 profile for devices such as the 1 GiB Mali-450 target.
/// Keep the wire/settings range at 0..=128, but generate no more than 64 chunks.
pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;
pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;
/// Six exterior quads per cell plus the six inward camera-interior quads.
pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;

#[derive(Default)]
pub struct Gles2Mesh {
    key: Option<MeshKey>,
    pub vertices: Vec<Gles2Vertex>,
}

impl Gles2Mesh {
    pub fn prepare(&mut self, input: &Input<'_>) -> Result<(bool, Uniform), String> {
        if !(0..=128).contains(&input.range) {
            return Err("GLES2 cloud distance is outside Horizon's supported 0..=128 range".to_owned());
        }
        let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);
        let (mut key, uniform) = input.state();
        key.radius = (effective_range * 16 + 11) / 12;
        // This key tracks CPU geometry only. Runtime separately tracks the
        // EGL generation owning the native VBO and may upload these same bytes again.
        if self.key.as_ref() == Some(&key) {
            return Ok((false, uniform));
        }
        let (texture_width, texture_height, bitmap) = input.texture;
        let (w, h) = (i64::from(*texture_width), i64::from(*texture_height));
        if w <= 0 || h <= 0 || (w as usize).checked_mul(h as usize) != Some(bitmap.len()) {
            return Err("GLES2 cloud texture dimensions do not match its bitmap".to_owned());
        }
        let cell_x = key.cell_x;
        let cell_z = key.cell_z;
        let bottom = uniform.offset[1];
        let cell_extent = i64::from(key.radius) + 1;
        if cell_x.checked_add(cell_extent).is_none()
            || cell_x.checked_sub(cell_extent).is_none()
            || cell_z.checked_add(cell_extent).is_none()
            || cell_z.checked_sub(cell_extent).is_none()
        {
            return Err("GLES2 cloud camera cell is outside the safe integer range".to_owned());
        }
        let filled = |cx: i64, cz: i64| bitmap[(cz.rem_euclid(h) * w + cx.rem_euclid(w)) as usize];
        // Count the exact emitted quads first so the compact vertex allocation
        // is fallible and bounded before any geometry is generated.
        let mut cell_count = 0usize;
        let mut quad_count = 0usize;
        for (dx, dz) in cells(key.radius) {
            cell_count += 1;
            if cell_count > MAX_NATIVE_CLOUD_CELLS {
                return Err(format!("GLES2 cloud mesh exceeds its {}-cell budget", MAX_NATIVE_CLOUD_CELLS));
            }
            let (dx, dz) = (i64::from(dx), i64::from(dz));
            let (cx, cz) = (cell_x + dx, cell_z + dz);
            if !filled(cx, cz) { continue; }
            let emitted = if key.fast {
                2
            } else {
                let mask = face_mask(
                    dx as i32, dz as i32, bottom,
                    [!filled(cx, cz - 1), !filled(cx, cz + 1),
                     !filled(cx - 1, cz), !filled(cx + 1, cz)],
                );
                faces(mask).count()
            };
            quad_count = quad_count.checked_add(emitted)
                .ok_or_else(|| "GLES2 cloud quad count overflow".to_owned())?;
        }
        let vertex_count = quad_count.checked_mul(4)
            .ok_or_else(|| "GLES2 cloud vertex count overflow".to_owned())?;
        if vertex_count > MAX_NATIVE_CLOUD_VERTICES {
            return Err(format!("GLES2 cloud mesh exceeds its {}-vertex budget", MAX_NATIVE_CLOUD_VERTICES));
        }
        self.key = None;
        self.vertices.clear();
        self.vertices.try_reserve_exact(vertex_count)
            .map_err(|_| "Not enough memory to reserve the compact GLES2 cloud mesh".to_owned())?;

        let mut quad = |positions: [[f32; 3]; 4], shade: u32| {
            self.vertices.extend(positions.into_iter().map(|position| Gles2Vertex {
                position,
                face_index: shade as f32,
            }));
        };
        for (dx, dz) in cells(key.radius) {
            let (dx, dz) = (i64::from(dx), i64::from(dz));
            let (cx, cz) = (cell_x + dx, cell_z + dz);
            if !filled(cx, cz) { continue; }
            let x0 = dx as f32 * 12.0;
            let z0 = dz as f32 * 12.0;
            let (x1, z1, y0, y1) = (x0 + 12.0, z0 + 12.0, 0.0, 4.0);
            if key.fast {
                for positions in flat_cell(x0, z0, 0.0) { quad(positions, 0); }
                continue;
            }
            let quads = [
                ([[x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [x0, y0, z0]], 1),
                ([[x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]], 0),
                ([[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]], 2),
                ([[x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [x0, y0, z1]], 2),
                ([[x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [x0, y0, z0]], 3),
                ([[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]], 3),
            ];
            let mask = face_mask(
                dx as i32, dz as i32, bottom,
                [!filled(cx, cz - 1), !filled(cx, cz + 1),
                 !filled(cx - 1, cz), !filled(cx + 1, cz)],
            );
            for (direction, inside) in faces(mask) {
                let (positions, shade) = quads[usize::from(direction)];
                if inside {
                    quad([positions[3], positions[2], positions[1], positions[0]], shade);
                } else {
                    quad(positions, shade);
                }
            }
        }
        debug_assert_eq!(self.vertices.len(), vertex_count);
        self.key = Some(key);
        Ok((true, uniform))
    }
}

/// Tracks native cloud VBO ownership independently from the cached CPU mesh.
/// A same-key Gles2Mesh result can still require upload after EGL recreation.
#[derive(Default)]
pub struct CloudVboResidency {
    uploaded_generation: Option<u64>,
}

impl CloudVboResidency {
    pub fn needs_upload(&self, generation: u64) -> bool {
        self.uploaded_generation != Some(generation)
    }

    pub fn mark_uploaded(&mut self, generation: u64) {
        self.uploaded_generation = Some(generation);
    }

    pub fn abandon_context(&mut self) {
        self.uploaded_generation = None;
    }

    pub fn is_ready(&self, generation: u64) -> bool {
        self.uploaded_generation == Some(generation)
    }

    pub fn prepare_if_needed(
        &mut self,
        generation: u64,
        mesh_rebuilt: bool,
        prepare: impl FnOnce() -> Result<(), String>,
    ) -> Result<bool, String> {
        if !mesh_rebuilt && !self.needs_upload(generation) {
            return Ok(false);
        }
        prepare()?;
        self.mark_uploaded(generation);
        Ok(true)
    }

    pub fn draw_if_ready(
        &self,
        generation: u64,
        draw: impl FnOnce() -> Result<(), String>,
    ) -> Result<(), String> {
        if !self.is_ready(generation) {
            return Err("Cloud mesh has no VBO uploaded for the active EGL context generation".to_owned());
        }
        draw()
    }
}

"""
native_cloud_mesh += """#[cfg(test)]
mod gles2_mesh_tests {
    use super::*;

    fn compare_with_upstream(input: &Input<'_>) {
        let mut upstream = Mesh::default();
        upstream.prepare(input);
        let mut native = Gles2Mesh::default();
        assert!(native.prepare(input).unwrap().0);
        assert_eq!(native.vertices.len(), upstream.vertices.len());
        for (actual, expected) in native.vertices.iter().zip(&upstream.vertices) {
            assert_eq!(actual.position, expected.pos);
            assert_eq!(actual.face_index, expected.light as f32);
        }
        let pointer = native.vertices.as_ptr();
        assert!(!native.prepare(input).unwrap().0);
        assert_eq!(native.vertices.as_ptr(), pointer);
    }

    #[test]
    fn compact_gles2_cloud_geometry_matches_upstream_fast_and_fancy_meshes() {
        let texture = (8, 8, (0..64).map(|i| i % 3 != 0).collect());
        for (range, fast, camera_y) in [(2, false, 100.0), (3, true, 196.34), (8, false, 192.33)] {
            let input = Input {
                texture: &texture,
                uv: [0.5; 2],
                camera: glam::DVec3::new(13.0, camera_y, -5.0),
                time: 42,
                partial_tick: 0.5,
                range,
                fast,
                color: [0.8, 0.7, 0.6, 0.5],
            };
            compare_with_upstream(&input);
        }
    }

    #[test]
    fn compact_gles2_cloud_mesh_bounds_range_and_texture_before_allocation() {
        let texture = (1, 1, vec![true]);
        let mut mesh = Gles2Mesh::default();
        let mut input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(0.0, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 129,
            fast: false,
            color: [1.0; 4],
        };
        assert!(mesh.prepare(&input).is_err());
        input.range = 2;
        let mismatched = (2, 2, vec![true]);
        input.texture = &mismatched;
        assert!(mesh.prepare(&input).is_err());
        assert!(mesh.vertices.is_empty());
    }

    #[test]
    fn range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets() {
        let texture = (1, 1, vec![true]);
        let input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(0.0, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 128,
            fast: true,
            color: [1.0; 4],
        };
        let mut mesh = Gles2Mesh::default();
        assert!(mesh.prepare(&input).unwrap().0);
        assert_eq!(mesh.key.as_ref().unwrap().radius, 86); // ceil(64 * 16 / 12)
        let cell_count = cells(mesh.key.as_ref().unwrap().radius).count();
        assert_eq!(cell_count, 23_217);
        assert!(cell_count <= MAX_NATIVE_CLOUD_CELLS);
        assert!(mesh.vertices.len() <= MAX_NATIVE_CLOUD_VERTICES);
        assert_eq!(mesh.vertices.len(), cell_count * 2 * 4); // fast mode emits two quads per filled cell
    }

    #[test]
    fn compact_gles2_cloud_mesh_rejects_camera_cells_that_overflow_neighbour_coordinates() {
        let texture = (1, 1, vec![true]);
        let input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(f64::MAX, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 2,
            fast: false,
            color: [1.0; 4],
        };
        assert!(Gles2Mesh::default().prepare(&input).is_err());
    }
}

#[cfg(test)]
mod cloud_vbo_residency_tests {
    use super::{CloudVboResidency, Gles2Mesh, Input};

    fn input<'a>(texture: &'a (u32, u32, Vec<bool>)) -> Input<'a> {
        Input {
            texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(1.0, 100.0, 1.0),
            time: 0,
            partial_tick: 0.0,
            range: 2,
            fast: false,
            color: [1.0; 4],
        }
    }

    #[test]
    fn same_cpu_mesh_is_reuploaded_after_egl_context_loss_and_only_ready_vbo_draws() {
        let texture = (8, 8, (0..64).map(|i| i % 3 != 0).collect());
        let input = input(&texture);
        let mut mesh = Gles2Mesh::default();
        let mut residency = CloudVboResidency::default();
        let mut upload_count = 0;

        let (rebuilt, _) = mesh.prepare(&input).unwrap();
        assert!(rebuilt, "first frame builds the real GLES2 CPU mesh");
        assert!(residency.prepare_if_needed(7, rebuilt, || {
            assert!(!mesh.vertices.is_empty());
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert!(residency.is_ready(7));

        residency.abandon_context();
        assert!(!residency.is_ready(7));

        let (rebuilt, _) = mesh.prepare(&input).unwrap();
        assert!(!rebuilt, "the real Gles2Mesh retains its same-key CPU geometry");
        assert!(residency.needs_upload(8));
        assert!(residency.prepare_if_needed(8, rebuilt, || {
            assert!(!mesh.vertices.is_empty());
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert_eq!(upload_count, 2, "new EGL generation uploads the cached vertices again");

        let mut draw_count = 0;
        residency.draw_if_ready(8, || {
            draw_count += 1;
            Ok(())
        }).unwrap();
        assert!(residency.draw_if_ready(7, || {
            draw_count += 1;
            Ok(())
        }).is_err());
        assert_eq!(draw_count, 1, "stale generation never reaches native draw");
        assert!(!residency.prepare_if_needed(8, false, || {
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert_eq!(upload_count, 2, "same generation and same CPU key reuse the VBO");
    }

    #[test]
    fn failed_native_prepare_does_not_mark_vbo_resident() {
        let mut residency = CloudVboResidency::default();
        let result = residency.prepare_if_needed(11, true, || Err("simulated upload failure".to_owned()));
        assert_eq!(result.unwrap_err(), "simulated upload failure");
        assert!(!residency.is_ready(11));
        let mut draw_count = 0;
        assert!(residency.draw_if_ready(11, || {
            draw_count += 1;
            Ok(())
        }).is_err());
        assert_eq!(draw_count, 0, "failed upload must never reach draw");
    }
}

"""
cloud_mesh_start = clouds_source.find("/// Compact cloud geometry for GLES2.")
cloud_tests_start = clouds_source.find("#[cfg(test)]\nmod tests {", cloud_mesh_start)
if cloud_mesh_start >= 0:
    if cloud_tests_start < 0:
        raise SystemExit("compact GLES2 cloud mesh has no following upstream tests module")
    clouds_source = clouds_source[:cloud_mesh_start] + native_cloud_mesh + clouds_source[cloud_tests_start:]
else:
    clouds_source = once(
        clouds_source,
        "#[cfg(test)]\nmod tests {",
        native_cloud_mesh + "#[cfg(test)]\nmod tests {",
        "compact fallible GLES2 cloud mesh",
    )
for marker in (
    "pub struct Gles2Vertex",
    "pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;",
    "pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;",
    "pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;",
    "pub struct Gles2Mesh",
    "pub struct CloudVboResidency",
    "pub fn prepare_if_needed(",
    "pub fn draw_if_ready(",
    "mod cloud_vbo_residency_tests",
    "same_cpu_mesh_is_reuploaded_after_egl_context_loss_and_only_ready_vbo_draws",
    "failed_native_prepare_does_not_mark_vbo_resident",
    "pub fn prepare(&mut self, input: &Input<'_>) -> Result<(bool, Uniform), String>",
    "let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);",
    "key.radius = (effective_range * 16 + 11) / 12;",
    "self.vertices.try_reserve_exact(vertex_count)",
    "vertex_count > MAX_NATIVE_CLOUD_VERTICES",
    "debug_assert_eq!(self.vertices.len(), vertex_count)",
):
    if marker not in clouds_source:
        raise SystemExit("Compact GLES2 cloud mesh is missing " + marker)
clouds.write_text(clouds_source, encoding="utf-8")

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
    "self.runtime.visible_block_entities(fade_seconds)",
    "fn block_entity_revision(&self) -> u64",
    "self.runtime.block_entity_revision()",
    "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32))",
    "self.runtime.visit_block_entities(visitor)",
    "fn window_generation(&self) -> horizon_render_api::WindowGeneration",
    "pub(crate) fn initialize_world_assets(",
    "&pack.render.pixels,",
    "&INITIAL_LIGHTMAP,",
    "32768.0,",
    "&pack.render.animations",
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
if any(marker in backend_source for marker in (
    "sprite_animation_states", "animate_block_textures", "frame.ticks",
)):
    raise SystemExit("Terrain sprite-animation ownership must live in Runtime and consume validated Frame v1 field 63")
if "self.runtime.update_sprite_animations" in backend_source:
    raise SystemExit("Game backend must not duplicate Runtime terrain sprite-animation scheduling")
if "frame.gamma" in runtime_adapter or "frame.fullbright" in runtime_adapter:
    raise SystemExit("GLES2 Runtime frame adapter must use live Game settings, not nonexistent Frame fields")

print("Installed event-thread GLES2 RenderBackend/GameRendererBackend adapter; native and WGPU Loading handoffs are validated separately.")
