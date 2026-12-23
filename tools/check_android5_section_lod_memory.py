#!/usr/bin/env python3
"""Fail-closed source checker for Android 5 section/LOD peak memory budgets."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def ordered(source: str, before: str, after: str, message: str) -> None:
    first = source.find(before)
    second = source.find(after, first + len(before)) if first >= 0 else -1
    require(first >= 0 and second > first, message)


def main() -> None:
    cpp_h = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h").read_text(encoding="utf-8")
    cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
    rust = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
    lod = (ROOT / "patches/horizon-078/gles2-native-lod-queue.py").read_text(encoding="utf-8")
    section = (ROOT / "patches/horizon-078/game/stream_upload.rs").read_text(encoding="utf-8")
    game_patcher = (ROOT / "patches/horizon-078/game-stream-upload-drain.py").read_text(encoding="utf-8")
    stream_patcher_test = (ROOT / "tools/test_android5_game_stream_upload_patcher.py").read_text(encoding="utf-8")
    terrain_checker = (ROOT / "tools/check_gles2_terrain_renderer.py").read_text(encoding="utf-8")
    doc = (ROOT / "patches/horizon-078/ANDROID5-GAME-STREAMING-MIGRATION.md").read_text(encoding="utf-8")

    # GPU VBOs: 32 MiB is the final resident cap; 48 MiB is the explicit
    # transient old+new allocation cap shared by near sections and far LODs.
    require("kMaximumResidentTerrainVboBytes = 32u * 1024u * 1024u" in cpp_h,
            "GPU resident cap must remain 32 MiB")
    require("kMaximumTerrainVboReplacementPeakBytes = 48u * 1024u * 1024u" in cpp_h,
            "GPU replacement peak cap must be explicit at 48 MiB")
    require("terrain_vbo_replacement_peak_within_budget(" in cpp_h
            and "kMaximumTerrainVboReplacementPeakBytes - 1, 1" in cpp_h
            and "kMaximumTerrainVboReplacementPeakBytes, 0" in cpp_h
            and "kMaximumTerrainVboReplacementPeakBytes, 1" in cpp_h,
            "C++ must have under/exact/over compile-time boundary assertions")
    section_upload = cpp[cpp.index("bool Gles2TerrainRenderer::upload_section("):cpp.index("void Gles2TerrainRenderer::remove_section(")]
    lod_upload = cpp[cpp.index("bool Gles2TerrainRenderer::upload_lod("):cpp.index("void Gles2TerrainRenderer::remove_lod(")]
    for name, body, error in (
        ("section", section_upload, "GLES2 section VBO replacement peak exceeds the 48 MiB old+new budget"),
        ("LOD", lod_upload, "GLES2 LOD VBO replacement peak exceeds the 48 MiB old+new budget"),
    ):
        require("terrain_vbo_replacement_peak_within_budget(resident_bytes_, replacement_bytes)" in body,
                f"{name} VBO must count used_bytes + new_bytes before allocation")
        require(error in body, f"{name} VBO must report a fail-closed peak-cap rejection")
        ordered(body, "terrain_vbo_replacement_peak_within_budget(resident_bytes_, replacement_bytes)",
                "upload_buffer(", f"{name} peak check must precede new GL buffer allocation")
        require("replacement_bytes > kMaximumResidentBytes - retained_bytes" in body,
                f"{name} final resident bytes must still fit the 32 MiB cap after replacement")

    # CPU recovery cache: retain the 32 MiB steady-state cap, and reject an
    # old+new 48 MiB peak before the duplicate Vec is reserved/copied.
    require("MAX_TERRAIN_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024" in rust,
            "CPU recovery steady-state cap must remain 32 MiB")
    require("MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES: usize = 48 * 1024 * 1024" in rust,
            "CPU recovery replacement peak must be explicit at 48 MiB")
    require("fn terrain_recovery_replacement_peak_within_budget(" in rust
            and "replacement_peak_budget_accepts_under_and_exact_but_rejects_over" in rust,
            "Rust recovery helper and under/exact/over boundary test are required")
    for method in ("fn check_section_cache_budget(", "fn check_lod_cache_budget(",
                   "fn upload_section(", "fn upload_lod("):
        # The file also embeds the lower-level native bridge methods with the
        # same names. Check the Runtime implementation, which is the final
        # occurrence and owns the recovery-cache accounting.
        start = rust.rfind(method)
        require(start >= 0, f"Rust recovery method missing: {method}")
        body = rust[start: start + 9000]
        require("terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes," in body,
                f"{method} must count old cached bytes + replacement bytes")
    for method, copy_marker in (("fn upload_horizon_section(", "copy_section_vertices(&mesh.solid"),
                                ("fn upload_lod_mesh(", "copy_section_vertices(&mesh.solid")):
        start = rust.find(method)
        require(start >= 0, f"Rust upload entry point missing: {method}")
        body = rust[start: start + 10000]
        ordered(body, "self.check_section_cache_budget(", copy_marker,
                "section cache preflight must precede duplicate vertex staging") if "section" in method else ordered(
                    body, "self.check_lod_cache_budget(", copy_marker,
                    "LOD cache preflight must precede duplicate vertex staging")
    section_entry = rust[rust.index("pub(crate) fn upload_horizon_section("):]
    ordered(section_entry, "self.check_section_cache_budget(",
            "super::gles2_native::visible_solid_ranges(",
            "section peak preflight must precede packed solid-range Vec reservation")
    require("mesh.sides.quads() as usize).checked_mul(2)" in section_entry,
            "section preflight must count the packed range Vec's full reserved capacity")

    # LOD queue: pending source + staging copy remain accounted through the
    # synchronous upload. Failure moves the same bytes back to the front once.
    for marker in (
        "in_flight_lod_bytes: usize",
        "in_flight_lod_operations: usize",
        "bytes.checked_mul(2)",
        "queued_bytes.checked_add(bytes)",
        "mesh.block_entities.capacity()",
        "mesh.lights.capacity()",
        "std::mem::size_of::<horizon_client::mesher::SectionMesh>()",
        "self.in_flight_lod_bytes = in_flight_bytes;",
        "self.in_flight_lod_operations = 1;",
        "lod_queue_peak_within_budget(next_pending_bytes, in_flight_bytes)",
        "fn lod_queue_peak_with_largest_pending(",
        "largest_pending_bytes.checked_add(in_flight_bytes)",
        "lod_queue_peak_with_largest_pending(measured, largest_pending, self.in_flight_lod_bytes)",
        "lod_queue_peak_with_largest_pending(next_bytes, next_largest, self.in_flight_lod_bytes)",
        "lod_queue_operations_within_budget(next_count, self.in_flight_lod_operations)",
        "self.pending_lods.push_front(operation);",
        "lod_queue_retry_pending_bytes(",
        "drop(operation);",
        "self.in_flight_lod_bytes = 0;",
        "queued_plus_in_flight_lod_bytes_accept_under_exact_and_reject_over",
        "queued_lod_reserves_largest_pending_staging_copy",
        "queued_plus_in_flight_lod_operations_accept_under_exact_and_reject_over",
        "failed_lod_upload_restores_queued_bytes_once_after_dropping_staging",
    ):
        require(marker in lod, f"LOD in-flight/retry accounting missing {marker}")
    failure = lod[lod.index("if let Err(error) = result {"):lod.index("drop(operation);", lod.index("if let Err(error) = result {"))]
    ordered(failure, "self.pending_lods.push_front(operation);", "lod_queue_retry_pending_bytes(",
            "LOD failure must requeue source before restoring queued bytes")
    ordered(failure, "lod_queue_retry_pending_bytes(", "self.in_flight_lod_bytes = 0;",
            "LOD failure must restore queued bytes once before clearing in-flight accounting")
    for marker in (
        "self.pending_lods.clear();",
        "self.in_flight_lod_bytes = 0;",
        "self.in_flight_lod_operations = 0;",
        "600 ms fade",
        "retiring_lods",
    ):
        require(marker in lod + doc, f"LOD lifecycle/fade contract missing {marker}")

    # The Game section queue is a distinct live queue (not the currently
    # disconnected Gles2SectionQueue adapter). Count all SectionMesh Vec
    # capacities and the inline struct; reserve the largest source+staging copy.
    require("const MAX_PENDING_SECTION_UPLOADS: usize = 512;" in section,
            "Game pending section queue must cap distinct keys at 512")
    require("const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;" in section,
            "Game pending section queue must have a 32 MiB source+staging peak cap")
    require("const MAX_SECTION_UPLOAD_SOURCE_BYTES: u64 = MAX_PENDING_SECTION_UPLOAD_BYTES / 2;" in section
            and "const MAX_DEFERRED_SECTION_RETRIES: usize = 4096;" in section
            and "const MAX_SECTION_RETRIES_PER_FRAME: usize = 32;" in section,
            "temporary retries and the terminal 16 MiB source cap must remain bounded")
    require("while index < pending.len()" in section
            and "let stale = pending.swap_remove(index);" in section
            and "drop(stale);" in section
            and "drop(item);" in section
            and "drop(replaced_mesh);" in section
            and "dropped_bytes.checked_add(bytes)" in section
            and "dropped_count.saturating_add(1)" in section
            and "removed_stale || pending.len() <= 64" in section,
            "stale, rejected and replaced meshes must be dropped immediately, byte-accounted and returned to Streaming without starving queue drain")
    for marker in (
        "total.checked_add(next_largest)",
        "used.checked_add(bytes)",
        "free_bytes.checked_add(replaced_bytes)",
        "free_bytes.checked_add(pending_bytes)",
        "if bytes > MAX_SECTION_UPLOAD_SOURCE_BYTES",
        "pending.push((key, mesh));",
        "pending_bytes = pending_bytes.checked_sub(bytes)",
        "pending.push((key, mesh));\n            return DrainOutcome { free, dropped_bytes, dropped_count, error: Some(error), queue_full, retry, oversized }",
        "section_queue_caps_retained_keys_at_512_and_preserves_existing_work",
        "pending_queue_accepts_exact_inflight_peak_and_rejects_over_half_budget_mesh",
        "over_budget_same_key_replacement_preserves_old_pending_mesh_for_retry",
        "same_key_replacement_retry_waits_until_old_pending_mesh_drains",
        "temporary_queue_saturation_returns_exact_loaded_retry_keys",
        "byte_saturated_queue_drops_rejected_new_source_and_still_drains_old_work",
        "individually_oversized_mesh_is_terminal_and_never_scheduled_for_retry",
        "deferred_retries_wait_for_idle_then_retry_at_most_32_loaded_keys",
        "deferred_retries_deduplicate_and_discard_unloaded_keys",
        "unloaded_deferred_keys_are_pruned_while_upload_queue_is_busy",
        "deferred_retry_storage_is_bounded_and_reports_overflow",
        "pub(super) retry: Vec<SectionKey>",
        "pub(super) oversized: Vec<SectionKey>",
        "pub(super) fn defer_retries(",
        "pub(super) fn retry_deferred(",
    ):
        require(marker in section, f"Section queue fail-closed/retry contract missing {marker}")
    retry_body = section.split("pub(super) fn retry_deferred(", 1)[1].split(
        "/// Count allocator capacity", 1
    )[0]
    require("dirty(*key);" in retry_body and "Vec::with_capacity" not in retry_body
            and "Vec::new()" not in retry_body,
            "idle-only deferred retries must not allocate a temporary collection each frame")
    require("stream_upload::section_mesh_capacity_bytes(mesh)" in game_patcher,
            "Game must use the checked SectionMesh capacity byte helper")
    require("stream_upload::section_mesh_dropped_capacity_bytes(" in game_patcher
            and "section_mesh_dropped_capacity_bytes" in section
            and "queue_bytes.checked_sub(inline_headers)" in section
            and "dropped_mesh_capacity_subtracts_exact_inline_section_headers" in section,
            "Game must release only vector-capacity reservations after subtracting one inline SectionMesh header per dropped mesh")
    for field in ("solid", "translucent", "block_entities", "lights", "sprite_layers"):
        require(f"capacity_bytes(&mesh.{field})" in section,
                f"Section queue byte accounting must include {field} capacity")
    require("std::mem::size_of::<horizon_client::mesher::SectionMesh>()" in section,
            "Section queue byte accounting must include inline Sides/Vec headers/mesh metadata")
    require("outcome.queue_full" in game_patcher and "32 MiB source+staging memory cap" in game_patcher,
            "Game must log fail-closed section queue saturation")
    require("outcome.retry" in game_patcher and "outcome.oversized" in game_patcher
            and "4096-key cap" in game_patcher,
            "Game must defer temporary rejection keys, cap storage and report terminal oversized meshes")
    require("stream_upload::retry_deferred(" in game_patcher
            and "self.pending_uploads.is_empty()" in game_patcher
            and "streaming.update(&mut self.world)" in game_patcher,
            "Game must retry at most 32 deferred keys only while idle and before Streaming::update")
    require("deduplicated deferred list" in doc and "larger than 16 MiB is terminal" in doc
            and "disables automatic retry" in doc,
            "Game streaming documentation must describe bounded retry and terminal oversize behavior")
    require("const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;" in stream_patcher_test,
            "section upload patcher regression must check the cap")
    require("kMaximumTerrainVboReplacementPeakBytes" in terrain_checker
            and "48 MiB old+new budget" in terrain_checker,
            "existing native renderer checker must validate new peak-cap markers")

    # Upstream's separate 512-key Gles2SectionQueue has a caller-supplied
    # byte cap, but is not connected to the live Game completion path.
    adapter = (ROOT / "patches/horizon-078/gles2-terrain-adapter.py").read_text(encoding="utf-8")
    adapter_doc = (ROOT / "patches/horizon-078/ANDROID5-GLES2-BACKEND-CONTRACT.md").read_text(encoding="utf-8")
    require("MAX_PENDING_SECTIONS: usize = 512" in adapter
            and "payload.byte_len()" in adapter
            and "self.max_bytes" in adapter
            and "packed.try_reserve_exact(capacity)" in adapter
            and "existing.count(old_reserve) == 1" in adapter,
            "the separate GLES2 adapter queue must retain its byte+512-key guards")
    require("not yet connected to Horizon's meshing completion path" in adapter_doc,
            "document the separate adapter queue's disconnected status")
    require("32 MiB per-drain peak" in doc
            and "Each Android mesh worker reserves 16 MiB" in doc
            and "mailbox/deferred/Game-pending ownership ledger is capped at 32 MiB" in doc
            and "Both blocking and" in doc
            and "clear the drain flag only after their save work finishes" in doc
            and "every `MeshDeferred` result restores its loaded section's dirty key" in doc,
            "document the producer-result byte budget, save-drain lifecycle and remaining transient-allocation caveat")

    tests = (ROOT / "tools/test_android5_section_lod_memory.py").read_text(encoding="utf-8")
    for marker in (
        "test_gpu_old_plus_new_peak_under_exact_over",
        "test_cpu_recovery_old_plus_new_peak_under_exact_over",
        "test_section_queue_reserves_source_and_staging_before_pop",
        "test_lod_queue_counts_source_and_staging_until_finish",
        "test_lod_queue_admission_reserves_largest_pending_staging_copy",
        "test_lod_operation_count_includes_one_in_flight_operation",
    ):
        require(marker in tests, f"Dedicated memory regression tests missing {marker}")

    print("PASS: GPU/CPU old+new replacement peaks, LOD queued+in-flight plus largest-pending staging reservation, and 512-key section queue guards")
    print("PASS: separate Gles2SectionQueue byte cap and Android producer-result reservation/save-drain budget are documented and checked")


if __name__ == "__main__":
    main()
