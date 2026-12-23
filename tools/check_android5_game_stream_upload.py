#!/usr/bin/env python3
"""Check the generated Game upload helper and its WGPU-only call boundary."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_stream_upload.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
game_path = root / "crates/horizon-client/src/game.rs"
gfx_path = root / "crates/horizon-client-render/src/gfx.rs"
helper_path = root / "crates/horizon-client/src/game/stream_upload.rs"
remote_path = root / "crates/horizon-client/src/game/remote.rs"
packs_path = root / "crates/horizon-client/src/game/packs.rs"
dispense_fixture_path = root / "crates/horizon-client/src/game/dispense_fixture.rs"
sculk_fixture_path = root / "crates/horizon-client/src/game/sculk_fixture.rs"
if not all(path.is_file() for path in (
    game_path, gfx_path, helper_path, remote_path, packs_path, dispense_fixture_path, sculk_fixture_path
)):
    raise SystemExit("BLOCKED: generated Game streaming helper is missing")
game = game_path.read_text(encoding="utf-8")
gfx = gfx_path.read_text(encoding="utf-8")
helper = helper_path.read_text(encoding="utf-8")
remote = remote_path.read_text(encoding="utf-8")
packs = packs_path.read_text(encoding="utf-8")
dispense_fixture = dispense_fixture_path.read_text(encoding="utf-8")
sculk_fixture = sculk_fixture_path.read_text(encoding="utf-8")

for marker in (
    "mod stream_upload;",
    "stream_upload::drain(",
    "stream_upload::section_mesh_capacity_bytes(mesh)",
    "outcome.queue_full",
    "stream_upload::retry_deferred(",
    "stream_upload::defer_retries(",
    "outcome.oversized",
    "deferred_upload_retries: Vec<stream_upload::SectionKey>",
    "deferred_upload_retries.clear();",
    "4096-key cap",
    "16 MiB source upload cap",
    "automatic retry disabled",
    "renderer.upload_wait()",
    "self.streaming.release_mesh_bytes(",
    "stream_upload::section_mesh_dropped_capacity_bytes(",
    "self.streaming.free(outcome.free);",
):
    if marker not in game:
        raise SystemExit(f"BLOCKED: Game WGPU adapter is missing {marker}")
if not (
    "renderer.upload_section(key, mesh, eye_in_section)" in game
    or "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)" in game
):
    raise SystemExit("BLOCKED: Game section uploads are not dispatched through GameRendererBackend")
for marker in (
    "NativeTerrainStreamBackend::upload_native_section(",
    "NativeTerrainStreamBackend::window_generation(self)",
):
    if marker not in game:
        raise SystemExit(f"BLOCKED: Game native stream dispatch is missing {marker}")
for marker in (
    "impl horizon_render_api::TerrainStreamBackend<SectionMesh> for Renderer",
    "Renderer::upload(self, key, mesh)",
    "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer",
    "TerrainStreamBackend::upload_section(self, key, mesh)",
):
    if marker not in gfx:
        raise SystemExit(f"BLOCKED: WGPU stream adapter is missing {marker}")
for marker in (
    "while index < pending.len()",
    "let stale = pending.swap_remove(index);",
    "let mut removed_stale = false;",
    "if had_fresh || removed_stale || pending.len() <= 64",
    "pending.sort_unstable_by_key(|(key, _)| std::cmp::Reverse(distance(key)))",
    "budget.allows(bytes, started.elapsed())",
    "budget.record(bytes)",
    "const MAX_PENDING_SECTION_UPLOADS: usize = 512;",
    "const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;",
    "const MAX_SECTION_UPLOAD_SOURCE_BYTES: u64 = MAX_PENDING_SECTION_UPLOAD_BYTES / 2;",
    "const MAX_DEFERRED_SECTION_RETRIES: usize = 4096;",
    "const MAX_SECTION_RETRIES_PER_FRAME: usize = 32;",
    "pub(super) retry: Vec<SectionKey>",
    "pub(super) oversized: Vec<SectionKey>",
    "pub(super) fn defer_retries(",
    "pub(super) fn retry_deferred(",
    "if bytes > MAX_SECTION_UPLOAD_SOURCE_BYTES",
    "drop(item);",
    "total.checked_add(next_largest)",
    "used.checked_add(bytes)",
    "free_bytes.checked_add(replaced_bytes)",
    "free_bytes.checked_add(pending_bytes)",
    "queue_full: bool",
    "pub(super) fn capacity_bytes<T>(values: &Vec<T>) -> u64",
    "pub(super) fn section_mesh_capacity_bytes(mesh: &horizon_client::mesher::SectionMesh) -> u64",
    "section_mesh_dropped_capacity_bytes",
    "queue_bytes.checked_sub(inline_headers)",
    "Duration::from_millis(2)",
    "pending.push((key, mesh));",
    "pub(super) free: Vec<(SectionKey, Mesh)>",
    "pub(super) dropped_bytes: u64",
    "pub(super) dropped_count: usize",
    "dropped_bytes.checked_add(bytes)",
    "automatic_desktop_queue_keeps_its_two_millisecond_slice",
    "failed_upload_retains_source_mesh_and_unvisited_queue",
    "over_budget_same_key_replacement_preserves_old_pending_mesh_for_retry",
    "same_key_replacement_retry_waits_until_old_pending_mesh_drains",
    "temporary_queue_saturation_returns_exact_loaded_retry_keys",
    "byte_saturated_queue_drops_rejected_new_source_and_still_drains_old_work",
    "individually_oversized_mesh_is_terminal_and_never_scheduled_for_retry",
    "deferred_retries_wait_for_idle_then_retry_at_most_32_loaded_keys",
    "deferred_retries_deduplicate_and_discard_unloaded_keys",
    "unloaded_deferred_keys_are_pruned_while_upload_queue_is_busy",
    "deferred_retry_storage_is_bounded_and_reports_overflow",
    "let mut pending: Vec<_> = (0..512).map(|id| ((id, 0, 0), id as u16)).collect();",
    "let mut deferred: Vec<SectionKey> = (0..MAX_DEFERRED_SECTION_RETRIES)",
    "|_, _| -> Result<(), &'static str>",
):
    if marker not in helper:
        raise SystemExit(f"BLOCKED: backend-neutral upload helper is missing {marker}")
if "wgpu::" in helper or "winit::" in helper or "gles2_" in helper or "Runtime" in helper:
    raise SystemExit("BLOCKED: CPU upload policy acquired a graphics backend dependency")
if "largest_pending" in helper:
    raise SystemExit("BLOCKED: section upload peak accounting retains an unused stale largest_pending tracker")
if game.count("stream_upload::drain(") != 1:
    raise SystemExit("BLOCKED: Game must have exactly one section upload drain call")
retry_at = game.find("stream_upload::retry_deferred(")
update_at = game.find("self.streaming.update(&mut self.world)")
if retry_at < 0 or update_at < 0 or retry_at >= update_at:
    raise SystemExit("BLOCKED: deferred retries must run before Streaming::update")
if "let pending_empty = self.pending_uploads.is_empty();" not in game:
    raise SystemExit("BLOCKED: deferred retries must receive the pre-update pending queue state")
retry_body = helper.split("pub(super) fn retry_deferred(", 1)[1].split(
    "/// Count allocator capacity", 1
)[0]
if "dirty(*key);" not in retry_body or "Vec::with_capacity" in retry_body or "Vec::new()" in retry_body:
    raise SystemExit("BLOCKED: deferred retry path must not allocate a temporary collection each frame")
if game.count("self.pending_uploads.clear();") != game.count("self.deferred_upload_retries.clear();"):
    raise SystemExit(
        "BLOCKED: Game world/dimension clears must clear deferred retries with pending uploads "
        f"(pending={game.count('self.pending_uploads.clear();')}, deferred={game.count('self.deferred_upload_retries.clear();')})"
    )
for label, source in (("remote", remote), ("packs", packs)):
    if source.count("self.pending_uploads.clear();") != source.count("self.deferred_upload_retries.clear();"):
        raise SystemExit(f"BLOCKED: Game {label} lifecycle must clear deferred retries with pending uploads")
for label, source in (("dispense fixture", dispense_fixture), ("sculk fixture", sculk_fixture)):
    if source.count("self.world = World::new(") != source.count("self.deferred_upload_retries.clear();"):
        raise SystemExit(f"BLOCKED: Game {label} world resets must clear deferred retries")
if ("fn upload_wait(&self) -> Duration { Duration::ZERO }" not in game
        or "fn upload_wait(&self) -> Duration {\n        self.last_wait\n    }" not in game):
    raise SystemExit("BLOCKED: WGPU wait timing must be exposed through GameRendererBackend")
print("PASS: Game section upload policy is backend-neutral, fallible, and adapted through WGPU.")
