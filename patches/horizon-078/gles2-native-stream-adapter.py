#!/usr/bin/env python3
"""Expose error-preserving, event-thread GLES2 terrain/LOD streaming contracts."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
egl = root / "crates/horizon-client/src/android/gles2_egl.rs"
for path in (api, egl):
    if not path.is_file():
        raise SystemExit("Missing prerequisite for native GLES2 stream adapter: " + str(path))

api_text = api.read_text(encoding="utf-8")
egl_text = egl.read_text(encoding="utf-8")

traits = r'''
/// Native terrain upload operations whose context and failures are explicit.
///
/// Unlike the WGPU convenience trait, this contract requires the exact EGL
/// window generation and observer-relative visibility input. It deliberately
/// has no Send/Sync bounds: implementations may own thread-affine EGL state.
pub trait NativeTerrainStreamBackend<Mesh> {
    /// Current native-window lifetime used to reject stale queued work.
    fn window_generation(&self) -> WindowGeneration;

    fn upload_native_section(
        &mut self,
        generation: WindowGeneration,
        key: SectionKey,
        mesh: &Mesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), RenderBackendError>;

    fn evict_native_columns(
        &mut self,
        generation: WindowGeneration,
        columns: &[(i32, i32)],
    ) -> Result<(), RenderBackendError>;

    /// Update camera-driven occlusion. Backends without a native graph may
    /// keep the no-op default; GLES2 forwards to Horizon's shared Occlusion.
    fn update_native_occlusion(
        &mut self,
        _generation: WindowGeneration,
        _camera: [f64; 3],
        _distance: f32,
    ) -> Result<(), RenderBackendError> {
        Ok(())
    }

    /// Supply the active dimension's block-space minimum Y and section count.
    /// SectionKey.y remains the zero-based section index from this minimum,
    /// matching Horizon's WGPU SectionMap and cave-occlusion graph.
    fn set_native_world_layout(
        &mut self,
        generation: WindowGeneration,
        min_y: i32,
        sections: u32,
    ) -> Result<(), RenderBackendError>;

    /// Changes when the active vertical layout or complete-column coverage changes.
    fn native_lod_detail_revision(&self) -> u64;

    /// Complete columns, in deterministic order, for the active layout.
    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)>;
}

/// Native far-terrain operations preserve window ownership and surface errors.
pub trait NativeLodStreamBackend<Mesh> {
    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &Mesh,
    ) -> Result<(), RenderBackendError>;

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), RenderBackendError>;
}
'''
if "pub trait NativeTerrainStreamBackend<Mesh>" not in api_text:
    anchor = "#[cfg(test)]\nmod tests {"
    if api_text.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate renderer API test module")
    api_text = api_text.replace(anchor, traits + "\n" + anchor, 1)
elif "pub trait NativeLodStreamBackend<Mesh>" not in api_text:
    raise SystemExit("Native terrain trait exists but native LOD trait is missing")

for marker in (
    "fn window_generation(&self) -> WindowGeneration",
    "fn set_native_world_layout(",
    "fn native_lod_detail_revision(&self) -> u64",
    "fn native_lod_detail_columns(&self) -> Vec<(i32, i32)>",
):
    if marker not in api_text:
        raise SystemExit("Native terrain layout contract is incomplete: " + marker)

impls = r'''
impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {
    fn window_generation(&self) -> WindowGeneration {
        Runtime::window_generation(self)
    }

    fn upload_native_section(
        &mut self,
        generation: WindowGeneration,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_horizon_section(generation, [key.0, key.1, key.2], mesh, eye_in_section)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error))
    }

    fn evict_native_columns(
        &mut self,
        generation: WindowGeneration,
        columns: &[(i32, i32)],
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| {
                for &(x, z) in columns {
                    self.remove_column(generation, x, z)?;
                }
                Ok(())
            })
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn update_native_occlusion(
        &mut self,
        generation: WindowGeneration,
        camera: [f64; 3],
        distance: f32,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.update_occlusion(generation, camera, distance)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn set_native_world_layout(
        &mut self,
        generation: WindowGeneration,
        min_y: i32,
        sections: u32,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.set_world_layout(generation, min_y, sections)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn native_lod_detail_revision(&self) -> u64 {
        self.detail_revision
    }

    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)> {
        self.complete_detail_columns()
    }
}

impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {
    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &horizon_client::mesher::SectionMesh,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| self.remove_lod(generation, [key.0, key.1, key.2]))
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| self.clear_lods(generation))
            .map_err(horizon_render_api::RenderBackendError::new)
    }
}
'''
if "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime" not in egl_text:
    drop_impl = "impl Drop for Runtime {"
    if egl_text.count(drop_impl) != 1:
        raise SystemExit("Could not uniquely locate Runtime drop implementation")
    egl_text = egl_text.replace(drop_impl, impls + "\n" + drop_impl, 1)
elif "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime" not in egl_text:
    raise SystemExit("Native terrain adapter exists but native LOD adapter is missing")

for marker in (
    "self.upload_horizon_section(generation, [key.0, key.1, key.2], mesh, eye_in_section)",
    "self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    "self.ensure_window_generation(generation)",
    "self.ensure_surface_attached()",
    "self.remove_column(generation, x, z)?",
    "self.remove_lod(generation, [key.0, key.1, key.2])",
    "self.clear_lods(generation)",
    "self.set_world_layout(generation, min_y, sections)",
    "self.detail_revision",
    "self.complete_detail_columns()",
):
    if marker not in egl_text:
        raise SystemExit("Native stream adapter is missing required operation: " + marker)

api.write_text(api_text, encoding="utf-8")
egl.write_text(egl_text, encoding="utf-8")
print("Installed event-thread native terrain and LOD adapters with generation checks and propagated errors.")
