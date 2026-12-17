#!/usr/bin/env python3
"""Guard GLES2 LOD CPU-cache retention and EGL context restoration."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_gles2_lod_recovery.py <gles2-native-build.py>")

source = Path(sys.argv[1]).read_text(encoding="utf-8")
checks = {
    "retired LOD cache stores CPU meshes with a retirement timestamp":
        "retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>" in source,
    "removing an LOD retains its CPU mesh during the fade":
        "if let Some(tile) = self.cached_lods.remove(&key)" in source and
        "self.retiring_lods.insert(key, (tile, Instant::now()))" in source,
    "new uploads cancel a previous retirement for the same key":
        "self.retiring_lods.remove(&key);" in source,
    "EGL context recovery restores active and fading LOD meshes":
        source.count("for (key, (tile, _)) in &self.retiring_lods") >= 2 and
        source.count("self.renderer.remove_lod(*key)?;") >= 2,
    "Android window resume restores active LOD meshes":
        "for (key, tile) in &self.cached_lods" in source,
    "retired CPU meshes expire after the 600 ms fade window":
        "retired_at.elapsed() < Duration::from_millis(600)" in source,
    "clear_lods releases active and retiring CPU caches":
        "self.retiring_lods.clear();" in source,
    "section removal uses precomputed checked recovery-cache accounting":
        "let removed_bytes = self.cached_sections.iter()" in source and
        "self.recovery_cache_bytes.checked_sub(removed_bytes)" in source and
        "Horizon section recovery-cache accounting underflow" in source,
    "retiring LOD expiry uses checked recovery-cache accounting":
        "let expired_bytes = self.retiring_lods.values()" in source and
        "self.recovery_cache_bytes.checked_sub(expired_bytes)" in source and
        "Horizon LOD recovery-cache accounting underflow" in source,
    "cache clearing recomputes retained allocations with checked addition":
        "let retained_section_bytes = self.cached_sections.values()" in source and
        "let retained_lod_bytes = self.cached_lods.values()" in source and
        "total.checked_add(section_recovery_bytes(section)" in source and
        "total.checked_add(lod_recovery_bytes(tile)" in source,
    "recovery-cache eviction does not mask accounting failures":
        "saturating_sub(removed_bytes)" not in source and
        "saturating_sub(expired_bytes)" not in source and
        "unwrap_or(usize::MAX)" not in source,
    "draw_sections closes its Runtime method before the next Runtime operation":
        "    pub(crate) fn draw_sections(" in source and
        "    pub(crate) fn draw_hud(" in source and
        source.index("    pub(crate) fn draw_sections(") < source.index("    pub(crate) fn draw_hud(") and
        source.index("    pub(crate) fn draw_hud(") < source.index("    pub(crate) fn present("),
    "dimension layout changes invalidate the far-terrain detail revision even when complete columns are unchanged":
        "let layout_changed = self.detail_min_y != min_y || self.detail_sections != sections;" in source and
        "let coverage_changed = layout_changed || old_complete != next_complete;" in source and
        "let next_revision = if coverage_changed" in source,
    "coverage changes clear old GPU and CPU LODs while retaining checked section-cache accounting":
        "if coverage_changed {" in source and
        "let retained_section_bytes = self.cached_sections.values()" in source and
        "self.ensure_context_current()?;" in source and
        "self.renderer.clear_lods()?;" in source and
        "self.cached_lods.clear();" in source and
        "self.retiring_lods.clear();" in source and
        "self.recovery_cache_bytes = retained_section_bytes;" in source,
    "asynchronous far meshes expose and validate the captured detail revision before staging":
        "pub(crate) fn detail_revision(&self) -> u64" in source and
        "expected_detail_revision: u64" in source and
        "if expected_detail_revision != self.detail_revision" in source and
        source.index("if expected_detail_revision != self.detail_revision") <
            source.index("self.check_lod_cache_budget(key, mesh.solid.len()", source.index("pub(crate) fn upload_lod_mesh(")),
}
queue_patcher = Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-native-lod-queue.py"
queue_source = queue_patcher.read_text(encoding="utf-8")
queue_checks = {
    "queued LOD uploads retain the detail revision captured when mesh generation completed":
        "detail_revision: u64" in queue_source and
        "expected_detail_revision: u64" in queue_source and
        "detail_revision: expected_detail_revision" in queue_source,
    "queue admission rejects a mesh that was already stale before it entered the queue":
        "if expected_detail_revision != self.detail_revision" in queue_source and
        "Rejecting stale GLES2 far mesh" in queue_source,
    "queued LOD uploads discard stale detail revisions instead of blocking newer work":
        "if *detail_revision != self.detail_revision" in queue_source and
        "self.upload_lod_mesh(\n                                *queued_generation, *detail_revision, *key, mesh," in queue_source,
    "detail-layout changes clear queued LOD operations before they can consume the new queue budget":
        "All queued LOD work was produced for the previous detail layout." in queue_source and
        "self.pending_lods.clear();" in queue_source and
        "self.pending_lod_bytes = 0;" in queue_source,
    "queued removals preflight operation count and byte accounting before mutating residency work":
        "let queued_bytes = self.pending_lod_queue_accounting()?;" in queue_source and
        "let replaced_bytes = self.pending_lods.iter().filter_map(|operation| match operation" in queue_source and
        "let next_count = self.pending_lods.len().checked_sub(replaced_count)" in queue_source and
        "let next_bytes = queued_bytes.checked_sub(replaced_bytes)" in queue_source and
        "if !lod_queue_operations_within_budget(next_count, self.in_flight_lod_operations)" in queue_source and
        queue_source.index("if !lod_queue_operations_within_budget(next_count, self.in_flight_lod_operations)") <
            queue_source.index("while let Some(operation) = self.pending_lods.pop_front()", queue_source.index("pub(crate) fn queue_lod_removal(")),
    "queued removal coalesces older upload and removal operations for the same tile":
        "PendingLodOperation::Upload { key: queued_key, .. }" in queue_source and
        "PendingLodOperation::Remove { key: queued_key, .. }" in queue_source and
        "self.pending_lods.push_back(PendingLodOperation::Remove { generation, key });" in queue_source,
    "failed queued GPU operations are restored at the front without losing their mesh":
        "if let Err(error) = result" in queue_source and
        "self.pending_lods.push_front(operation);" in queue_source and
        "return Err(error);" in queue_source,
    "successful and stale queued uploads release their tracked CPU byte budget":
        "let next_pending_bytes = self.pending_lod_bytes.checked_sub(operation_bytes)" in queue_source and
        "if *detail_revision != self.detail_revision {\n                        Ok(())" in queue_source and
        "self.pending_lod_bytes = next_pending_bytes;" in queue_source and
        queue_source.find("self.pending_lod_bytes = next_pending_bytes;") <
            queue_source.find("if let Err(error) = result") and
        "self.pending_lod_bytes = lod_queue_retry_pending_bytes(" in queue_source,
    "a zero-duration drain still makes bounded forward progress on one operation":
        "while !self.pending_lods.is_empty()" in queue_source and
        "(completed == 0 || started.elapsed() < budget)" in queue_source,
    "section coverage transitions and eviction flush queued far meshes":
        "A coverage transition makes all queued far meshes obsolete." in queue_source and
        '("    fn set_detail_section("' in queue_source and
        '("    pub(crate) fn remove_column("' in queue_source and
        '("    pub(crate) fn clear_sections("' in queue_source,
}
stream_patcher = Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-native-stream-adapter.py"
stream_source = stream_patcher.read_text(encoding="utf-8")
native_backend_patcher = Path(__file__).resolve().parents[1] / "patches/horizon-078/renderer-native-game-backend.py"
native_backend_source = native_backend_patcher.read_text(encoding="utf-8")
workflow_path = Path(__file__).resolve().parents[1] / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
workflow_source = workflow_path.read_text(encoding="utf-8")
adapter_checks = {
    "native stream adapter validates the revision-aware LOD upload signature":
        '"self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)"' in stream_source and
        '"self.upload_lod_mesh(generation, [key.0, key.1, key.2], mesh)"' not in stream_source,
    "native game backend compile-time dispatch passes the captured revision to LOD upload and queue":
        "let revision = super::NativeTerrainStreamBackend::native_lod_detail_revision(backend);" in native_backend_source and
        "backend, generation, revision, (0, 0, 0), mesh," in native_backend_source and
        "backend, generation, revision, (0, 0, 0), mesh.clone()," in native_backend_source,
    "workflow installs native streaming adapters before running the combined LOD backend checker":
        workflow_source.count("python3 tools/check_android5_lod_backend.py") == 1 and
        workflow_source.index("python3 patches/horizon-078/gles2-native-stream-adapter.py") <
            workflow_source.index("python3 patches/horizon-078/gles2-native-lod-queue.py") <
            workflow_source.index("python3 patches/horizon-078/renderer-native-game-backend.py") <
            workflow_source.index("python3 tools/check_android5_lod_backend.py"),
}
checks.update(queue_checks)
checks.update(adapter_checks)

for label, passed in checks.items():
    if not passed:
        raise SystemExit(f"FAIL: {label}")
    print(f"PASS: {label}")
