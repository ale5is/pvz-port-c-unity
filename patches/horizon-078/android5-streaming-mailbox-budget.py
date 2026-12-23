#!/usr/bin/env python3
"""Bound Android completed section-mesh ownership from worker to Game release."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
streaming = root / "crates/horizon-client-render/src/streaming.rs"
if not streaming.is_file():
    raise SystemExit(f"Missing pinned Streaming source: {streaming}")
text = streaming.read_text(encoding="utf-8")

mailbox_start = "#[derive(Default)]\nstruct Mailbox {\n"
mailbox_end = "}\npub struct Streaming {\n"
start = text.find(mailbox_start)
end = text.find(mailbox_end, start)
if start >= 0 and end >= 0:
    current_mailbox = text[start:end + 2]
elif "struct MeshReservation<'a>" in text and "reserve_mesh_bytes(" in text:
    current_mailbox = None
else:
    raise SystemExit("Could not locate the unique upstream Mailbox implementation")
mailbox = r'''#[derive(Default)]
struct MeshBudgetState {
    bytes: usize,
    count: usize,
}
struct Mailbox {
    done: Mutex<VecDeque<Done>>,
    arrived: Condvar,
    mesh_usage: Mutex<MeshBudgetState>,
    mesh_space: Condvar,
    mesh_draining: AtomicBool,
    mesh_budget: usize,
    mesh_count_budget: usize,
    #[cfg(test)]
    mesh_waiters: AtomicUsize,
}
impl Default for Mailbox {
    fn default() -> Self {
        Self::with_mesh_limits(
            if cfg!(target_os = "android") { ANDROID_MESH_RESULT_BUDGET_BYTES } else { usize::MAX },
            if cfg!(target_os = "android") { ANDROID_MESH_RESULT_COUNT_BUDGET } else { usize::MAX },
        )
    }
}
impl Mailbox {
    fn with_mesh_budget(mesh_budget: usize) -> Self {
        Self::with_mesh_limits(
            mesh_budget,
            if mesh_budget == usize::MAX { usize::MAX } else { ANDROID_MESH_RESULT_COUNT_BUDGET },
        )
    }
    fn with_mesh_limits(mesh_budget: usize, mesh_count_budget: usize) -> Self {
        Self {
            done: Mutex::new(VecDeque::new()),
            arrived: Condvar::new(),
            mesh_usage: Mutex::new(MeshBudgetState::default()),
            mesh_space: Condvar::new(),
            mesh_draining: AtomicBool::new(false),
            mesh_budget,
            mesh_count_budget,
            #[cfg(test)]
            mesh_waiters: AtomicUsize::new(0),
        }
    }
    fn reserve_mesh_bytes<'a>(
        &'a self,
        stop: &AtomicBool,
        bytes: usize,
    ) -> Option<MeshReservation<'a>> {
        if self.mesh_budget == usize::MAX && self.mesh_count_budget == usize::MAX {
            return Some(MeshReservation { mailbox: self, bytes: 0, count: 0 });
        }
        if bytes > self.mesh_budget {
            return None;
        }
        let mut used = self.mesh_usage.lock().unwrap();
        while (used.bytes.checked_add(bytes).map_or(true, |next| next > self.mesh_budget)
            || used.count >= self.mesh_count_budget)
            && !stop.load(Ordering::Relaxed)
            && !self.mesh_draining.load(Ordering::Relaxed)
        {
            #[cfg(test)]
            self.mesh_waiters.fetch_add(1, Ordering::SeqCst);
            used = self.mesh_space.wait(used).unwrap();
            #[cfg(test)]
            self.mesh_waiters.fetch_sub(1, Ordering::SeqCst);
        }
        if stop.load(Ordering::Relaxed) || self.mesh_draining.load(Ordering::Relaxed) {
            return None;
        }
        let next_bytes = used.bytes.checked_add(bytes)?;
        let next_count = used.count.checked_add(1)?;
        used.bytes = next_bytes;
        used.count = next_count;
        Some(MeshReservation { mailbox: self, bytes, count: 1 })
    }
    fn release_mesh_results(&self, bytes: usize, count: usize) {
        if bytes == 0 && count == 0 {
            return;
        }
        let mut used = self.mesh_usage.lock().unwrap();
        used.bytes = used.bytes
            .checked_sub(bytes)
            .expect("Android section mesh reservation underflow");
        used.count = used.count
            .checked_sub(count)
            .expect("Android section mesh count reservation underflow");
        drop(used);
        self.mesh_space.notify_all();
    }
    fn reserve_deferred_mesh_result(&self, stop: &AtomicBool) -> bool {
        let mut used = self.mesh_usage.lock().unwrap();
        while used.count >= self.mesh_count_budget && !stop.load(Ordering::Relaxed) {
            #[cfg(test)]
            self.mesh_waiters.fetch_add(1, Ordering::SeqCst);
            used = self.mesh_space.wait(used).unwrap();
            #[cfg(test)]
            self.mesh_waiters.fetch_sub(1, Ordering::SeqCst);
        }
        if stop.load(Ordering::Relaxed) {
            return false;
        }
        // This notification owns a count slot but no mesh bytes. It is allowed
        // during save drain so the worker can return to the priority queue and
        // service Job::Save rather than deadlocking behind its own mesh wait.
        used.count += 1;
        true
    }
    #[cfg(test)]
    fn reserved_mesh_bytes(&self) -> usize {
        self.mesh_usage.lock().unwrap().bytes
    }
    #[cfg(test)]
    fn reserved_mesh_count(&self) -> usize {
        self.mesh_usage.lock().unwrap().count
    }
    #[cfg(test)]
    fn waiting_mesh_workers(&self) -> usize {
        let _used = self.mesh_usage.lock().unwrap();
        self.mesh_waiters.load(Ordering::SeqCst)
    }
    fn wake_mesh_waiters(&self) {
        let _used = self.mesh_usage.lock().unwrap();
        self.mesh_space.notify_all();
    }
    fn begin_mesh_drain(&self) {
        let _used = self.mesh_usage.lock().unwrap();
        self.mesh_draining.store(true, Ordering::Relaxed);
        self.mesh_space.notify_all();
    }
    fn end_mesh_drain(&self) {
        let _used = self.mesh_usage.lock().unwrap();
        self.mesh_draining.store(false, Ordering::Relaxed);
        self.mesh_space.notify_all();
    }
    fn send(&self, done: Done) {
        self.done.lock().unwrap().push_back(done);
        self.arrived.notify_one();
    }
    fn try_lock(&self) -> Option<MutexGuard<'_, VecDeque<Done>>> {
        match self.done.try_lock() {
            Ok(done) => Some(done),
            Err(TryLockError::WouldBlock) => None,
            Err(TryLockError::Poisoned(e)) => panic!("{e}"),
        }
    }
    /// Every finished job, or none while a worker is sending.
    fn take(&self) -> VecDeque<Done> {
        self.try_lock()
            .map(|mut done| std::mem::take(&mut *done))
            .unwrap_or_default()
    }
    fn try_recv(&self) -> Option<Done> {
        self.try_lock()?.pop_front()
    }
    fn recv_timeout(&self, timeout: std::time::Duration) -> Option<Done> {
        let done = self.done.lock().unwrap();
        let (mut done, _) = self
            .arrived
            .wait_timeout_while(done, timeout, |done| done.is_empty())
            .unwrap();
        done.pop_front()
    }
}
struct MeshReservation<'a> {
    mailbox: &'a Mailbox,
    /// Non-zero while this guard owns an uncommitted byte reservation.
    bytes: usize,
    /// One slot follows the emitted result, including empty/deferred/rejected outputs.
    count: usize,
}
impl MeshReservation<'_> {
    fn commit(mut self, actual_bytes: usize) -> bool {
        if self.count == 0 {
            return true;
        }
        if actual_bytes > self.bytes {
            // Keep the result-count slot until the terminal rejection is
            // consumed; otherwise a stream of oversized outputs can fill Done.
            self.mailbox.release_mesh_results(self.bytes, 0);
            self.bytes = 0;
            self.count = 0;
            return false;
        }
        self.mailbox.release_mesh_results(self.bytes - actual_bytes, 0);
        self.bytes = 0;
        // Transfer the count slot to the emitted Done result for its consumer to release.
        self.count = 0;
        true
    }
}
impl Drop for MeshReservation<'_> {
    fn drop(&mut self) {
        self.mailbox.release_mesh_results(self.bytes, self.count);
    }
}
'''
if current_mailbox is not None and current_mailbox != mailbox:
    if "struct MeshReservation<'a>" in text or "reserve_mesh_bytes(" in text:
        raise SystemExit("Mailbox already has a different mesh reservation implementation")
    text = text[:start] + mailbox + text[end + 2:]
elif text.count("struct Mailbox {") != 1:
    raise SystemExit("Duplicate Mailbox declaration")

old_pool_comment = """    /// Only workers use this pool; frames never wait for its lock. Retaining
    /// cleared buffers avoids racing the renderer for the process heap.
