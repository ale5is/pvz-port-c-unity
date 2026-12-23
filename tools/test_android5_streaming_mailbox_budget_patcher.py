#!/usr/bin/env python3
"""Exercise the Android worker-result mesh budget patcher and its reset paths."""
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "upstream/horizon-078"
PATCHER = ROOT / "patches/horizon-078/android5-streaming-mailbox-budget.py"
FILES = (
    "crates/horizon-client-render/src/streaming.rs",
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/game/remote.rs",
    "crates/horizon-client/src/game/packs.rs",
    "crates/horizon-client/src/game/saving.rs",
)


def main() -> None:
    patcher_source = PATCHER.read_text(encoding="utf-8")
    if not (
        'poll_start = text.index("pub fn poll_save(")' in patcher_source
        and 'poll_slice = text[poll_start:poll_end]' in patcher_source
        and 'if poll_drain not in poll_slice:' in patcher_source
    ):
        raise AssertionError("poll_save drain idempotence must be scoped to poll_save, not the whole Streaming source")
    with tempfile.TemporaryDirectory(prefix="android5-streaming-mailbox-") as temporary:
        fixture = Path(temporary)
        for relative in FILES:
            source = UPSTREAM / relative
            target = fixture / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        command = [sys.executable, str(PATCHER), str(fixture)]
        subprocess.run(command, check=True)
        first = {relative: (fixture / relative).read_bytes() for relative in FILES}
        subprocess.run(command, check=True)
        for relative, content in first.items():
            if (fixture / relative).read_bytes() != content:
                raise AssertionError(f"mailbox budget patcher is not idempotent: {relative}")

        streaming = (fixture / FILES[0]).read_text(encoding="utf-8")
        for marker in (
            "ANDROID_MESH_RESULT_RESERVATION_BYTES: usize = 16 << 20",
            "ANDROID_MESH_RESULT_BUDGET_BYTES: usize = 32 << 20",
            "ANDROID_MESH_RESULT_COUNT_BUDGET: usize = 512",
            "struct MeshBudgetState",
            "mesh_usage: Mutex<MeshBudgetState>",
            "mesh_count_budget: usize",
            "mesh_space: Condvar",
            "mesh_draining: AtomicBool",
            "mesh_waiters: AtomicUsize",
            "fn waiting_mesh_workers(&self) -> usize",
            "fn reserved_mesh_count(&self) -> usize",
            "fn reserve_deferred_mesh_result(&self, stop: &AtomicBool) -> bool",
            "WorkerStopped,",
            "if let Done::WorkerStopped = &done",
            "Done::WorkerStopped => unreachable!",
            "meshes.reserve_exact(Self::COUNT);",
            "fn reserve_mesh_bytes<'a>(",
            "fn with_mesh_limits(mesh_budget: usize, mesh_count_budget: usize) -> Self",
            "used.count >= self.mesh_count_budget",
            "used.count += 1;",
            "fn release_mesh_results(&self, bytes: usize, count: usize)",
            "pub fn release_mesh_results(&self, bytes: usize, count: usize)",
            "self.mailbox.release_mesh_results(self.bytes, self.count);",
            "self.shared.done.release_mesh_results(0, 1);",
            "fn begin_mesh_drain(&self)",
            "fn end_mesh_drain(&self)",
            "struct MeshReservation<'a>",
            "fn commit(mut self, actual_bytes: usize) -> bool",
            "self.mailbox.release_mesh_results(self.bytes, 0);",
            "Done::MeshRejected(x, sy, z, mesh_bytes, seq)",
            "let _ = mesh_reservation.commit(mesh_bytes);",
            "MeshRejected(i32, i32, i32, usize, u64)",
            "MeshDeferred(i32, i32, i32, u64)",
            "Done::MeshDeferred(_, _, _, _) =>",
            "Some(Done::MeshDeferred(_, _, _, _)) =>",
            "Some(Done::MeshRejected(_, _, _, _, _)) =>",
            "ANDROID_MESH_RESULT_RESERVATION_BYTES,",
            "mailbox_reservations_block_at_the_exact_byte_budget_and_wake_on_release",
            "mailbox_commit_transfers_only_actual_mesh_capacity_to_streaming_release",
            "mailbox_bounds_zero_byte_results_by_count_until_game_releases_them",
            "mailbox.release_mesh_results(0, 1);",
            "mailbox_rejects_mesh_larger_than_the_reservation_but_holds_count_until_consumed",
            "mailbox_mesh_drain_wakes_blocked_producers_and_restores_admission_after_save",
            "mailbox_deferred_results_are_count_bounded_during_save_drain",
            "mailbox_shutdown_wakes_worker_waiting_for_deferred_count_capacity",
            "while mailbox.waiting_mesh_workers() == 0",
            "self.shared.done.wake_mesh_waiters();",
            "self.shared.done.begin_mesh_drain();",
            "fn end_mesh_drain(&self)",
            "world.dirty_sections.insert(key);",
            "self.shared.done.end_mesh_drain();",
            "mailbox.end_mesh_drain();",
            "Err(TryLockError::WouldBlock) => Some(mesh)",
            "self.shared.done.release_mesh_results(released_bytes, released_count);",
            '#[cfg(not(target_os = "android"))]',
            "self.submit(None, 0, Job::Free(meshes));",
        ):
            if marker not in streaming:
                raise AssertionError(f"generated Streaming source is missing {marker}")
        worker_start = streaming.index("Job::Mesh(x, sy, z, region, seq, settings) => {")
        worker_end = streaming.index("shared.done.send(done);", worker_start)
        worker_source = streaming[worker_start:worker_end]
        if worker_source.index("reserve_mesh_bytes(") > worker_source.index("mesher.mesh_reusing("):
            raise AssertionError("worker must reserve before mesher output allocation")
        if "reserve_deferred_mesh_result(&shared.stop)" not in worker_source or "Done::WorkerStopped" not in worker_source or "return;" in worker_source or "if let Done::WorkerStopped = &done" not in streaming or streaming.index("if let Done::WorkerStopped = &done") > streaming.index("shared.done.send(done);"):
            raise AssertionError("workers must publish count-bounded MeshDeferred results during save drain and exit outside the Done closure on shutdown")
        poll_start = streaming.index("pub fn poll_save(")
        poll_end = streaming.index("impl Drop for Streaming", poll_start)
        poll_source = streaming[poll_start:poll_end]
        if "let complete = self.saving == 0;" not in poll_source or "if complete {" not in poll_source:
            raise AssertionError("successful incremental saves must resume Android mesh production")
        if not re.search(r"if complete\s*\{\s*self\.shared\.done\.end_mesh_drain\(\);\s*\}", poll_source):
            raise AssertionError("incremental save must reopen mesh admission only after its save work completes")
        incoming_start = poll_source.index("while let Some(done) = self.shared.done.try_recv()")
        deferred_drain = poll_source[:incoming_start]
        if not (
            poll_source.count("let started = std::time::Instant::now();") == 1
            and deferred_drain.index("let started = std::time::Instant::now();")
            < deferred_drain.index("self.shared.done.begin_mesh_drain();")
            and "if started.elapsed() >= std::time::Duration::from_millis(2)" in deferred_drain
            and "self.deferred.extend(deferred);" in deferred_drain
            and "return false;" in deferred_drain
        ):
            raise AssertionError("incremental save must preserve its 2ms frame budget while requeueing unprocessed deferred completions")
        if poll_source.count("Done::MeshDeferred(x, sy, z, seq)") != 2 or poll_source.count(
            "Done::Meshed(x, sy, z, mesh, seq)"
        ) != 2:
            raise AssertionError(
                "poll_save must contain one deferred-drain and one incoming-mailbox arm for each mesh result; "
                f"found MeshDeferred={poll_source.count('Done::MeshDeferred(x, sy, z, seq)')}, "
                f"Meshed={poll_source.count('Done::Meshed(x, sy, z, mesh, seq)')}"
            )
        for label, source in (("blocking save", streaming[streaming.index("pub fn save("):poll_start]),
                              ("incremental save", poll_source)):
            for marker in (
                "Done::Decorated(x, z, region, finals, writes)",
                "Done::Saved(protos) => self.receive_saved(protos)",
                "Done::Generated(chunk) => self.receive_generated(chunk, world)",
                "Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view)",
                "Done::MeshRejected(x, sy, z, bytes, seq)",
            ):
                if marker not in source:
                    raise AssertionError(f"{label} must process deferred completion {marker}")
        drop_start = streaming.index("impl Drop for Streaming")
        drop_end = streaming.index("/// The queued jobs", drop_start)
        drop_source = streaming[drop_start:drop_end]
        if "Done::Saved(_) => self.saving -= 1" not in drop_source:
            raise AssertionError("Streaming drop must count deferred Saved completions before waiting for workers")
        save_start = streaming.index("pub fn save(")
        save_end = streaming.index("pub fn poll_save(", save_start)
        save_source = streaming[save_start:save_end]
        if "self.shared.done.end_mesh_drain();" not in save_source:
            raise AssertionError("blocking saves must resume mesh admission before returning")
        update_source = streaming[streaming.index("pub fn update("):save_start]
        if update_source.count("self.shared.done.release_mesh_results(0, 1);") != 2:
            raise AssertionError("Game update must release count slots for both terminal MeshRejected and deferred MeshDeferred results")
        if save_source.count("self.shared.done.release_mesh_results(0, 1);") != 4 or poll_source.count(
            "self.shared.done.release_mesh_results(0, 1);"
        ) != 4 or drop_source.count("self.shared.done.release_mesh_results(0, 1);") != 4:
            raise AssertionError("save, poll_save and Drop must release MeshRejected/MeshDeferred count slots from deferred and mailbox queues")
        if save_source.count("Done::MeshDeferred(x, sy, z, seq)") != 2 or save_source.count(
            "Done::Meshed(x, sy, z, mesh, seq)"
        ) != 2:
            raise AssertionError("blocking save must contain exactly one deferred-drain and one incoming-mailbox arm for each mesh result")
        if save_source.count("world.dirty_sections.insert(key);") != 4 or poll_source.count(
            "world.dirty_sections.insert(key);"
        ) != 4:
            raise AssertionError("blocking and incremental saves must re-dirty both deferred and newly received completed meshes")
        for label, source in (("update", streaming[streaming.index("pub fn update("):save_start]),
                               ("save", save_source), ("poll_save", poll_source)):
            deferred_start = source.find("Done::MeshDeferred(x, sy, z, seq)")
            if deferred_start < 0 or "world.dirty_sections.insert(key);" not in source[deferred_start:deferred_start + 500]:
                raise AssertionError(f"{label}: MeshDeferred must restore the loaded section's dirty key")
        if "self.submit(None, 0, Job::Free(meshes));" not in streaming:
            raise AssertionError("desktop worker-owned mesh recycling path must remain intact")

        game = (fixture / FILES[1]).read_text(encoding="utf-8")
        remote = (fixture / FILES[2]).read_text(encoding="utf-8")
        packs = (fixture / FILES[3]).read_text(encoding="utf-8")
        if game.count("self.streaming.free(std::mem::take(&mut self.pending_uploads));") != 3:
            raise AssertionError("Game level replacements and world-close reset must free old pending meshes before replacement/clear")
        if remote.count("self.streaming.free(std::mem::take(&mut self.pending_uploads));") != 3:
            raise AssertionError("remote login, disconnect and dimension changes must free old pending meshes before Streaming replacement")
        if packs.count("self.streaming.free(std::mem::take(&mut self.pending_uploads));") != 1:
            raise AssertionError("resource reload must release old pending meshes before clearing the queue")
        helper_start = game.index("fn release_pending_uploads_for_save(&mut self)")
        save_level_start = game.index("fn save_level(&mut self, wait: bool)")
        helper = game[helper_start:save_level_start]
        if not all(marker in helper for marker in (
            "let pending_uploads = std::mem::take(&mut self.pending_uploads);",
            "for (key, _) in &pending_uploads",
            "self.world.chunks.contains_key(&(key.0, key.2))",
            "self.world.dirty_sections.insert(*key);",
            "self.streaming.free(pending_uploads);",
        )):
            raise AssertionError("save release helper must re-dirty loaded sections before freeing unuploaded meshes")
        save_level = game[save_level_start:]
        save_level_call = "self.streaming.save(&mut self.world, wait);"
        if save_level_call not in save_level or save_level.rfind(
            "self.release_pending_uploads_for_save();", 0, save_level.index(save_level_call)
        ) < 0:
            raise AssertionError("in-place/autosave save_level must re-dirty and release pending meshes before Streaming::save")
        dimension_save = "self.streaming.save(&mut self.world, true);"
        if dimension_save not in game or game.rfind(
            "self.release_pending_uploads_for_save();", 0, game.index(dimension_save)
        ) < 0:
            raise AssertionError("dimension save must re-dirty and release pending meshes before Streaming::save")
        saving = (fixture / FILES[4]).read_text(encoding="utf-8")
        if "self.release_pending_uploads_for_save();" not in saving or saving.index(
            "self.release_pending_uploads_for_save();"
        ) > saving.index("self.streaming.poll_save(&mut self.world)"):
            raise AssertionError("incremental close-save must re-dirty and release Game pending meshes before polling worker saves")

        reset_call = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
        for source, label in ((game, "Game"), (remote, "remote"), (packs, "resource packs"), (saving, "close-save")):
            offset = 0
            while True:
                found = source.find(reset_call, offset)
                if found < 0:
                    break
                line_start = source.rfind("\n", 0, found) + 1
                previous_start = source.rfind("\n", 0, line_start - 1) + 1
                if source[previous_start:line_start].strip() != '#[cfg(target_os = "android")]':
                    raise AssertionError(f"{label}: reset-only reservation release must not change desktop WGPU cleanup")
                offset = found + len(reset_call)

        def assert_replacement_clear_does_not_release(source: str, assignment: str, label: str) -> None:
            offset = 0
            while True:
                assigned = source.find(assignment, offset)
                if assigned < 0:
                    break
                clear = source.find("self.pending_uploads.clear();", assigned)
                if clear < 0:
                    raise AssertionError(f"{label}: replacement Streaming has no matching pending queue clear")
                if "self.streaming.free(std::mem::take(&mut self.pending_uploads));" in source[assigned:clear]:
                    raise AssertionError(f"{label}: old meshes must not be released against replacement Streaming")
                offset = clear + 1

        def assert_old_queue_released_before_replacement(source: str, assignment: str, label: str) -> None:
            offset = 0
            release = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
            while True:
                assigned = source.find(assignment, offset)
                if assigned < 0:
                    break
                clear = source.find("self.pending_uploads.clear();", assigned)
                if clear < 0:
                    break
                before = source[max(0, assigned - 200):assigned]
                if release not in before or '#[cfg(target_os = "android")]' not in before:
                    raise AssertionError(f"{label}: pending old meshes must be released through the old Streaming before replacement")
                offset = clear + 1

        assert_replacement_clear_does_not_release(game, "self.streaming = streaming;", "switch_level")
        assert_replacement_clear_does_not_release(remote, "self.streaming = streaming;", "remote level replacement")
        assert_replacement_clear_does_not_release(remote, "self.streaming = Streaming::new(", "remote Streaming replacement")
        assert_old_queue_released_before_replacement(game, "self.streaming = streaming;", "Game level replacement")
        assert_old_queue_released_before_replacement(remote, "self.streaming = streaming;", "remote level replacement")
        assert_old_queue_released_before_replacement(remote, "self.streaming = Streaming::new(", "remote new Streaming")

        # Earlier clean-source patchers can expand a method by more than the
        # old 80-line heuristic. Ownership must still be resolved in the same
        # Rust function, with release before assignment rather than after it.
        expanded = fixture / "expanded"
        for relative in FILES:
            source = UPSTREAM / relative
            target = expanded / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        expanded_remote_path = expanded / FILES[2]
        expanded_remote = expanded_remote_path.read_text(encoding="utf-8")
        first_assignment = expanded_remote.index("self.streaming = streaming;")
        first_clear = expanded_remote.index("self.pending_uploads.clear();", first_assignment)
        filler = "".join(f"            // generated-source expansion {index}\n" for index in range(120))
        expanded_remote = expanded_remote[:first_clear] + filler + expanded_remote[first_clear:]
        expanded_remote_path.write_text(expanded_remote, encoding="utf-8")
        subprocess.run([sys.executable, str(PATCHER), str(expanded)], check=True)
        expanded_remote = expanded_remote_path.read_text(encoding="utf-8")
        first_assignment = expanded_remote.index("self.streaming = streaming;")
        first_clear = expanded_remote.index("self.pending_uploads.clear();", first_assignment)
        old_queue_release = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
        if old_queue_release not in expanded_remote[max(0, first_assignment - 200):first_assignment]:
            raise AssertionError("function-scoped ownership lookup must release old queues before a replacement beyond 80 lines")
        if old_queue_release in expanded_remote[first_assignment:first_clear]:
            raise AssertionError("expanded replacement path must not release old meshes through the new Streaming")

    print("PASS: Android producer mesh budget patcher applies idempotently and preserves queue ownership across resets.")


if __name__ == "__main__":
    main()
