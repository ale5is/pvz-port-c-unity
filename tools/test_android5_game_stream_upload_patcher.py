#!/usr/bin/env python3
"""Verify the Game upload patcher applies once and is idempotent."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PATCHER = REPO / "patches/horizon-078/game-stream-upload-drain.py"

ANDROID_RELEASE_PATTERN = re.compile(
    r'#\[cfg\(target_os = "android"\)\]\s*\{\s*'
    r'let dropped_reservation_bytes = stream_upload::section_mesh_dropped_capacity_bytes\(\s*'
    r'outcome\.dropped_bytes,\s*outcome\.dropped_count,\s*\)\s*'
    r'\.expect\("queue byte accounting includes one inline header per dropped mesh"\);\s*'
    r'self\.streaming\.release_mesh_results\(dropped_reservation_bytes, outcome\.dropped_count\);\s*'
    r'\}\s*self\.streaming\.free\(outcome\.free\);'
)


def assert_android_release_order(game: str, label: str) -> None:
    matches = list(ANDROID_RELEASE_PATTERN.finditer(game))
    if len(matches) != 1:
        raise SystemExit(f"{label}: Android release block must appear exactly once and precede successful mesh recycling")
    cfg_at = matches[0].start()
    helper_at = game.index("stream_upload::section_mesh_dropped_capacity_bytes(", cfg_at)
    release_at = game.index("self.streaming.release_mesh_results(dropped_reservation_bytes, outcome.dropped_count);", helper_at)
    free_at = game.index("self.streaming.free(outcome.free);", release_at)
    if not (cfg_at < helper_at < release_at < free_at):
        raise SystemExit(f"{label}: release must remain inside Android cfg and run before Streaming::free")

GAME = r'''use std::time::Duration;

mod game_tests;

struct Renderer;
struct Game {
    pending_uploads: Vec<((i32, i32, i32), horizon_client::mesher::SectionMesh)>,
}
trait GameRendererBackend {
    fn configure_hud(&mut self, atlas: &HudAtlas);
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn upload_section(
        &mut self,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::upload_native_section(
            self, generation, key, mesh, eye_in_section,
        )
    }
}
impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, _atlas: &HudAtlas) {}
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }
}

impl Game {
    fn new() -> Self {
        Self {
            pending_uploads: Vec::new(),
        }
    }
    fn clear_world(&mut self) {
        self.pending_uploads.clear();
    }
    fn upload(&mut self) {
        let (uploads, unloaded) =
            horizon_client::spans::time("streaming", || self.streaming.update(&mut self.world));
            let g = &self.settings.horizon;
            let mobile_uploads =
                cfg!(target_os = "android") && self.options.execution_role.is_client();
            let budgeted = g.chunk_updates > 0 || g.upload_budget_kib > 0 || mobile_uploads;
            let fast_path = !budgeted
                && self.pending_uploads.is_empty()
                && uploads.len() <= AUTO_UPLOADS_AT_ONCE;
            if fast_path {
                for (key, mesh) in uploads {
                    renderer.upload(key, mesh);
                }
            }
            self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)));
    }
}
'''

with tempfile.TemporaryDirectory(prefix="android5-game-stream-upload-") as temp:
    root = Path(temp)
    game_dir = root / "crates/horizon-client/src/game"
    game_dir.mkdir(parents=True)
    game_path = root / "crates/horizon-client/src/game.rs"
    game_path.write_text(GAME, encoding="utf-8")
    remote_path = game_dir / "remote.rs"
    packs_path = game_dir / "packs.rs"
    dispense_fixture_path = game_dir / "dispense_fixture.rs"
    sculk_fixture_path = game_dir / "sculk_fixture.rs"
    gfx_dir = root / "crates/horizon-client-render/src"
    gfx_dir.mkdir(parents=True)
    gfx_path = gfx_dir / "gfx.rs"
    remote_path.write_text("impl Game {\n    fn reset_remote(&mut self) {\n        self.pending_uploads.clear();\n    }\n}\n", encoding="utf-8")
    packs_path.write_text("impl Game {\n    fn reload_pack(&mut self) {\n        self.pending_uploads.clear();\n    }\n}\n", encoding="utf-8")
    dispense_fixture_path.write_text("impl Game {\n    fn reset_fixture(&mut self) {\n        self.world = World::new(self.air, 1);\n    }\n}\n", encoding="utf-8")
    sculk_fixture_path.write_text("impl Game {\n    fn reset_sculk(&mut self) {\n        self.world = World::new(self.air, 0);\n    }\n}\n", encoding="utf-8")
    gfx_path.write_text(
        "impl horizon_render_api::TerrainStreamBackend<SectionMesh> for Renderer {\n"
        "    fn upload_section(&mut self, key: SectionKey, mesh: &SectionMesh) {\n"
        "        Renderer::upload(self, key, mesh);\n"
        "    }\n"
        "}\n"
        "impl horizon_render_api::NativeTerrainStreamBackend<SectionMesh> for Renderer {\n"
        "    fn upload_native_section(&mut self, generation: WindowGeneration, key: SectionKey, mesh: &SectionMesh, eye: [f32; 3]) -> Result<(), RenderBackendError> {\n"
        "        TerrainStreamBackend::upload_section(self, key, mesh);\n"
        "        Ok(())\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    command = [sys.executable, str(PATCHER), str(root)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise SystemExit(f"Patcher attempt 1 failed:\n{result.stdout}\n{result.stderr}")
    assert_android_release_order(game_path.read_text(encoding="utf-8"), "fresh patch")
    # Simulate a previously generated helper before the mutability correction;
    # replay must normalize both the Game binding and helper without conflict.
    game_text = game_path.read_text(encoding="utf-8")
    helper_path = game_dir / "stream_upload.rs"
    helper_text = helper_path.read_text(encoding="utf-8")
    game_text = game_text.replace(
        "let mut budget = (!fast_path).then(|| {",
        "let budget = (!fast_path).then(|| {",
        1,
    )
    helper_text = helper_text.replace(
        "let budget = budget.expect(",
        "let mut budget = budget.expect(",
        1,
    )
    game_path.write_text(game_text, encoding="utf-8")
    helper_path.write_text(helper_text, encoding="utf-8")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise SystemExit(f"Patcher attempt 2 failed:\n{result.stdout}\n{result.stderr}")
    game = game_path.read_text(encoding="utf-8")
    assert_android_release_order(game, "idempotent replay")
    helper = (game_dir / "stream_upload.rs").read_text(encoding="utf-8")
    if game.count("stream_upload::drain(") != 1 or game.count("mod stream_upload;") != 1:
        raise SystemExit("Patcher did not install exactly one Game upload helper")
    if game.count("fn upload_wait(&self) -> Duration { Duration::ZERO }") != 1:
        raise SystemExit("Patcher did not add the backend-neutral native wait default")
    if not re.search(r"fn upload_wait\(&self\) -> Duration\s*\{\s*self\.last_wait\s*\}", game):
        raise SystemExit("Patcher did not preserve WGPU last_wait through the trait adapter")
    if "fn failed_upload_retains_source_mesh_and_unvisited_queue()" not in helper:
        raise SystemExit("Patcher-generated Rust ownership regression test is missing")
    for marker in (
        "const MAX_PENDING_SECTION_UPLOADS: usize = 512;",
        "const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;",
        "used.checked_add(bytes)",
        "total.checked_add(next_largest)",
        "while index < pending.len()",
        "let stale = pending.swap_remove(index);",
        "let mut removed_stale = false;",
        "if had_fresh || removed_stale || pending.len() <= 64",
        "drop(item);",
        "pub(super) dropped_bytes: u64",
        "pub(super) dropped_count: usize",
        "dropped_bytes.checked_add(bytes)",
        "section_mesh_dropped_capacity_bytes",
        "queue_bytes.checked_sub(inline_headers)",
        "dropped_mesh_capacity_subtracts_exact_inline_section_headers",
        "free_bytes.checked_add(replaced_bytes)",
        "free_bytes.checked_add(pending_bytes)",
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
        "let mut pending: Vec<_> = (0..512).map(|id| ((id, 0, 0), id as u16)).collect();",
        "let mut deferred: Vec<SectionKey> = (0..MAX_DEFERRED_SECTION_RETRIES)",
        "|_, _| -> Result<(), &'static str>",
    ):
        if marker not in helper:
            raise SystemExit(f"Section upload queue memory contract is missing {marker}")
    if "let budget = budget.expect(" not in helper or "let mut budget = budget.expect(" in helper:
        raise SystemExit("UploadBudget's borrowed mutable reference should not require a mutable binding")
    if "largest_pending" in helper:
        raise SystemExit("Upload queue retains a stale unused largest_pending tracker")
    if "renderer.upload_section(key, mesh, eye_in_section)" not in game:
        raise SystemExit("Game WGPU adapter did not use the fallible backend upload method")
    if "stream_upload::section_mesh_capacity_bytes(mesh)" not in game or "outcome.queue_full" not in game:
        raise SystemExit("Game must account mesh vector capacities and report fail-closed section queue saturation")
    if "self.streaming.release_mesh_results(" not in game or "outcome.dropped_count" not in game or "self.streaming.free(outcome.free);" not in game:
        raise SystemExit("Game must release discarded producer bytes and recycle successfully uploaded meshes")
    if "stream_upload::section_mesh_dropped_capacity_bytes(" not in game:
        raise SystemExit("Game must subtract inline SectionMesh metadata before releasing vector-capacity reservations")
    if '#[cfg(target_os = "android")]' not in game[game.index("stream_upload::section_mesh_dropped_capacity_bytes(") - 200:game.index("stream_upload::section_mesh_dropped_capacity_bytes(")]:
        raise SystemExit("Dropped producer-byte accounting must not change the desktop WGPU path")
    if "let mut budget = (!fast_path).then(|| {" not in game:
        raise SystemExit("UploadBudget must be mutable before the optional budget is borrowed for drain")
    if game.count("deferred_upload_retries: Vec::new(),") != 1:
        raise SystemExit("Game deferred retry storage was not initialized exactly once")
    if game.index("stream_upload::retry_deferred(") > game.index("self.streaming.update(&mut self.world)"):
        raise SystemExit("Deferred keys must be re-dirtied before Streaming::update")
    if "stream_upload::defer_retries(" not in game or "outcome.oversized" not in game:
        raise SystemExit("Game must capture temporary retry keys and terminal oversized keys")
    if "self.deferred_upload_retries.clear();" not in remote_path.read_text(encoding="utf-8"):
        raise SystemExit("Remote world reset must clear deferred retries")
    if "self.deferred_upload_retries.clear();" not in packs_path.read_text(encoding="utf-8"):
        raise SystemExit("Resource reload must clear deferred retries")
    if "self.deferred_upload_retries.clear();" not in dispense_fixture_path.read_text(encoding="utf-8"):
        raise SystemExit("Dispense fixture world replacement must clear deferred retries")
    if "self.deferred_upload_retries.clear();" not in sculk_fixture_path.read_text(encoding="utf-8"):
        raise SystemExit("Sculk fixture world replacement must clear deferred retries")
    if "retry_deferred" not in helper or "deferred_retries_wait_for_idle_then_retry_at_most_32_loaded_keys" not in helper:
        raise SystemExit("Deferred retry helper regression tests are missing")
    if (
        helper.count("dropped_count = dropped_count.saturating_add(1);") != 5
        or helper.count("drop(item);") != 3
        or "drop(replaced_mesh);" not in helper
        or "dropped_count = dropped_count.saturating_add(uploads.len());" not in helper
        or "let stale = pending.swap_remove(index);" not in helper
        or "drop(stale);" not in helper
    ):
        raise SystemExit("Upload helper must report every stale, overflow, oversized, queue-full, replaced and unloaded mesh drop")
    checker = REPO / "tools/check_android5_game_stream_upload.py"
    result = subprocess.run(
        [sys.executable, str(checker), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise SystemExit(f"Generated Game source checker failed:\n{result.stdout}\n{result.stderr}")
    print(result.stdout, end="")

print("PASS: Game stream upload patcher applies after the backend contract and is idempotent.")