"""
new_pool_comment = """    /// Workers take reusable buffers; Android's event thread may return a
    /// released buffer only through `try_lock`, never waiting during a frame.
    /// Retaining cleared buffers avoids racing the renderer for the process heap.
"""
if new_pool_comment not in text:
    if text.count(old_pool_comment) != 1:
        raise SystemExit("Could not update the MeshPool ownership comment")
    text = text.replace(old_pool_comment, new_pool_comment, 1)

pool_default_anchor = """#[derive(Default)]
struct MeshPool {
    meshes: Vec<SectionMesh>,
    bytes: usize,
}
"""
pool_default_replacement = """struct MeshPool {
    meshes: Vec<SectionMesh>,
    bytes: usize,
}
impl Default for MeshPool {
    fn default() -> Self {
        let mut meshes = Vec::new();
        // `Streaming::free` may opportunistically return buffers on the event
        // thread. Preallocate the bounded slots at world creation so that a
        // successful try_lock never grows the pool during a frame.
        #[cfg(target_os = "android")]
        meshes.reserve_exact(Self::COUNT);
        Self { meshes, bytes: 0 }
    }
}
"""
if pool_default_replacement not in text:
    if text.count(pool_default_anchor) != 1:
        raise SystemExit("Could not locate the MeshPool default implementation")
    text = text.replace(pool_default_anchor, pool_default_replacement, 1)

constants = "const ANDROID_MESH_RESULT_RESERVATION_BYTES: usize = 16 << 20;\nconst ANDROID_MESH_RESULT_BUDGET_BYTES: usize = 32 << 20;\nconst ANDROID_MESH_RESULT_COUNT_BUDGET: usize = 512;\n\n"
anchor = "/// Finished jobs, from the workers to the game thread, in the order they\n"
if constants not in text:
    if text.count(anchor) != 1:
        raise SystemExit("Could not locate the completed-worker-result documentation")
    text = text.replace(anchor, constants + anchor, 1)

done_variant = "    /// A section mesh exceeded Android's bounded producer-result budget.\n    MeshRejected(i32, i32, i32, usize, u64),\n"
done_anchor = "    Meshed(i32, i32, i32, SectionMesh, u64),\n"
if done_variant not in text:
    if text.count(done_anchor) != 1:
        raise SystemExit("Could not locate Done::Meshed")
    text = text.replace(done_anchor, done_anchor + done_variant, 1)

deferred_variant = "    /// Saving is draining completed meshes; this section must be scheduled again later.\n    MeshDeferred(i32, i32, i32, u64),\n"
if deferred_variant not in text:
    rejected_anchor = "    MeshRejected(i32, i32, i32, usize, u64),\n"
    if text.count(rejected_anchor) != 1:
        raise SystemExit("Could not locate Done::MeshRejected for save-drain result")
    text = text.replace(rejected_anchor, rejected_anchor + deferred_variant, 1)

worker_stopped_variant = "    /// Internal worker-loop sentinel; never published to the completion mailbox.\n    WorkerStopped,\n"
if worker_stopped_variant not in text:
    deferred_anchor = "    MeshDeferred(i32, i32, i32, u64),\n"
    if text.count(deferred_anchor) != 1:
        raise SystemExit("Could not locate Done::MeshDeferred for worker-stop sentinel")
    text = text.replace(deferred_anchor, deferred_anchor + worker_stopped_variant, 1)

mesh_arm_anchor = """                                Job::Mesh(x, sy, z, region, seq, settings) => {
                                    let context = shared.context.read().unwrap().clone();
"""
mesh_arm_replacement = """                                Job::Mesh(x, sy, z, region, seq, settings) => {
                                    // Reserve the maximum accepted Android result before the
                                    // mesher allocates its output. A blocked worker owns no
                                    // completed mesh and the event thread never waits here.
                                    let mesh_reservation = shared.done.reserve_mesh_bytes(
                                        &shared.stop,
                                        ANDROID_MESH_RESULT_RESERVATION_BYTES,
                                    );
                                    if let Some(mesh_reservation) = mesh_reservation {
                                    let context = shared.context.read().unwrap().clone();
"""
if mesh_arm_replacement not in text:
    if text.count(mesh_arm_anchor) != 1:
        raise SystemExit("Could not uniquely locate the worker's Job::Mesh arm")
    text = text.replace(mesh_arm_anchor, mesh_arm_replacement, 1)

mesh_done_anchor = """                                    mesh.sort_solid();
                                    faces = Some((context.tables.clone(), mesher.visibility));
                                    Done::Meshed(x, sy, z, mesh, seq)
"""
mesh_done_replacement = """                                    mesh.sort_solid();
                                    faces = Some((context.tables.clone(), mesher.visibility));
                                    let mesh_bytes = mesh.capacity_bytes();
                                    if cfg!(target_os = "android")
                                        && mesh_bytes > ANDROID_MESH_RESULT_RESERVATION_BYTES
                                    {
                                        // Drop oversized buffers before releasing byte budget;
                                        // retain only the count slot for MeshRejected.
                                        drop(mesh);
                                        let _ = mesh_reservation.commit(mesh_bytes);
                                        Done::MeshRejected(x, sy, z, mesh_bytes, seq)
                                    } else if mesh_reservation.commit(mesh_bytes) {
                                        Done::Meshed(x, sy, z, mesh, seq)
                                    } else {
                                        drop(mesh);
                                        Done::MeshRejected(x, sy, z, mesh_bytes, seq)
                                    }
                                    } else if shared.stop.load(Ordering::Relaxed) {
                                        Done::WorkerStopped
                                    } else {
                                        // Publish a count-only notification during the save
                                        // drain, then return to the priority queue so this worker
                                        // can still run Job::Save and other non-mesh work.
                                        if !shared.done.reserve_deferred_mesh_result(&shared.stop) {
                                            Done::WorkerStopped
                                        } else {
                                            Done::MeshDeferred(x, sy, z, seq)
                                        }
                                    }
"""
if mesh_done_replacement not in text:
    if text.count(mesh_done_anchor) != 1:
        raise SystemExit("Could not uniquely locate worker mesh completion")
    text = text.replace(mesh_done_anchor, mesh_done_replacement, 1)

worker_stop_send = """                            if let Done::WorkerStopped = &done {
                                break;
                            }
                            shared.done.send(done);
"""
worker_send_anchor = "                            shared.done.send(done);\n"
if worker_stop_send not in text:
    if text.count(worker_send_anchor) != 1:
        raise SystemExit("Could not locate worker completion send for stop-sentinel handling")
    text = text.replace(worker_send_anchor, worker_stop_send, 1)

rejected_match = """                Done::MeshRejected(x, sy, z, bytes, seq) => {
                    #[cfg(target_os = "android")]
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        log::error!("Horizon: section {key:?} mesh output used {bytes} bytes; Android producer cap is 16 MiB, automatic retry disabled");
                    }
                }
"""
deferred_match = """                Done::MeshDeferred(x, sy, z, seq) => {
                    #[cfg(target_os = "android")]
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        if world.chunks.contains_key(&(x, z)) {
                            world.dirty_sections.insert(key);
                        }
                    }
                }
