#!/usr/bin/env python3
"""Verify the native Game backend composes only event-thread-safe contracts."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
workspace = Path(__file__).resolve().parents[1]
api = root / "crates/horizon-render-api/src/lib.rs"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
patcher = workspace / "patches/horizon-078/renderer-native-game-backend.py"
for path in (api, gfx, patcher):
    if not path.is_file():
        raise SystemExit("Missing native Game backend source: " + str(path))
a = api.read_text(encoding="utf-8")
g = gfx.read_text(encoding="utf-8")
p = patcher.read_text(encoding="utf-8")
workflow = workspace / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
if not workflow.is_file():
    raise SystemExit("Missing Android 5 diagnostic workflow")
w = workflow.read_text(encoding="utf-8")
workflow_stages = (
    "python3 patches/horizon-078/renderer-backend-api.py",
    "python3 patches/horizon-078/renderer-terrain-api.py",
    "python3 patches/horizon-078/gles2-native-stream-adapter.py",
    "python3 patches/horizon-078/gles2-native-lod-queue.py",
    "python3 patches/horizon-078/renderer-native-game-backend.py",
    "python3 tools/check_android5_native_game_backend.py",
)
stage_offsets = [w.find(stage) for stage in workflow_stages]
if any(offset < 0 for offset in stage_offsets) or stage_offsets != sorted(stage_offsets):
    raise SystemExit("Android 5 workflow must install native frame/terrain/LOD contracts before checking the composite backend")
required = (
    "pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>",
    "for<'frame> RenderBackend<Frames::Frame<'frame>>",
    "+ NativeTerrainStreamBackend<Mesh>",
    "+ NativeLodStreamBackend<Mesh>",
    "pub type NativeGameBackendHandle<'a, Frames, Mesh>",
    "native_game_backend_is_object_safe_without_send_bounds",
    "native_game_backend_dispatches_every_stream_operation",
    "RenderBackend::render_frame(backend, frame)",
    "RenderBackend::resize(backend, 1, 1)",
    "RenderBackend::suspend_surface(backend)",
    "RenderBackend::recreate_surface(backend)",
    "RenderBackend::release_surface(backend)",
    "RenderBackend::backend_info(backend)",
    "NativeTerrainStreamBackend::upload_native_section(",
    "NativeTerrainStreamBackend::evict_native_columns(",
    "NativeTerrainStreamBackend::update_native_occlusion(",
    "NativeTerrainStreamBackend::set_native_world_layout(",
    "NativeTerrainStreamBackend::native_lod_detail_revision(backend)",
    "NativeTerrainStreamBackend::native_lod_detail_columns(backend)",
    "NativeLodStreamBackend::supports_cutout_columns(backend)",
    "NativeLodStreamBackend::set_native_cutout_columns(",
    "NativeLodStreamBackend::upload_native_lod(",
    "NativeLodStreamBackend::queue_native_lod(",
    "NativeLodStreamBackend::queue_native_lod_removal(",
    "NativeLodStreamBackend::upload_queued_native_lods(",
    "NativeLodStreamBackend::remove_native_lod(",
    "NativeLodStreamBackend::clear_native_lods(",
)
for marker in required:
    if marker not in a:
        raise SystemExit("Native Game backend contract is missing: " + marker)
start = a.find("pub trait NativeGameRenderBackend<")
end = a.find("pub type NativeGameBackendHandle", start)
block = a[start:end]
native_code = re.sub(r"//[^\n]*|/\*.*?\*/", "", block, flags=re.S)
if start < 0 or end < 0 or re.search(r"(?<![A-Za-z0-9_])(Send|Sync)(?![A-Za-z0-9_])", native_code):
    raise SystemExit("Native Game backend leaks a cross-thread ownership bound")
for marker in (
    "NativeTerrainStreamBackend<Mesh>",
    "NativeLodStreamBackend<Mesh>",
    "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer",
    "impl horizon_render_api::NativeLodStreamBackend<SectionMesh> for Renderer",
    "horizon_render_api::TerrainStreamBackend::upload_section(self, key, mesh)",
    "horizon_render_api::TerrainStreamBackend::update_occlusion(self, camera, distance)",
    "horizon_render_api::LodStreamBackend::queue_lods(",
    "fn supports_cutout_columns(&self) -> bool { true }",
    "Ok(())",
    "WindowGeneration::INITIAL",
    "set_native_world_layout(",
    "native_lod_detail_revision(",
    "native_lod_detail_columns(",
    "queue_native_lod(",
    "upload_queued_native_lods(",
    "RenderBackend::resize(backend, 1, 1)",
    "RenderBackend::suspend_surface(backend)",
    "RenderBackend::recreate_surface(backend)",
    "RenderBackend::release_surface(backend)",
    "RenderBackend::backend_info(backend)",
    "NativeTerrainStreamBackend::upload_native_section(",
    "NativeTerrainStreamBackend::evict_native_columns(",
    "NativeTerrainStreamBackend::set_native_world_layout(",
    "NativeLodStreamBackend::upload_native_lod(",
    "NativeLodStreamBackend::queue_native_lod_removal(",
    "NativeLodStreamBackend::remove_native_lod(",
    "NativeLodStreamBackend::clear_native_lods(",
):
    if marker not in p:
        raise SystemExit("Native Game backend patcher omits: " + marker)
for marker in (
    "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer",
    "impl horizon_render_api::NativeLodStreamBackend<SectionMesh> for Renderer",
    "fn supports_cutout_columns(&self) -> bool { true }",
    "fn update_native_occlusion(",
    "fn set_native_cutout_columns(",
    "Ok(())",
):
    if marker not in g:
        raise SystemExit("WGPU renderer lacks native composite adapter: " + marker)
for marker in (
    "native_wgpu_impls = r'''",
    "gfx_source = gfx_source.rstrip() +",
    'gfx.write_text(gfx_source, encoding="utf-8")',
):
    if marker not in p:
        raise SystemExit("Native backend patcher does not install WGPU adapters: " + marker)
print("PASS: native composite API preserves borrowed frames, generation-aware streaming and !Send event-thread ownership.")
print("PASS: diagnostic workflow installs every native backend prerequisite before the composite contract checker.")
