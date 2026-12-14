#!/usr/bin/env python3
"""Compose the event-thread native contracts without imposing WGPU Send semantics."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
if not api.is_file() or not gfx.is_file():
    raise SystemExit("Missing renderer API or WGPU gfx source; install backend and stream APIs first")

source = api.read_text(encoding="utf-8")
gfx_source = gfx.read_text(encoding="utf-8")
for marker in (
    "pub trait FrameFamily",
    "pub trait RenderBackend<Frame>",
    "pub trait NativeTerrainStreamBackend<Mesh>",
    "pub trait NativeLodStreamBackend<Mesh>",
    "fn queue_native_lod(",
    "fn upload_queued_native_lods(",
):
    if marker not in source:
        raise SystemExit("Native game backend prerequisite is missing: " + marker)

native_wgpu_impls = r'''
impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer {
    fn window_generation(&self) -> horizon_render_api::WindowGeneration {
        horizon_render_api::WindowGeneration::INITIAL
    }

    fn upload_native_section(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        key: horizon_render_api::SectionKey,
        mesh: &SectionMesh,
        _eye_in_section: [f32; 3],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::TerrainStreamBackend::upload_section(self, key, mesh);
        Ok(())
    }

    fn evict_native_columns(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        columns: &[(i32, i32)],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::TerrainStreamBackend::evict_columns(self, columns);
        Ok(())
    }

    fn update_native_occlusion(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        camera: [f64; 3],
        distance: f32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::TerrainStreamBackend::update_occlusion(self, camera, distance);
        Ok(())
    }

    fn set_native_world_layout(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        _min_y: i32,
        _sections: u32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Ok(())
    }

    fn native_lod_detail_revision(&self) -> u64 {
        horizon_render_api::TerrainStreamBackend::section_lod_revision(self)
    }

    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)> {
        horizon_render_api::LodStreamBackend::lod_detail_columns(self)
    }
}

impl horizon_render_api::NativeLodStreamBackend<SectionMesh> for Renderer {
    fn supports_cutout_columns(&self) -> bool { true }

    fn set_native_cutout_columns(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        columns: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::LodStreamBackend::queue_lods(
            self, Vec::new(), Vec::new(), columns,
        );
        Ok(())
    }

    fn upload_native_lod(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        _expected_detail_revision: u64,
        _key: (i32, i32, i32),
        _mesh: &SectionMesh,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new(
            "WGPU far meshes must use the queued LOD upload path",
        ))
    }

    fn queue_native_lod(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        _expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: SectionMesh,
    ) -> std::result::Result<(), (horizon_render_api::RenderBackendError, SectionMesh)> {
        let level = match u8::try_from(key.2) {
            Ok(level) => level,
            Err(_) => return Err((
                horizon_render_api::RenderBackendError::new("Invalid WGPU LOD level"),
                mesh,
            )),
        };
        horizon_render_api::LodStreamBackend::queue_lods(
            self,
            vec![(horizon_render_types::LodTileKey { x: key.0, z: key.1, level }, mesh)],
            Vec::new(),
            None,
        );
        Ok(())
    }

    fn queue_native_lod_removal(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        key: (i32, i32, i32),
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let level = u8::try_from(key.2)
            .map_err(|_| horizon_render_api::RenderBackendError::new("Invalid WGPU LOD level"))?;
        horizon_render_api::LodStreamBackend::queue_lods(
            self,
            Vec::new(),
            vec![horizon_render_types::LodTileKey { x: key.0, z: key.1, level }],
            None,
        );
        Ok(())
    }

    fn upload_queued_native_lods(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
        budget: std::time::Duration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::LodStreamBackend::upload_lods(self, budget);
        Ok(())
    }

    fn remove_native_lod(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        key: (i32, i32, i32),
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(self, generation, key)?;
        horizon_render_api::LodStreamBackend::upload_lods(self, std::time::Duration::MAX);
        Ok(())
    }

    fn clear_native_lods(
        &mut self,
        _generation: horizon_render_api::WindowGeneration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::LodStreamBackend::clear_lods(self);
        Ok(())
    }
}
'''
native_impl_marker = "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer {"
if native_impl_marker not in gfx_source:
    gfx_source = gfx_source.rstrip() + "\n\n" + native_wgpu_impls + "\n"
elif gfx_source.count(native_impl_marker) != 1:
    raise SystemExit("Duplicate WGPU native stream adapter detected")
elif "fn window_generation(&self) -> horizon_render_api::WindowGeneration" not in gfx_source:
    if gfx_source.count(native_impl_marker) != 1:
        raise SystemExit("WGPU native stream generation adapter anchor is not unique")
    gfx_source = gfx_source.replace(
        native_impl_marker,
        native_impl_marker + "\n    fn window_generation(&self) -> horizon_render_api::WindowGeneration {\n        horizon_render_api::WindowGeneration::INITIAL\n    }\n",
        1,
    )
for marker in (
    "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer",
    "fn window_generation(&self) -> horizon_render_api::WindowGeneration",
    "impl horizon_render_api::NativeLodStreamBackend<SectionMesh> for Renderer",
    "fn supports_cutout_columns(&self) -> bool { true }",
    "fn update_native_occlusion(",
    "fn set_native_cutout_columns(",
):
    if marker not in gfx_source:
        raise SystemExit("WGPU native stream adapter is incomplete: " + marker)

trait_marker = "pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>"
if trait_marker not in source:
    composite = """/// Event-thread-owned complete backend contract for native renderers.