"""
worker_stopped_match = """                Done::WorkerStopped => unreachable!("worker stop sentinel must not enter the completion mailbox"),
"""
mesh_match_anchor = """                Done::Meshed(x, sy, z, mesh, seq) => {
"""
if rejected_match not in text:
    if text.count(mesh_match_anchor) != 1:
        raise SystemExit("Could not locate Streaming::update Done::Meshed handling")
    text = text.replace(mesh_match_anchor, rejected_match + mesh_match_anchor, 1)
if deferred_match not in text:
    if text.count(mesh_match_anchor) != 1:
        raise SystemExit("Could not locate Streaming::update for deferred mesh result")
    text = text.replace(mesh_match_anchor, deferred_match + mesh_match_anchor, 1)
if worker_stopped_match not in text:
    if text.count(mesh_match_anchor) != 1:
        raise SystemExit("Could not locate Streaming::update for worker-stop sentinel handling")
    text = text.replace(mesh_match_anchor, worker_stopped_match + mesh_match_anchor, 1)

free_anchor = """    pub fn free(&mut self, meshes: Vec<((i32, i32, i32), SectionMesh)>) {
        if !meshes.is_empty() {
            self.submit(None, 0, Job::Free(meshes));
        }
    }
"""
free_replacement = """    pub fn free(&mut self, meshes: Vec<((i32, i32, i32), SectionMesh)>) {
        if meshes.is_empty() {
            return;
        }
        #[cfg(target_os = "android")]
        {
            // Never enqueue a Free job behind workers blocked on mesh-result
            // capacity. Reuse only when the pool lock is immediately available;
            // otherwise drop the buffers and release their exact reservation.
            let mut released_bytes = 0usize;
            let released_count = meshes.len();
            for (_, mesh) in meshes {
                let bytes = mesh.capacity_bytes();
                let pooled = match self.shared.meshes.try_lock() {
                    Ok(mut pool) => pool.put(mesh),
                    Err(TryLockError::WouldBlock) => Some(mesh),
                    Err(TryLockError::Poisoned(error)) => panic!("{error}"),
                };
                drop(pooled);
                released_bytes = released_bytes
                    .checked_add(bytes)
                    .expect("Android released mesh byte total is bounded by the producer budget");
            }
            self.shared.done.release_mesh_results(released_bytes, released_count);
        }
        #[cfg(not(target_os = "android"))]
        self.submit(None, 0, Job::Free(meshes));
    }
"""
if free_replacement not in text:
    if text.count(free_anchor) != 1:
        raise SystemExit("Could not uniquely locate Streaming::free")
    text = text.replace(free_anchor, free_replacement, 1)

release_method = """    /// Release producer-result bytes and count for source meshes deliberately
    /// dropped by the backend-neutral Game upload queue rather than pooled.
    pub fn release_mesh_results(&self, bytes: usize, count: usize) {
        #[cfg(target_os = "android")]
        self.shared.done.release_mesh_results(bytes, count);
        #[cfg(not(target_os = "android"))]
        let _ = (bytes, count);
    }
"""
if release_method not in text:
    if text.count("    pub fn forget(&mut self, world: &mut World, x: i32, z: i32)") != 1:
        raise SystemExit("Could not locate Streaming::forget for the dropped-mesh release API")
    text = text.replace(
        "    pub fn forget(&mut self, world: &mut World, x: i32, z: i32)",
        release_method + "    pub fn forget(&mut self, world: &mut World, x: i32, z: i32)",
        1,
    )

save_drain = """        #[cfg(target_os = "android")]
        {
            self.shared.done.begin_mesh_drain();
            let deferred = std::mem::take(&mut self.deferred);
            for done in deferred {
                match done {
                    Done::Decorated(x, z, region, finals, writes) => {
                        self.receive_decorated(x, z, *region, finals, writes, world)
                    }
                    Done::Generated(chunk) => self.receive_generated(chunk, world),
                    Done::Saved(protos) => self.receive_saved(protos),
                    Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view),
                    Done::MeshRejected(x, sy, z, bytes, seq) => {
                        self.shared.done.release_mesh_results(0, 1);
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            log::error!("Horizon: section {key:?} mesh output used {bytes} bytes; Android producer cap is 16 MiB, automatic retry disabled");
                        }
                    }
                    Done::Meshed(x, sy, z, mesh, seq) => {
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            if world.chunks.contains_key(&(x, z)) {
                                world.dirty_sections.insert(key);
                            }
                        }
                        self.free(vec![(key, mesh)]);
                    }
                    Done::MeshDeferred(x, sy, z, seq) => {
                        self.shared.done.release_mesh_results(0, 1);
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            if world.chunks.contains_key(&(x, z)) {
                                world.dirty_sections.insert(key);
                            }
                        }
                    }
                    other => self.deferred.push(other),
                }
            }
        }
