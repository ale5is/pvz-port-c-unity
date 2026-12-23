#!/usr/bin/env python3
"""Fail-closed source audit for Android's worker-to-Game mesh reservation.

The byte/count lease remains owned through Streaming and Game upload queues;
save-drain notifications keep only a bounded count slot so workers can resume
priority-queue work without allowing completed mesh results to accumulate.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "upstream/horizon-078"

ANDROID_RELEASE_PATTERN = re.compile(
    r'#\[cfg\(target_os = "android"\)\]\s*\{\s*'
    r'let dropped_reservation_bytes = stream_upload::section_mesh_dropped_capacity_bytes\(\s*'
    r'outcome\.dropped_bytes,\s*outcome\.dropped_count,\s*\)\s*'
    r'\.expect\("queue byte accounting includes one inline header per dropped mesh"\);\s*'
    r'self\.streaming\.release_mesh_results\(dropped_reservation_bytes, outcome\.dropped_count\);\s*'
    r'\}\s*self\.streaming\.free\(outcome\.free\);'
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main() -> None:
    streaming = (SOURCE / "crates/horizon-client-render/src/streaming.rs").read_text(encoding="utf-8")
    game = (SOURCE / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
    remote = (SOURCE / "crates/horizon-client/src/game/remote.rs").read_text(encoding="utf-8")
    packs = (SOURCE / "crates/horizon-client/src/game/packs.rs").read_text(encoding="utf-8")
    upload = (SOURCE / "crates/horizon-client/src/game/stream_upload.rs").read_text(encoding="utf-8")

    require("ANDROID_MESH_RESULT_RESERVATION_BYTES: usize = 16 << 20" in streaming
            and "ANDROID_MESH_RESULT_BUDGET_BYTES: usize = 32 << 20" in streaming
            and "ANDROID_MESH_RESULT_COUNT_BUDGET: usize = 512" in streaming,
            "Android producer must reserve 16 MiB before meshing against 32 MiB and 512 outstanding-result caps")
    require("mesh_usage: Mutex<MeshBudgetState>" in streaming
            and re.search(r"bytes:\s*usize,\s*count:\s*usize,", streaming)
            and "mesh_space: Condvar" in streaming
            and "mesh_draining: AtomicBool" in streaming
            and "mesh_budget: usize" in streaming
            and "mesh_count_budget: usize" in streaming,
            "Mailbox must own the shared byte/count counters, wakeup and explicit budgets")
    require("mesh_waiters: AtomicUsize" in streaming
            and "fn waiting_mesh_workers(&self) -> usize" in streaming
            and "self.mesh_waiters.fetch_add(1, Ordering::SeqCst);" in streaming,
            "concurrency tests must observe a worker after it has entered the actual Condvar wait")
    require("fn reserved_mesh_count(&self) -> usize" in streaming
            and "mailbox_bounds_zero_byte_results_by_count_until_game_releases_them" in streaming
            and "mailbox.release_mesh_results(0, 1);" in streaming,
            "zero-byte meshes must retain a bounded result slot until the Game releases them")
    require("fn reserve_deferred_mesh_result(&self, stop: &AtomicBool) -> bool" in streaming
            and "mailbox_deferred_results_are_count_bounded_during_save_drain" in streaming
            and "used.count >= self.mesh_count_budget" in streaming
            and "used.count += 1;" in streaming,
            "deferred mesh notifications must retain count-only slots while draining and remain bounded")
    reserve = streaming[streaming.index("fn reserve_mesh_bytes<'a>"):streaming.index("fn release_mesh_results(")]
    require("checked_add(bytes)" in reserve and "self.mesh_budget" in reserve
            and "used.count >= self.mesh_count_budget" in reserve
            and "self.mesh_space.wait(used)" in reserve and "stop.load(Ordering::Relaxed)" in reserve,
            "worker reservation must use checked byte/count admission, block only workers and cancel on shutdown")
    require("self.mesh_draining.load(Ordering::Relaxed)" in reserve
            and "fn begin_mesh_drain(&self)" in streaming
            and "fn end_mesh_drain(&self)" in streaming,
            "blocking save/close paths must wake and temporarily defer mesh jobs rather than deadlock")
    require("fn commit(mut self, actual_bytes: usize) -> bool" in streaming
            and "self.mailbox.release_mesh_results(self.bytes - actual_bytes, 0)" in streaming
            and "self.mailbox.release_mesh_results(self.bytes, 0);" in streaming
            and "self.count = 0;" in streaming
            and "impl Drop for MeshReservation" in streaming,
            "reservation must shrink byte usage but retain its count slot until Streaming releases the result")
    worker_start = streaming.index("Job::Mesh(x, sy, z, region, seq, settings) => {")
    worker_end = streaming.index("shared.done.send(done);", worker_start)
    worker = streaming[worker_start:worker_end]
    update = streaming[streaming.index("pub fn update("):streaming.index("pub fn save(")]
    require(worker.index("reserve_mesh_bytes(") < worker.index("mesher.mesh_reusing(")
            and "mesh.capacity_bytes()" in worker,
            "worker must reserve before mesh output allocation and measure retained vector capacities")
    require("Done::MeshRejected(x, sy, z, mesh_bytes, seq)" in worker
            and "MeshRejected(i32, i32, i32, usize, u64)" in streaming,
            "an individual result above 16 MiB must be dropped and reported, not block forever")
    require("Done::MeshDeferred(x, sy, z, seq)" in worker
            and "MeshDeferred(i32, i32, i32, u64)" in streaming,
            "mesh jobs blocked by an active save drain must defer without allocating or retaining a result")
    require("reserve_deferred_mesh_result(&shared.stop)" in worker
            and "Done::WorkerStopped" in worker
            and "return;" not in worker
            and "if let Done::WorkerStopped = &done" in streaming
            and streaming.index("if let Done::WorkerStopped = &done") < streaming.index("shared.done.send(done);")
            and "Done::WorkerStopped => unreachable!" in update,
            "workers must publish bounded deferred results during save drain, then service non-mesh jobs; shutdown must exit outside the Done closure")
    require(re.search(r"drop\(mesh\);\s*let _ = mesh_reservation\.commit\(mesh_bytes\);", worker),
            "oversized output buffers must be dropped before their byte reservation is released")
    require("Done::MeshRejected(x, sy, z, bytes, seq)" in update
            and "Done::MeshDeferred(x, sy, z, seq)" in update
            and update.count("self.shared.done.release_mesh_results(0, 1);") == 2
            and "self.meshing.remove(&key)" in update
            and "world.dirty_sections.insert(key);" in update,
            "terminal oversized results must stop retrying; save-deferred results must restore dirty keys for the next frame")
    free = streaming[streaming.index("pub fn free("):streaming.index("pub fn forget(")]
    require("#[cfg(target_os = \"android\")]" in free
            and "self.shared.meshes.try_lock()" in free
            and "Err(TryLockError::WouldBlock) => Some(mesh)" in free
            and re.search(r"released_bytes\s*=\s*released_bytes\s*\.checked_add\(bytes\)", free)
            and "let released_count = meshes.len();" in free
            and "self.shared.done.release_mesh_results(released_bytes, released_count)" in free,
            "Android release must never wait for a worker blocked on producer capacity")
    require("meshes.reserve_exact(Self::COUNT);" in streaming,
            "Android event-thread pool return must not grow the bounded pool Vec during a frame")
    require("#[cfg(not(target_os = \"android\"))]" in free
            and "self.submit(None, 0, Job::Free(meshes));" in free,
            "desktop WGPU worker-owned mesh recycling must remain unchanged")
    require("self.shared.done.wake_mesh_waiters();" in streaming,
            "Streaming shutdown must wake blocked producers before joining workers")
    require("pub fn release_mesh_results(&self, bytes: usize, count: usize)" in streaming,
            "Game upload queue discards must return exact producer bytes and count to the same Streaming mailbox")
    require('#[cfg(not(target_os = "android"))]' in free
            and "self.submit(None, 0, Job::Free(meshes));" in free,
            "desktop WGPU must retain its original worker-owned asynchronous free path")
    save = streaming[streaming.index("pub fn save("):streaming.index("pub fn poll_save(")]
    poll = streaming[streaming.index("pub fn poll_save("):streaming.index("impl Drop for Streaming")]
    drop = streaming[streaming.index("impl Drop for Streaming"):streaming.index("/// The queued jobs")]
    require("begin_mesh_drain" in save and "end_mesh_drain" in save
            and "Some(Done::Meshed" in save and "self.free(vec![(key, mesh)])" in save
            and save.count("world.dirty_sections.insert(key);") == 4
            and "Done::Decorated(x, z, region, finals, writes)" in save
            and "Done::Saved(protos) => self.receive_saved(protos)" in save
            and "Done::Generated(chunk) => self.receive_generated(chunk, world)" in save
            and "Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view)" in save
            and "Done::MeshRejected(x, sy, z, bytes, seq)" in save
            and save.count("self.shared.done.release_mesh_results(0, 1);") == 4
            and save.count("Done::MeshDeferred(x, sy, z, seq)") == 2
            and save.count("Done::Meshed(x, sy, z, mesh, seq)") == 2,
            "blocking saves must release completed results, restore deferred dirty sections and resume the mailbox on return")
    require("begin_mesh_drain" in poll and "Done::Meshed" in poll
            and "self.free(vec![(key, mesh)])" in poll
            and poll.count("Done::MeshDeferred") == 2
            and poll.count("Done::Meshed") == 2
            and poll.count("world.dirty_sections.insert(key);") == 4
            and "Done::Decorated(x, z, region, finals, writes)" in poll
            and "Done::Saved(protos) => self.receive_saved(protos)" in poll
            and "Done::Generated(chunk) => self.receive_generated(chunk, world)" in poll
            and "Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view)" in poll
            and "Done::MeshRejected(x, sy, z, bytes, seq)" in poll
            and poll.count("self.shared.done.release_mesh_results(0, 1);") == 4
            and re.search(r"if complete\s*\{\s*self\.shared\.done\.end_mesh_drain\(\);\s*\}", poll),
            "incremental saves must drain deferred completions, completed meshes and rejected results, then resume producers only after all writes finish")
    poll_deferred_end = poll.index("while let Some(done) = self.shared.done.try_recv()")
    poll_deferred_drain = poll[:poll_deferred_end]
    require(poll_deferred_drain.index("let started = std::time::Instant::now();")
            < poll_deferred_drain.index("self.shared.done.begin_mesh_drain();")
            and "if started.elapsed() >= std::time::Duration::from_millis(2)" in poll_deferred_drain
            and "self.deferred.extend(deferred);" in poll_deferred_drain
            and "return false;" in poll_deferred_drain,
            "incremental deferred-result draining must honor the existing 2ms frame budget without dropping unprocessed results")
    require("begin_mesh_drain" in drop and "Some(Done::Meshed" in drop
            and "Done::MeshRejected(_, _, _, _, _) =>" in drop
            and "Some(Done::MeshRejected(_, _, _, _, _)) =>" in drop
            and "Done::MeshDeferred(_, _, _, _) =>" in drop
            and "Some(Done::MeshDeferred(_, _, _, _)) =>" in drop
            and drop.count("self.shared.done.release_mesh_results(0, 1);") == 4,
            "Streaming drop must wake producers and release completed meshes while waiting for saves")
    require("Done::Saved(_) => self.saving -= 1" in drop,
            "Streaming drop must account for Saved results already held in the deferred queue")
    wake_at = drop.index("self.shared.done.wake_mesh_waiters();")
    require('#[cfg(target_os = "android")]' in drop[max(0, wake_at - 80):wake_at],
            "desktop Streaming drop must retain its original worker lifecycle")
    for name in (
        "mailbox_reservations_block_at_the_exact_byte_budget_and_wake_on_release",
        "mailbox_commit_transfers_only_actual_mesh_capacity_to_streaming_release",
        "mailbox_bounds_zero_byte_results_by_count_until_game_releases_them",
        "mailbox_rejects_mesh_larger_than_the_reservation_but_holds_count_until_consumed",
        "mailbox_mesh_drain_wakes_blocked_producers_and_restores_admission_after_save",
        "mailbox_deferred_results_are_count_bounded_during_save_drain",
        "mailbox_shutdown_wakes_worker_waiting_for_deferred_count_capacity",
    ):
        require(name in streaming, f"Rust mailbox regression test is missing: {name}")

    def assert_release_calls_android_only(source: str, label: str) -> None:
        call = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
        offset = 0
        while True:
            found = source.find(call, offset)
            if found < 0:
                break
            line_start = source.rfind("\n", 0, found) + 1
            previous_start = source.rfind("\n", 0, line_start - 1) + 1
            require(source[previous_start:line_start].strip() == '#[cfg(target_os = "android")]',
                    f"{label}: reset-only release must not change desktop WGPU cleanup")
            offset = found + len(call)

    def assert_pending_clear_ownership(source: str, label: str) -> None:
        lines = source.splitlines()
        call = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
        for index, line in enumerate(lines):
            if line.strip() != "self.pending_uploads.clear();":
                continue
            function_start = 0
            for candidate in range(index - 1, -1, -1):
                if re.match(r"^(?:pub(?:\([^)]*\))?\s+)?fn\s+[A-Za-z_][A-Za-z0-9_]*\s*\(", lines[candidate].lstrip()):
                    function_start = candidate
                    break
            replacement = next(
                (
                    candidate
                    for candidate in range(index - 1, function_start - 1, -1)
                    if lines[candidate].strip() == "self.streaming = streaming;"
                    or lines[candidate].strip().startswith("self.streaming = Streaming::new(")
                ),
                index,
            )
            require(replacement >= 2
                    and lines[replacement - 2].strip() == '#[cfg(target_os = "android")]'
                    and lines[replacement - 1].strip() == call,
                    f"{label}: pending meshes must be released through the current Streaming before clear/replacement")
            if replacement != index:
                require(call not in "\n".join(lines[replacement:index]),
                        f"{label}: old meshes must not be released through the replacement Streaming")

    for source, label in ((game, "Game"), (remote, "remote"), (packs, "resource-pack")):
        assert_release_calls_android_only(source, label)
        assert_pending_clear_ownership(source, label)
    require("self.streaming.release_mesh_results(" in game
            and "self.streaming.free(outcome.free);" in game,
            "Game upload drain must release rejected/dropped source bytes and recycle successful uploads")
    require("pub(super) dropped_bytes: u64" in upload
            and "pub(super) dropped_count: usize" in upload
            and "dropped_bytes.checked_add(bytes)" in upload
            and "let stale = pending.swap_remove(index);" in upload
            and "section_mesh_dropped_capacity_bytes" in upload
            and "queue_bytes.checked_sub(inline_headers)" in upload,
            "backend-neutral queue must report exact dropped capacities for stale, replaced, rejected and oversized meshes")
    require("stream_upload::section_mesh_dropped_capacity_bytes(" in game
            and "self.streaming.release_mesh_results(dropped_reservation_bytes, outcome.dropped_count);" in game,
            "Game must subtract inline SectionMesh metadata and release exact vector capacity plus count to its originating mailbox")
    require(len(ANDROID_RELEASE_PATTERN.findall(game)) == 1,
            "Game must release dropped producer reservations exactly once inside Android cfg before recycling successful uploads")
    require('#[cfg(target_os = "android")]' in game[
        game.index("self.streaming.save(&mut self.world, true);") - 160:
        game.index("self.streaming.save(&mut self.world, true);")
    ] and "self.release_pending_uploads_for_save();" in game[
        game.index("self.streaming.save(&mut self.world, true);") - 120:
        game.index("self.streaming.save(&mut self.world, true);")
    ], "dimension save must re-dirty and release pending Game uploads before waiting for Streaming workers")
    helper_start = game.index("fn release_pending_uploads_for_save(&mut self)")
    helper_end = game.index("fn save_level(&mut self, wait: bool)", helper_start)
    helper = game[helper_start:helper_end]
    require('#[cfg(target_os = "android")]' in game[helper_start - 80:helper_start]
            and "let pending_uploads = std::mem::take(&mut self.pending_uploads);" in helper
            and "for (key, _) in &pending_uploads" in helper
            and "self.world.chunks.contains_key(&(key.0, key.2))" in helper
            and "self.world.dirty_sections.insert(*key);" in helper
            and "self.streaming.free(pending_uploads);" in helper,
            "save helper must re-dirty loaded sections before releasing unuploaded meshes through their owning Streaming")
    save_level_start = game.index("fn save_level(&mut self, wait: bool)")
    save_level_call = game.index("self.streaming.save(&mut self.world, wait);", save_level_start)
    save_level_release = game.rfind("self.release_pending_uploads_for_save();",
                                   save_level_start, save_level_call)
    require(save_level_release >= save_level_start
            and '#[cfg(target_os = "android")]' in game[save_level_release - 80:save_level_release],
            "in-place, autosave and parked-level saves must release pending Game uploads before Streaming::save")
    saving = (SOURCE / "crates/horizon-client/src/game/saving.rs").read_text(encoding="utf-8")
    require('#[cfg(target_os = "android")]' in saving[
        saving.index("self.streaming.poll_save(&mut self.world)") - 140:
        saving.index("self.streaming.poll_save(&mut self.world)")
    ] and "self.release_pending_uploads_for_save();" in saving
            and saving.index("self.release_pending_uploads_for_save();")
            < saving.index("self.streaming.poll_save(&mut self.world)"),
            "incremental close-save must re-dirty and release pending Game uploads before worker polling")
    require("self.pending_uploads.clear();" in game and "self.pending_uploads.clear();" in remote,
            "replacement-Streaming paths must still clear old queues after dropping the old mailbox")

    print("PASS: Android completed-mesh producer results are reserved, byte-bounded, released without worker deadlock, and desktop WGPU recycling is preserved.")


if __name__ == "__main__":
    main()