///
/// This is intentionally separate from GameRenderBackend: native implementations
/// may own EGL/GL state and therefore must not inherit WGPU's convenience stream
/// traits or any Send/Sync requirement. Frame values remain borrowed from Game.
pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>:
    for<'frame> RenderBackend<Frames::Frame<'frame>>
    + NativeTerrainStreamBackend<Mesh>
    + NativeLodStreamBackend<Mesh>
{
}

impl<T, Frames, Mesh> NativeGameRenderBackend<Frames, Mesh> for T
where
    Frames: FrameFamily,
    T: for<'frame> RenderBackend<Frames::Frame<'frame>>
        + NativeTerrainStreamBackend<Mesh>
        + NativeLodStreamBackend<Mesh>,
{
}

/// Object-safe native backend handle. Its lifetime is the owning event thread's
/// Game lifetime; the handle deliberately has no Send/Sync bound.
pub type NativeGameBackendHandle<'a, Frames, Mesh> =
    dyn NativeGameRenderBackend<Frames, Mesh> + 'a;

"""
    anchor = "pub type GameBackendHandle<'a, Frames, Mesh> = dyn GameRenderBackend<Frames, Mesh> + 'a;\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate the existing WGPU GameBackendHandle")
    source = source.replace(anchor, anchor + "\n" + composite, 1)

tests_anchor = "    #[test]\n    fn window_generation_rejects_stale_and_future_work() {"
if "native_game_backend_is_object_safe_without_send_bounds" not in source:
    tests = """    struct BorrowedNativeFrame<'a>(&'a [u8]);
    struct BorrowedNativeFrameFamily;

    impl super::FrameFamily for BorrowedNativeFrameFamily {
        type Frame<'frame> = BorrowedNativeFrame<'frame>;
    }

    #[allow(dead_code)]
    fn native_game_backend_is_object_safe_without_send_bounds(
        _backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
    ) {
    }

    #[allow(dead_code)]
    fn native_game_backend_dispatches_every_stream_operation(
        backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
        frame: &BorrowedNativeFrame<'_>,
        mesh: &Vec<u8>,
    ) {
        let _ = super::RenderBackend::render_frame(backend, frame);
        super::RenderBackend::resize(backend, 1, 1);
        super::RenderBackend::suspend_surface(backend);
        let _ = super::RenderBackend::recreate_surface(backend);
        super::RenderBackend::release_surface(backend);
        let _ = super::RenderBackend::backend_info(backend);
        let generation = super::WindowGeneration::INITIAL;
        let _ = super::NativeTerrainStreamBackend::upload_native_section(
            backend, generation, (0, 0, 0), mesh, [0.0; 3],
        );
        let _ = super::NativeTerrainStreamBackend::evict_native_columns(
            backend, generation, &[],
        );
        let _ = super::NativeTerrainStreamBackend::update_native_occlusion(
            backend, generation, [0.0; 3], 128.0,
        );
        let _ = super::NativeTerrainStreamBackend::set_native_world_layout(
            backend, generation, -4, 24,
        );
        let revision = super::NativeTerrainStreamBackend::native_lod_detail_revision(backend);
        let _ = super::NativeTerrainStreamBackend::native_lod_detail_columns(backend);
        let _ = super::NativeLodStreamBackend::supports_cutout_columns(backend);
        let _ = super::NativeLodStreamBackend::set_native_cutout_columns(
            backend, generation, None,
        );
        let _ = super::NativeLodStreamBackend::upload_native_lod(
            backend, generation, revision, (0, 0, 0), mesh,
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod(
            backend, generation, revision, (0, 0, 0), mesh.clone(),
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod_removal(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::upload_queued_native_lods(
            backend, generation, std::time::Duration::from_millis(2),
        );
        let _ = super::NativeLodStreamBackend::remove_native_lod(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::clear_native_lods(backend, generation);
    }

"""
    if source.count(tests_anchor) != 1:
        raise SystemExit("Could not uniquely locate renderer API tests for native object-safety fixture")
    source = source.replace(tests_anchor, tests + tests_anchor, 1)

native_start = source.find("pub trait NativeGameRenderBackend<")
native_end = source.find("pub type NativeGameBackendHandle", native_start)
native_block = source[native_start:native_end] if native_start >= 0 and native_end >= 0 else ""
native_code = re.sub(r"//[^\n]*|/\*.*?\*/", "", native_block, flags=re.S)
if not native_code or re.search(r"(?<![A-Za-z0-9_])(Send|Sync)(?![A-Za-z0-9_])", native_code):
    raise SystemExit("Native composite backend must remain free of Send/Sync bounds")
for marker in (
    "for<'frame> RenderBackend<Frames::Frame<'frame>>",
    "+ NativeTerrainStreamBackend<Mesh>",
    "+ NativeLodStreamBackend<Mesh>",
):
    if marker not in native_code:
        raise SystemExit("Native composite backend lost a required supertrait: " + marker)
blanket_start = source.find("impl<T, Frames, Mesh> NativeGameRenderBackend<")
blanket_end = source.find("/// Object-safe native backend handle", blanket_start)
blanket = source[blanket_start:blanket_end]
blanket_code = re.sub(r"//[^\n]*|/\*.*?\*/", "", blanket, flags=re.S)
for marker in (
    "T: for<'frame> RenderBackend<Frames::Frame<'frame>>",
    "+ NativeTerrainStreamBackend<Mesh>",
    "+ NativeLodStreamBackend<Mesh>",
):
    if marker not in blanket_code:
        raise SystemExit("Native composite blanket implementation lost a required bound: " + marker)
fixture_start = source.find("fn native_game_backend_dispatches_every_stream_operation(")
fixture_end = source.find("\n    }", fixture_start)
fixture = source[fixture_start:fixture_end] if fixture_start >= 0 and fixture_end >= 0 else ""
for marker in (
    "RenderBackend::render_frame(backend, frame)",
    "RenderBackend::resize(backend, 1, 1)",
    "RenderBackend::suspend_surface(backend)",
    "RenderBackend::recreate_surface(backend)",
    "RenderBackend::release_surface(backend)",
    "RenderBackend::backend_info(backend)",
    "NativeTerrainStreamBackend::upload_native_section(",
    "NativeTerrainStreamBackend::evict_native_columns(",
    "NativeTerrainStreamBackend::set_native_world_layout(",
    "NativeLodStreamBackend::upload_native_lod(",
    "NativeLodStreamBackend::queue_native_lod(",
    "NativeLodStreamBackend::queue_native_lod_removal(",
    "NativeLodStreamBackend::upload_queued_native_lods(",
    "NativeLodStreamBackend::remove_native_lod(",
    "NativeLodStreamBackend::clear_native_lods(",
):
    if marker not in fixture:
        raise SystemExit("Native backend dispatch fixture is incomplete: " + marker)
if source.count("pub type NativeGameBackendHandle<'a, Frames, Mesh>") != 1:
    raise SystemExit("NativeGameBackendHandle alias missing or duplicated")

api.write_text(source, encoding="utf-8")
gfx.write_text(gfx_source, encoding="utf-8")
print("Installed event-thread native composite backend and compile-time borrowed-frame/stream dispatch fixtures.")