"""
save_anchor = """        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
"""
save_start = text.index("pub fn save(")
save_end_index = text.index("pub fn poll_save(", save_start)
save_slice = text[save_start:save_end_index]
if save_drain not in save_slice:
    if save_slice.count(save_anchor) != 1:
        raise SystemExit("Could not locate Streaming::save wait loop")
    save_slice = save_slice.replace(save_anchor, save_drain + save_anchor, 1)
    text = text[:save_start] + save_slice + text[save_end_index:]

save_mesh_arm = """                #[cfg(target_os = "android")]
                Some(Done::MeshRejected(x, sy, z, bytes, seq)) => {
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        log::error!("Horizon: section {key:?} mesh output used {bytes} bytes; Android producer cap is 16 MiB, automatic retry disabled");
                    }
                }
                #[cfg(target_os = "android")]
                Some(Done::Meshed(x, sy, z, mesh, seq)) => {
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        if world.chunks.contains_key(&(x, z)) {
                            world.dirty_sections.insert(key);
                        }
                    }
                    self.free(vec![(key, mesh)]);
                }
                #[cfg(target_os = "android")]
                Some(Done::MeshDeferred(x, sy, z, seq)) => {
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        if world.chunks.contains_key(&(x, z)) {
                            world.dirty_sections.insert(key);
                        }
                    }
                }
