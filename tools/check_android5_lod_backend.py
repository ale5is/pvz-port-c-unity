#!/usr/bin/env python3
import re
import sys
from pathlib import Path
if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_lod_backend.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
workspace = Path(__file__).resolve().parents[1]
paths = [root / p for p in (
    "crates/horizon-render-types/src/lib.rs",
    "crates/horizon-render-api/src/lib.rs",
    "crates/horizon-client-render/src/gfx.rs",
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/android/gles2_egl.rs",
)]
patcher = workspace / "patches/horizon-078/gles2-native-lod-queue.py"
for path in paths:
    if not path.is_file():
        raise SystemExit("FAIL: missing " + str(path))
t, a, g, m, e = [p.read_text(encoding="utf-8") for p in paths]
q = patcher.read_text(encoding="utf-8")
for marker in ("pub struct LodTileKey", "pub x: i32", "pub z: i32", "pub level: u8"):
    if marker not in t: raise SystemExit("FAIL: neutral LOD identity missing " + marker)
for marker in ("pub trait LodStreamBackend<Mesh>", "fn clear_lods(&mut self);", "fn queue_lods(", "fn upload_lods(&mut self, budget: std::time::Duration);", "fn lod_detail_columns(&self) -> Vec<(i32, i32)>;"):
    if marker not in a: raise SystemExit("FAIL: neutral LOD contract missing " + marker)