"""
save_match_anchor = """                Some(other) => self.deferred.push(other),
"""
if save_mesh_arm not in text:
    if text.count(save_match_anchor) != 1:
        raise SystemExit("Could not locate Streaming::save deferred-result match")
    text = text.replace(save_match_anchor, save_mesh_arm + save_match_anchor, 1)

save_resume = """        #[cfg(target_os = "android")]
        self.shared.done.end_mesh_drain();
"""
save_clear_anchor = """        self.written.clear();
"""
save_start = text.index("pub fn save(")
save_end_index = text.index("pub fn poll_save(", save_start)
save_slice = text[save_start:save_end_index]
if save_resume not in save_slice:
    if save_slice.count(save_clear_anchor) != 1:
        raise SystemExit("Could not locate Streaming::save completion to resume mesh admission")
    save_slice = save_slice.replace(save_clear_anchor, save_clear_anchor + save_resume, 1)
    text = text[:save_start] + save_slice + text[save_end_index:]

poll_drain = """        #[cfg(target_os = "android")]
        {
            self.shared.done.begin_mesh_drain();
            let mut deferred = std::mem::take(&mut self.deferred).into_iter();
            while let Some(done) = deferred.next() {
                match done {
                    Done::Decorated(x, z, region, finals, writes) => {
                        self.receive_decorated(x, z, *region, finals, writes, world)
                    }
                    Done::Generated(chunk) => self.receive_generated(chunk, world),
                    Done::Saved(protos) => self.receive_saved(protos),
                    Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view),
                    Done::MeshRejected(x, sy, z, bytes, seq) => {
                        self.shared.done.release_mesh_results(0, 1);
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            log::error!("Horizon: section {key:?} mesh output used {bytes} bytes; Android producer cap is 16 MiB, automatic retry disabled");
                        }
                    }
                    Done::Meshed(x, sy, z, mesh, seq) => {
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            if world.chunks.contains_key(&(x, z)) {
                                world.dirty_sections.insert(key);
                            }
                        }
                        self.free(vec![(key, mesh)]);
                    }
                    Done::MeshDeferred(x, sy, z, seq) => {
                        self.shared.done.release_mesh_results(0, 1);
                        let key = (x, sy, z);
                        if self.meshing.get(&key) == Some(&seq) {
                            self.meshing.remove(&key);
                            if world.chunks.contains_key(&(x, z)) {
                                world.dirty_sections.insert(key);
                            }
                        }
                    }
                    other => self.deferred.push(other),
                }
                if started.elapsed() >= std::time::Duration::from_millis(2) {
                    self.deferred.extend(deferred);
                    return false;
                }
            }
        }
"""
poll_anchor = """        while let Some(done) = self.shared.done.try_recv() {
"""
poll_start = text.index("pub fn poll_save(")
poll_end = text.index("impl Drop for Streaming", poll_start)
poll_slice = text[poll_start:poll_end]
if poll_drain not in poll_slice:
    if poll_slice.count(poll_anchor) != 1 or poll_slice.count("        let started = std::time::Instant::now();\n") != 1:
        raise SystemExit("Could not locate Streaming::poll_save")
    poll_slice = poll_slice.replace(poll_anchor, poll_drain + poll_anchor, 1)
    text = text[:poll_start] + poll_slice + text[poll_end:]

poll_mesh_arms = """                #[cfg(target_os = "android")]
                Done::MeshRejected(x, sy, z, bytes, seq) => {
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        log::error!("Horizon: section {key:?} mesh output used {bytes} bytes; Android producer cap is 16 MiB, automatic retry disabled");
                    }
                }
                #[cfg(target_os = "android")]
                Done::Meshed(x, sy, z, mesh, seq) => {
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        if world.chunks.contains_key(&(x, z)) {
                            world.dirty_sections.insert(key);
                        }
                    }
                    self.free(vec![(key, mesh)]);
                }
                #[cfg(target_os = "android")]
                Done::MeshDeferred(x, sy, z, seq) => {
                    self.shared.done.release_mesh_results(0, 1);
                    let key = (x, sy, z);
                    if self.meshing.get(&key) == Some(&seq) {
                        self.meshing.remove(&key);
                        if world.chunks.contains_key(&(x, z)) {
                            world.dirty_sections.insert(key);
                        }
                    }
                }
"""
poll_match_anchor = """                Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view),
                other => self.deferred.push(other),
"""
poll_match_replacement = """                Done::LightView(x, z, proto, view) => self.receive_light_view(x, z, proto, view),
""" + poll_mesh_arms + """                other => self.deferred.push(other),
"""
poll_start = text.index("pub fn poll_save(")
poll_end = text.index("impl Drop for Streaming", poll_start)
poll_slice = text[poll_start:poll_end]
if poll_mesh_arms not in poll_slice:
    if poll_slice.count(poll_match_anchor) != 1:
        raise SystemExit("Could not uniquely locate Streaming::poll_save Done::LightView match arm")
    poll_slice = poll_slice.replace(poll_match_anchor, poll_match_replacement, 1)
    text = text[:poll_start] + poll_slice + text[poll_end:]

poll_final = """        let complete = self.saving == 0;
        #[cfg(target_os = "android")]
        if complete {
            self.shared.done.end_mesh_drain();
        }
        complete
"""
if poll_final not in text:
    if text.count("        self.saving == 0\n") != 1:
        raise SystemExit("Could not locate Streaming::poll_save final result")
    text = text.replace("        self.saving == 0\n", poll_final, 1)

drop_anchor = """        self.shared.stop.store(true, Ordering::Relaxed);
        self.shared.ready.notify_all();
"""
drop_replacement = """        self.shared.stop.store(true, Ordering::Relaxed);
        self.shared.ready.notify_all();
        #[cfg(target_os = "android")]
        self.shared.done.wake_mesh_waiters();
"""
if drop_replacement not in text:
    if text.count(drop_anchor) != 1:
        raise SystemExit("Could not locate Streaming::drop worker wakeup")
    text = text.replace(drop_anchor, drop_replacement, 1)

drop_drain = """        #[cfg(target_os = "android")]
        {
            self.shared.done.begin_mesh_drain();
            let deferred = std::mem::take(&mut self.deferred);
            for done in deferred {
                match done {
                    Done::Saved(_) => self.saving -= 1,
                    Done::MeshRejected(_, _, _, _, _) => {
                        self.shared.done.release_mesh_results(0, 1);
                    }
                    Done::MeshDeferred(_, _, _, _) => {
                        self.shared.done.release_mesh_results(0, 1);
                    }
                    Done::Meshed(x, sy, z, mesh, _) => {
                        self.free(vec![((x, sy, z), mesh)]);
                    }
                    _ => {}
                }
            }
        }