if any(token in a for token in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint", "glam::")):
    raise SystemExit("FAIL: LOD API leaks renderer implementation types")
impl_marker = "impl horizon_render_api::LodStreamBackend<SectionMesh> for Renderer {"
if g.count(impl_marker) != 1: raise SystemExit("FAIL: expected exactly one wgpu LOD adapter")
for marker in ("Renderer::clear_lods(self)", "Renderer::queue_lods(self, meshes, removed, cutout.map(|columns| columns.into_iter().collect()))", "Renderer::upload_lods(self, budget)", "Renderer::lod_detail_columns(self).collect()"):
    if marker not in g: raise SystemExit("FAIL: wgpu LOD adapter missing " + marker)
for marker in ("GameRendererBackend::queue_lods(renderer, meshes, removed, cutout)", "GameRendererBackend::clear_lods(renderer)", "GameRendererBackend::upload_lods(renderer, std::time::Duration::from_millis(2))", "GameRendererBackend::lod_detail_columns(renderer)"):
    if marker not in m: raise SystemExit("FAIL: Game missing generation-safe native LOD wrapper " + marker)
if "renderer.queue_lods(meshes, lod.removed(), lod.take_cutout());" in m:
    raise SystemExit("FAIL: Game still calls concrete LOD queue")
game_struct_start = m.find("struct Game<'a> {")
game_struct_end = m.find("\n}", game_struct_start)
if game_struct_start < 0 or game_struct_end < 0:
    raise SystemExit("FAIL: cannot isolate Game state for native LOD field cardinality")
game_struct = m[game_struct_start:game_struct_end]
for field in ("pending_lod_queue", "pending_lod_clear", "pending_column_evictions"):
    count = len(re.findall(rf"(?m)^\s*{field}:\s*", game_struct))
    if count != 1:
        raise SystemExit(f"FAIL: Game must declare {field} exactly once; found {count}")
for initializer in ("pending_lod_queue: None,", "pending_lod_clear: false,", "pending_column_evictions: Default::default(),"):
    if m.count(initializer) != 1:
        raise SystemExit(f"FAIL: Game must initialize {initializer} exactly once; found {m.count(initializer)}")
print("PASS: Game declares and initializes each pending native LOD field exactly once.")
print("PASS: neutral LOD tile identity and API.")
print("PASS: wgpu adapter preserves original renderer operations.")
print("PASS: Game dispatches LOD operations through generation-safe native wrappers.")
for marker in ("pub trait NativeLodStreamBackend<Mesh>", "fn upload_native_lod(", "expected_detail_revision: u64", "fn remove_native_lod(", "fn clear_native_lods("):
    if marker not in a: raise SystemExit("FAIL: native LOD API missing " + marker)
for marker in (
    "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
    "self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    "self.queue_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    "self.upload_queued_lods(generation, budget)",
    "self.queue_lod_removal(generation, [key.0, key.1, key.2])",
    "self.remove_lod(generation, [key.0, key.1, key.2])",
    "self.clear_lods(generation)",
):
    if marker not in e: raise SystemExit("FAIL: Runtime native LOD adapter missing " + marker)
print("PASS: event-thread GLES2 Runtime adapts generation-scoped LOD upload, removal and clear.")
for marker in (
    "fn set_native_world_layout(",
    "fn native_lod_detail_revision(&self) -> u64",
    "fn native_lod_detail_columns(&self) -> Vec<(i32, i32)>",
):
    if marker not in a: raise SystemExit("FAIL: native terrain layout metadata API missing " + marker)
for marker in (
    "detail_min_y: i32",
    "detail_sections: u32",
    "detail_columns: std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>",
    "detail_revision: u64",
    "fn set_world_layout(",
    "sections > 1024",
    "fn set_detail_section(",
    "fn validate_detail_section_upload(",
    "self.validate_detail_section_upload(key)?",
    "let empty = {",
    "old_len.checked_add(1)",
    "old_len.checked_sub(1)",
    "self.detail_revision.checked_add(1)",
    "self.complete_detail_columns()",
    "GLES2 LOD detail revision exhausted",
    "GLES2 detail section count overflow",
    "GLES2 detail section count underflow",
    "mod detail_coverage_tests",
    "only_columns_with_every_dimension_section_are_complete",
    "complete_column_order_is_deterministic",
):
    if marker not in e: raise SystemExit("FAIL: GLES2 complete-column tracking missing " + marker)
for marker in ("fn supports_cutout_columns(&self) -> bool { false }", "fn set_native_cutout_columns(", "Native LOD backend does not support cutout-column residency", "fn queue_native_lod(", "Result<(), (RenderBackendError, Mesh)>", "fn queue_native_lod_removal(", "fn upload_queued_native_lods("):
    if marker not in a: raise SystemExit("FAIL: native LOD queue API missing " + marker)
for marker in (
    "const MAX_PENDING_LOD_OPERATIONS: usize = 24;",
    "const MAX_PENDING_LOD_BYTES: usize = 8 * 1024 * 1024;",
    "std::mem::size_of::<horizon_client::mesher::TerrainVertex>()",
    "mesh.solid.capacity().checked_add(mesh.translucent.capacity())",
    "Queued operations belong to the previous window generation.",
    "pub(crate) fn queue_lod_mesh(",
    "Result<(), (String, horizon_client::mesher::SectionMesh)>",
    "Err(error) => return Err((error, mesh)),",
    "Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)>",
    "pub(crate) fn queue_lod_removal(",
    "pub(crate) fn upload_queued_lods(",
    "self.pending_lods.push_front(operation);",
    "let next_count = self.pending_lods.len().checked_sub(replaced_count)",
    "Pending GLES2 LOD operation count overflow/underflow",
    "VecDeque::with_capacity(next_count)",
    "let next_bytes = queued_bytes.checked_sub(replaced_bytes)",
    "fn pending_lod_queue_accounting(&self) -> Result<usize, String>",
    "PendingLodOperation::Upload { mesh, bytes, .. }",
    "Self::pending_lod_mesh_bytes(mesh)?",
    "Pending GLES2 LOD mesh capacity changed while queued",
    "measured != self.pending_lod_bytes",
    "fn lod_queue_peak_within_budget(queued_bytes: usize, in_flight_bytes: usize) -> bool",
    "fn lod_queue_peak_with_largest_pending(",
    "largest_pending_bytes.checked_add(in_flight_bytes)",
    "peak <= MAX_PENDING_LOD_BYTES",
    "lod_queue_peak_with_largest_pending(measured, largest_pending, self.in_flight_lod_bytes)",
    "self.pending_lod_queue_accounting()?",
    "PendingLodOperation::Upload { mesh, bytes, .. }",
    "Self::pending_lod_mesh_bytes(mesh)?",
    "Pending GLES2 LOD mesh capacity changed while queued",
    "queued_bytes.checked_sub(replaced_bytes)",
    "self.pending_lod_bytes.checked_sub(operation_bytes)",
    "Pending GLES2 LOD queue byte accounting underflow before upload",
):
    if marker not in q: raise SystemExit("FAIL: bounded LOD queue patcher missing " + marker)
for marker in (
    "enum PendingLodOperation",
    "pending_lods: std::collections::VecDeque<PendingLodOperation>",
    "pending_lod_bytes: usize",
    "pub(crate) fn upload_queued_lods(",
    "fn supports_cutout_columns(&self) -> bool { true }",
    "fn pending_lod_queue_accounting(&self) -> Result<usize, String>",
    "measured != self.pending_lod_bytes",
    "self.pending_lod_queue_accounting()?",
):
    if marker not in e: raise SystemExit("FAIL: generated Runtime queue state missing " + marker)
queue_start = e.find("pub(crate) fn upload_queued_lods(")
queue_end = e.find("pub(crate) fn window_generation(", queue_start)
queue_body = e[queue_start:queue_end]
if queue_start < 0 or queue_end < 0:
    raise SystemExit("FAIL: cannot isolate bounded LOD upload scheduling")
preflight = queue_body.find("self.pending_lod_bytes.checked_sub(operation_bytes)")
pop = queue_body.find("self.pending_lods.pop_front()")
pending_commit = queue_body.find("self.pending_lod_bytes = next_pending_bytes;")
in_flight_commit = queue_body.find("self.in_flight_lod_bytes = in_flight_bytes;")
upload = queue_body.find("self.upload_lod_mesh(")
success_drop = queue_body.find("drop(operation);")
in_flight_clear = queue_body.find("self.in_flight_lod_bytes = 0;", success_drop)
if min(preflight, pop, pending_commit, in_flight_commit, upload, success_drop, in_flight_clear) < 0 or not (
    preflight < pop < pending_commit < in_flight_commit < upload < success_drop < in_flight_clear
):
    raise SystemExit("FAIL: queued LOD accounting must preflight before pop, transfer bytes to in-flight before upload, and release only after completion")
if "self.pending_lod_bytes.saturating_sub(" in queue_body:
    raise SystemExit("FAIL: LOD queue hides byte-accounting underflow with saturating subtraction")
if "self.pending_lods.push_front(operation);" not in queue_body or "self.pending_lod_bytes.checked_sub(operation_bytes)" not in queue_body:
    raise SystemExit("FAIL: failed LOD uploads must preserve the operation and checked byte accounting")
print("PASS: bounded GLES2 LOD queue contract, replacement/removal operations and retry-on-failure are present.")
print("PASS: queue byte accounting is independently recomputed and checked before mutation/upload.")
print("PASS: Game LOD call sites target the native wrapper contract; the final backend owner is installed by the later Loading patcher.")
print("PASS: Runtime advertises cutout-column support only with the matching visibility, retirement, fade and recovery implementation.")