"""
drop_start = """impl Drop for Streaming {
    fn drop(&mut self) {
"""
if drop_drain not in text:
    if text.count(drop_start) != 1:
        raise SystemExit("Could not locate Streaming::drop")
    text = text.replace(drop_start, drop_start + drop_drain, 1)

drop_mesh_arms = """                #[cfg(target_os = "android")]
                Some(Done::MeshDeferred(_, _, _, _)) => {
                    self.shared.done.release_mesh_results(0, 1);
                }
                #[cfg(target_os = "android")]
                Some(Done::MeshRejected(_, _, _, _, _)) => {
                    self.shared.done.release_mesh_results(0, 1);
                }
                #[cfg(target_os = "android")]
                Some(Done::Meshed(x, sy, z, mesh, _)) => {
                    self.free(vec![((x, sy, z), mesh)]);
                }
"""
drop_match_anchor = """                Some(Done::Saved(_)) => self.saving -= 1,
"""
if drop_mesh_arms not in text:
    if text.count(drop_match_anchor) != 1:
        raise SystemExit("Could not locate Streaming::drop save completion match")
    text = text.replace(drop_match_anchor, drop_match_anchor + drop_mesh_arms, 1)

test_anchor = """    #[test]
    fn mesh_pool_reuses_capacity_with_clean_geometry_state() {
"""
tests = """    #[test]
    fn mailbox_reservations_block_at_the_exact_byte_budget_and_wake_on_release() {
        let mailbox = Arc::new(Mailbox::with_mesh_budget(8));
        let stop = Arc::new(AtomicBool::new(false));
        let first = mailbox.reserve_mesh_bytes(&stop, 8).unwrap();
        assert_eq!(mailbox.reserved_mesh_bytes(), 8);
        let (sent, received) = std::sync::mpsc::channel();
        let (waiting, is_waiting) = std::sync::mpsc::channel();
        let worker_mailbox = mailbox.clone();
        let worker_stop = stop.clone();
        let worker = thread::spawn(move || {
            waiting.send(()).unwrap();
            let reservation = worker_mailbox
                .reserve_mesh_bytes(&worker_stop, 1)
                .expect("released capacity should wake the producer");
            sent.send(worker_mailbox.reserved_mesh_bytes()).unwrap();
            drop(reservation);
        });
        is_waiting.recv_timeout(std::time::Duration::from_secs(1)).unwrap();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
        while mailbox.waiting_mesh_workers() == 0 {
            assert!(std::time::Instant::now() < deadline, "producer did not enter the reservation wait");
            thread::yield_now();
        }
        assert!(received.try_recv().is_err());
        drop(first);
        assert_eq!(
            received.recv_timeout(std::time::Duration::from_secs(1)).unwrap(),
            1
        );
        worker.join().unwrap();
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
    }

    #[test]
    fn mailbox_commit_transfers_only_actual_mesh_capacity_to_streaming_release() {
        let mailbox = Mailbox::with_mesh_budget(16);
        let stop = AtomicBool::new(false);
        let reservation = mailbox.reserve_mesh_bytes(&stop, 16).unwrap();
        assert!(reservation.commit(5));
        assert_eq!(mailbox.reserved_mesh_bytes(), 5);
        assert_eq!(mailbox.reserved_mesh_count(), 1);
        mailbox.release_mesh_results(5, 1);
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
        assert_eq!(mailbox.reserved_mesh_count(), 0);
    }

    #[test]
    fn mailbox_bounds_zero_byte_results_by_count_until_game_releases_them() {
        let mailbox = Arc::new(Mailbox::with_mesh_limits(8, 1));
        let stop = Arc::new(AtomicBool::new(false));
        let empty_mesh = mailbox.reserve_mesh_bytes(&stop, 8).unwrap();
        assert!(empty_mesh.commit(0));
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
        assert_eq!(mailbox.reserved_mesh_count(), 1);

        let (waiting, is_waiting) = std::sync::mpsc::channel();
        let (sent, received) = std::sync::mpsc::channel();
        let worker_mailbox = mailbox.clone();
        let worker_stop = stop.clone();
        let worker = thread::spawn(move || {
            waiting.send(()).unwrap();
            let reservation = worker_mailbox
                .reserve_mesh_bytes(&worker_stop, 0)
                .expect("released result slot should wake an empty-mesh producer");
            sent.send(worker_mailbox.reserved_mesh_count()).unwrap();
            drop(reservation);
        });
        is_waiting.recv_timeout(std::time::Duration::from_secs(1)).unwrap();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
        while mailbox.waiting_mesh_workers() == 0 {
            assert!(std::time::Instant::now() < deadline, "empty-mesh producer did not enter the count wait");
            thread::yield_now();
        }
        assert!(received.try_recv().is_err());
        mailbox.release_mesh_results(0, 1);
        assert_eq!(received.recv_timeout(std::time::Duration::from_secs(1)).unwrap(), 1);
        worker.join().unwrap();
        assert_eq!(mailbox.reserved_mesh_count(), 0);
    }

    #[test]
    fn mailbox_rejects_mesh_larger_than_the_reservation_but_holds_count_until_consumed() {
        let mailbox = Mailbox::with_mesh_budget(16);
        let stop = AtomicBool::new(false);
        let reservation = mailbox.reserve_mesh_bytes(&stop, 16).unwrap();
        assert!(!reservation.commit(17));
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
        assert_eq!(mailbox.reserved_mesh_count(), 1);
        mailbox.release_mesh_results(0, 1);
        assert_eq!(mailbox.reserved_mesh_count(), 0);
    }

    #[test]
    fn mailbox_mesh_drain_wakes_blocked_producers_and_restores_admission_after_save() {
        let mailbox = Arc::new(Mailbox::with_mesh_budget(8));
        let stop = Arc::new(AtomicBool::new(false));
        let first = mailbox.reserve_mesh_bytes(&stop, 8).unwrap();
        let (waiting, is_waiting) = std::sync::mpsc::channel();
        let (sent, received) = std::sync::mpsc::channel();
        let worker_mailbox = mailbox.clone();
        let worker_stop = stop.clone();
        let worker = thread::spawn(move || {
            waiting.send(()).unwrap();
            let reservation = worker_mailbox.reserve_mesh_bytes(&worker_stop, 1);
            sent.send(reservation.is_none()).unwrap();
            drop(reservation);
        });
        is_waiting.recv_timeout(std::time::Duration::from_secs(1)).unwrap();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
        while mailbox.waiting_mesh_workers() == 0 {
            assert!(std::time::Instant::now() < deadline, "producer did not enter the reservation wait");
            thread::yield_now();
        }
        mailbox.begin_mesh_drain();
        assert!(received.recv_timeout(std::time::Duration::from_secs(1)).unwrap());
        worker.join().unwrap();
        drop(first);
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
        mailbox.end_mesh_drain();
        let after_save = mailbox.reserve_mesh_bytes(&stop, 8).unwrap();
        assert_eq!(mailbox.reserved_mesh_bytes(), 8);
        drop(after_save);
        assert_eq!(mailbox.reserved_mesh_bytes(), 0);
    }

    #[test]
    fn mailbox_deferred_results_are_count_bounded_during_save_drain() {
        let mut budgeted = Mailbox::with_mesh_budget(32);
        budgeted.mesh_count_budget = 2;
        let mailbox = Arc::new(budgeted);
        let stop = Arc::new(AtomicBool::new(false));
        mailbox.begin_mesh_drain();
        let (waiting, is_waiting) = std::sync::mpsc::channel();
        let (sent, received) = std::sync::mpsc::channel();
        let worker_mailbox = mailbox.clone();
        let worker_stop = stop.clone();
        let worker = thread::spawn(move || {
            waiting.send(()).unwrap();
            assert!(worker_mailbox.reserve_mesh_bytes(&worker_stop, 16).is_none());
            assert!(worker_mailbox.reserve_deferred_mesh_result(&worker_stop));
            sent.send(worker_mailbox.reserved_mesh_count()).unwrap();
            assert!(worker_mailbox.reserve_deferred_mesh_result(&worker_stop));
            sent.send(worker_mailbox.reserved_mesh_count()).unwrap();
            assert!(worker_mailbox.reserve_deferred_mesh_result(&worker_stop));
            sent.send(worker_mailbox.reserved_mesh_count()).unwrap();
        });
        is_waiting.recv_timeout(std::time::Duration::from_secs(1)).unwrap();
        assert_eq!(received.recv_timeout(std::time::Duration::from_secs(1)).unwrap(), 1);
        assert_eq!(received.recv_timeout(std::time::Duration::from_secs(1)).unwrap(), 2);
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
        while mailbox.waiting_mesh_workers() == 0 {
            assert!(std::time::Instant::now() < deadline, "deferred worker did not wait at the count cap");
            thread::yield_now();
        }
        assert!(received.try_recv().is_err(), "deferred results must not exceed the shared count cap");
        mailbox.release_mesh_results(0, 1);
        assert_eq!(received.recv_timeout(std::time::Duration::from_secs(1)).unwrap(), 2);
        worker.join().unwrap();
        assert_eq!(mailbox.reserved_mesh_count(), 2);
        mailbox.release_mesh_results(0, 2);
        assert_eq!(mailbox.reserved_mesh_count(), 0);
    }

    #[test]
    fn mailbox_shutdown_wakes_worker_waiting_for_deferred_count_capacity() {
        let mut budgeted = Mailbox::with_mesh_budget(32);
        budgeted.mesh_count_budget = 1;
        let mailbox = Arc::new(budgeted);
        let stop = Arc::new(AtomicBool::new(false));
        mailbox.begin_mesh_drain();
        assert!(mailbox.reserve_deferred_mesh_result(&stop));
        let (waiting, is_waiting) = std::sync::mpsc::channel();
        let (sent, received) = std::sync::mpsc::channel();
        let worker_mailbox = mailbox.clone();
        let worker_stop = stop.clone();
        let worker = thread::spawn(move || {
            waiting.send(()).unwrap();
            sent.send(worker_mailbox.reserve_deferred_mesh_result(&worker_stop)).unwrap();
        });
        is_waiting.recv_timeout(std::time::Duration::from_secs(1)).unwrap();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(1);
        while mailbox.waiting_mesh_workers() == 0 {
            assert!(std::time::Instant::now() < deadline, "mesh worker did not enter the deferred count wait");
            thread::yield_now();
        }
        stop.store(true, Ordering::Relaxed);
        mailbox.wake_mesh_waiters();
        assert!(!received.recv_timeout(std::time::Duration::from_secs(1)).unwrap());
        worker.join().unwrap();
        assert_eq!(mailbox.reserved_mesh_count(), 1);
        mailbox.release_mesh_results(0, 1);
        assert_eq!(mailbox.reserved_mesh_count(), 0);
    }

"""
if tests not in text:
    if text.count(test_anchor) != 1:
        raise SystemExit("Could not locate Streaming unit-test insertion point")
    text = text.replace(test_anchor, tests + test_anchor, 1)

streaming.write_text(text, encoding="utf-8")

# Pending meshes retain the producer reservation after Streaming::update. On
# Android they must return through the same Streaming before any world reset
# drops the queue. Skip the three paths which replace Streaming immediately
# before clearing the old Game queue: the old mailbox is already being dropped.
for relative in (
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/game/remote.rs",
    "crates/horizon-client/src/game/packs.rs",
    "crates/horizon-client/src/game/saving.rs",
):
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"Missing Game queue owner: {path}")
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    release_call = "self.streaming.free(std::mem::take(&mut self.pending_uploads));"
    release_targets: set[int] = set()
    for index, line in enumerate(lines):
        if line.strip() == "self.pending_uploads.clear();":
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
            release_targets.add(replacement)
    result = []
    already_targets: set[int] = set()
    inserted_targets: set[int] = set()
    for index, line in enumerate(lines):
        if index in release_targets:
            already = (
                index >= 2
                and lines[index - 2].strip() == '#[cfg(target_os = "android")]'
                and lines[index - 1].strip() == release_call
            )
            if already:
                already_targets.add(index)
            else:
                inserted_targets.add(index)
                indent = line[:len(line) - len(line.lstrip())]
                result.append(indent + '#[cfg(target_os = "android")]\n')
                result.append(indent + release_call + "\n")
        result.append(line)
    updated = "".join(result)
    if len(already_targets | inserted_targets) != len(release_targets):
        raise SystemExit(f"Failed to preserve producer reservations while clearing {relative}")
    path.write_text(updated, encoding="utf-8")

game_path = root / "crates/horizon-client/src/game.rs"
game_text = game_path.read_text(encoding="utf-8")

save_level_anchor = """    fn save_level(&mut self, wait: bool) -> Result<()> {
"""
save_release_helper = """    #[cfg(target_os = "android")]
    fn release_pending_uploads_for_save(&mut self) {
        let pending_uploads = std::mem::take(&mut self.pending_uploads);
        for (key, _) in &pending_uploads {
            if self.world.chunks.contains_key(&(key.0, key.2)) {
                self.world.dirty_sections.insert(*key);
            }
        }
        self.streaming.free(pending_uploads);
    }

"""
if save_release_helper not in game_text:
    if game_text.count(save_level_anchor) != 1:
        raise SystemExit("Could not locate Game::save_level to install pending-mesh save release helper")
    game_text = game_text.replace(save_level_anchor, save_release_helper + save_level_anchor, 1)

save_call = "        self.streaming.save(&mut self.world, true);\n"
save_release = "        #[cfg(target_os = \"android\")]\n        self.release_pending_uploads_for_save();\n" + save_call
if save_release not in game_text:
    if game_text.count(save_call) != 1:
        raise SystemExit("Could not locate switch_level's blocking Streaming::save call")
    game_text = game_text.replace(save_call, save_release, 1)
    game_path.write_text(game_text, encoding="utf-8")

save_level_call = "        self.streaming.save(&mut self.world, wait);\n"
save_level_release = "        #[cfg(target_os = \"android\")]\n        self.release_pending_uploads_for_save();\n" + save_level_call
if save_level_release not in game_text:
    if game_text.count(save_level_call) != 1:
        raise SystemExit("Could not locate save_level's wait-parameter Streaming::save call")
    game_text = game_text.replace(save_level_call, save_level_release, 1)
    game_path.write_text(game_text, encoding="utf-8")

saving_path = root / "crates/horizon-client/src/game/saving.rs"
saving_text = saving_path.read_text(encoding="utf-8")
poll_call = "                    if self.streaming.poll_save(&mut self.world) {\n"
poll_release = "                    #[cfg(target_os = \"android\")]\n                    self.release_pending_uploads_for_save();\n" + poll_call
if poll_release not in saving_text:
    if saving_text.count(poll_call) != 1:
        raise SystemExit("Could not locate the incremental closing-save poll")
    saving_text = saving_text.replace(poll_call, poll_release, 1)
    saving_path.write_text(saving_text, encoding="utf-8")

print("Installed Android worker-result mesh reservations and nonblocking release path.")
