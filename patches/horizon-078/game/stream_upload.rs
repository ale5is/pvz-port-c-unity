//! Backend-neutral section upload scheduling and source-mesh ownership.
use std::{collections::HashSet, time::{Duration, Instant}};

pub(super) type SectionKey = (i32, i32, i32);

const MAX_PENDING_SECTION_UPLOADS: usize = 512;
const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;
const MAX_SECTION_UPLOAD_SOURCE_BYTES: u64 = MAX_PENDING_SECTION_UPLOAD_BYTES / 2;
const MAX_DEFERRED_SECTION_RETRIES: usize = 4096;
const MAX_SECTION_RETRIES_PER_FRAME: usize = 32;

/// Add loaded retry keys once, retaining a hard bound on memory and scan cost.
pub(super) fn defer_retries(
    deferred: &mut Vec<SectionKey>,
    keys: impl IntoIterator<Item = SectionKey>,
    mut loaded: impl FnMut(SectionKey) -> bool,
) -> usize {
    let mut overflow = 0;
    for key in keys {
        if !loaded(key) || deferred.contains(&key) {
            continue;
        }
        if deferred.len() < MAX_DEFERRED_SECTION_RETRIES {
            deferred.push(key);
        } else {
            overflow += 1;
        }
    }
    overflow
}

/// Re-dirty at most 32 still-loaded keys, and only after pending uploads drain.
pub(super) fn retry_deferred(
    deferred: &mut Vec<SectionKey>,
    pending_empty: bool,
    mut loaded: impl FnMut(SectionKey) -> bool,
    mut dirty: impl FnMut(SectionKey),
) -> usize {
    if deferred.is_empty() {
        return 0;
    }
    let mut retried = 0;
    deferred.retain(|key| {
        if !loaded(*key) {
            false
        } else if pending_empty && retried < MAX_SECTION_RETRIES_PER_FRAME {
            dirty(*key);
            retried += 1;
            false
        } else {
            true
        }
    });
    retried
}

/// Count allocator capacity for every retained mesh vector, including metadata.
pub(super) fn capacity_bytes<T>(values: &Vec<T>) -> u64 {
    (values.capacity() as u64)
        .checked_mul(std::mem::size_of::<T>() as u64)
        .unwrap_or(u64::MAX)
}

pub(super) fn section_mesh_capacity_bytes(mesh: &horizon_client::mesher::SectionMesh) -> u64 {
    [
        capacity_bytes(&mesh.solid),
        capacity_bytes(&mesh.translucent),
        capacity_bytes(&mesh.block_entities),
        capacity_bytes(&mesh.lights),
        capacity_bytes(&mesh.sprite_layers),
    ]
    .iter().copied()
    .try_fold(std::mem::size_of::<horizon_client::mesher::SectionMesh>() as u64,
        |total, bytes| total.checked_add(bytes))
    .unwrap_or(u64::MAX)
}

/// Convert the queue's conservative byte total into the vector-capacity bytes
/// tracked by Streaming::Mailbox (which excludes each inline SectionMesh header).
#[cfg_attr(not(target_os = "android"), allow(dead_code))]
pub(super) fn section_mesh_dropped_capacity_bytes(
    queue_bytes: u64,
    dropped_count: usize,
) -> Option<usize> {
    let inline_headers = (dropped_count as u64)
        .checked_mul(std::mem::size_of::<horizon_client::mesher::SectionMesh>() as u64)?;
    usize::try_from(queue_bytes.checked_sub(inline_headers)?).ok()
}

pub(super) struct DrainOutcome<Mesh, Error> {
    /// Meshes successfully uploaded and safe to recycle after the frame upload.
    pub(super) free: Vec<(SectionKey, Mesh)>,
    /// Conservative queue bytes of rejected, replaced or unloaded meshes
    /// dropped here, including one inline SectionMesh header per value.
    #[cfg_attr(not(target_os = "android"), allow(dead_code))]
    pub(super) dropped_bytes: u64,
    /// Number of dropped SectionMesh values; queue bytes include each inline
    /// struct header while Streaming's reservation counts only vector capacity.
    #[cfg_attr(not(target_os = "android"), allow(dead_code))]
    pub(super) dropped_count: usize,
    /// An upload failure leaves that mesh and all unvisited meshes pending.
    pub(super) error: Option<Error>,
    /// One or more incoming meshes were rejected by queue admission.
    pub(super) queue_full: bool,
    /// Loaded sections rejected only because temporary queue capacity was exhausted.
    pub(super) retry: Vec<SectionKey>,
    /// Loaded sections whose source mesh can never fit the source+staging cap.
    pub(super) oversized: Vec<SectionKey>,
}

fn rejected_keys<Mesh>(
    uploads: &[(SectionKey, Mesh)],
    loaded: &mut impl FnMut(SectionKey) -> bool,
    size_bytes: &mut impl FnMut(&Mesh) -> u64,
) -> (Vec<SectionKey>, Vec<SectionKey>) {
    let mut retry = Vec::new();
    let mut oversized = Vec::new();
    let mut retry_seen = HashSet::new();
    let mut oversized_seen = HashSet::new();
    for (key, mesh) in uploads {
        if loaded(*key) {
            if size_bytes(mesh) > MAX_SECTION_UPLOAD_SOURCE_BYTES {
                if oversized_seen.insert(*key) {
                    retry.retain(|retry_key| retry_key != key);
                    retry_seen.remove(key);
                    oversized.push(*key);
                }
            } else if !oversized_seen.contains(key) && retry_seen.insert(*key) {
                retry.push(*key);
            }
        }
    }
    (retry, oversized)
}

/// Merge fresh worker output, discard obsolete work, and upload nearest sections first.
/// The upload callback borrows the mesh and may fail; on failure the mesh remains
/// owned by `pending` and is retried on a later frame.
pub(super) fn drain<Mesh, Error>(
    pending: &mut Vec<(SectionKey, Mesh)>,
    uploads: Vec<(SectionKey, Mesh)>,
    center: (i32, i32),
    budgeted: bool,
    fast_path: bool,
    budget: Option<&mut horizon_client::gfx::upload_budget::UploadBudget>,
    mut loaded: impl FnMut(SectionKey) -> bool,
    mut size_bytes: impl FnMut(&Mesh) -> u64,
    mut upload: impl FnMut(SectionKey, &Mesh) -> Result<(), Error>,
) -> DrainOutcome<Mesh, Error> {
    let mut free = Vec::new();
    let mut dropped_bytes = 0u64;
    let mut dropped_count = 0usize;

    // Preserve the original small desktop fast path: no queueing, sorting or timer.
    if fast_path {
        let mut remaining = uploads.into_iter();
        while let Some((key, mesh)) = remaining.next() {
            if let Err(error) = upload(key, &mesh) {
                pending.push((key, mesh));
                pending.extend(remaining);
                return DrainOutcome { free, dropped_bytes, dropped_count, error: Some(error), queue_full: false, retry: Vec::new(), oversized: Vec::new() };
            }
            free.push((key, mesh));
        }
        return DrainOutcome { free, dropped_bytes, dropped_count, error: None, queue_full: false, retry: Vec::new(), oversized: Vec::new() };
    }

    // Work for columns that have left the world is deliberately discarded.
    // Keep an existing same-key pending mesh until its replacement has passed
    // the byte/count preflight; a rejected new mesh must not erase retry work.
    let had_fresh = !uploads.is_empty();
    // Unloaded work is obsolete. Drop it here, but report its exact capacity
    // so Game releases the producer reservation through the originating mailbox.
    let mut free_bytes = 0u64;
    let mut removed_stale = false;
    let mut index = 0;
    while index < pending.len() {
        if !loaded(pending[index].0) {
            let stale = pending.swap_remove(index);
            removed_stale = true;
            dropped_bytes = dropped_bytes
                .checked_add(size_bytes(&stale.1))
                .unwrap_or(u64::MAX);
            dropped_count = dropped_count.saturating_add(1);
            drop(stale);
        } else {
            index += 1;
        }
    }
    let mut queue_full = false;
    // `free_bytes` accounts only for successful uploads still held in `free`;
    // discarded source buffers are dropped immediately and reported separately.
    let mut pending_bytes = match pending.iter().try_fold(0u64, |total, (_, mesh)| {
        total.checked_add(size_bytes(mesh))
    }) {
        Some(bytes) => bytes,
        None => {
            let (retry, oversized) = rejected_keys(&uploads, &mut loaded, &mut size_bytes);
            dropped_bytes = uploads.iter().try_fold(dropped_bytes, |total, (_, mesh)| {
                total.checked_add(size_bytes(mesh))
            }).unwrap_or(u64::MAX);
            dropped_count = dropped_count.saturating_add(uploads.len());
            drop(uploads);
            return DrainOutcome { free, dropped_bytes, dropped_count, error: None, queue_full: true, retry, oversized };
        }
    };
    let mut retry = Vec::new();
    let mut oversized = Vec::new();
    let mut retry_seen = HashSet::new();
    let mut oversized_seen = HashSet::new();
    for item @ (key, _) in uploads {
        let bytes = size_bytes(&item.1);
        if loaded(key) {
            let replaced = pending.iter().position(|(queued_key, _)| *queued_key == key);
            let replaced_bytes = replaced.map(|index| size_bytes(&pending[index].1)).unwrap_or(0);
            let next_bytes = pending_bytes.checked_sub(replaced_bytes)
                .and_then(|used| used.checked_add(bytes));
            let replaced_count = if replaced.is_some() { 1 } else { 0 };
            let next_count = pending.len() - replaced_count + 1;
            let retained_largest = pending.iter().enumerate()
                .filter(|(index, _)| Some(*index) != replaced)
                .map(|(_, (_, mesh))| size_bytes(mesh))
                .max()
                .unwrap_or(0);
            let next_largest = retained_largest.max(bytes);
            let next_free_bytes = free_bytes.checked_add(replaced_bytes);
            let peak = next_free_bytes
                .and_then(|freed| next_bytes.and_then(|queued| freed.checked_add(queued)))
                .and_then(|total| total.checked_add(next_largest));
            if bytes > MAX_SECTION_UPLOAD_SOURCE_BYTES {
                if oversized_seen.insert(key) {
                    retry.retain(|retry_key| *retry_key != key);
                    retry_seen.remove(&key);
                    oversized.push(key);
                }
                dropped_bytes = dropped_bytes.checked_add(bytes).unwrap_or(u64::MAX);
                dropped_count = dropped_count.saturating_add(1);
                drop(item);
                queue_full = true;
            } else if
                next_count > MAX_PENDING_SECTION_UPLOADS ||
                peak.map_or(true, |total| total > MAX_PENDING_SECTION_UPLOAD_BYTES) {
                if !oversized_seen.contains(&key) && retry_seen.insert(key) {
                    retry.push(key);
                }
                // Keep the key for an idle-only remesh, but release the
                // rejected source mesh now so it cannot starve old pending work.
                dropped_bytes = dropped_bytes.checked_add(bytes).unwrap_or(u64::MAX);
                dropped_count = dropped_count.saturating_add(1);
                drop(item);
                queue_full = true;
            } else {
                if let Some(index) = replaced {
                    let replaced_mesh = pending.remove(index);
                    dropped_bytes = dropped_bytes
                        .checked_add(replaced_bytes)
                        .unwrap_or(u64::MAX);
                    dropped_count = dropped_count.saturating_add(1);
                    drop(replaced_mesh);
                }
                pending.push(item);
                pending_bytes = next_bytes.expect("validated section queue byte total");
            }
        } else {
            dropped_bytes = dropped_bytes.checked_add(bytes).unwrap_or(u64::MAX);
            dropped_count = dropped_count.saturating_add(1);
            drop(item);
        }
    }

    // Sort far-to-near because the queue is popped from its end.
    if had_fresh || removed_stale || pending.len() <= 64 {
        let distance = |key: &SectionKey| {
            (key.0 - center.0).pow(2) + (key.2 - center.1).pow(2)
        };
        pending.sort_unstable_by_key(|(key, _)| std::cmp::Reverse(distance(key)));
    }

    let budget = budget.expect("budgeted drain requires the existing UploadBudget");
    let started = Instant::now();
    let mut uploaded = false;
    while let Some((_, mesh)) = pending.last() {
        // Keep the upstream automatic desktop burst's 2 ms continuation slice.
        if !budgeted && uploaded && started.elapsed() >= Duration::from_millis(2) {
            break;
        }
        let bytes = size_bytes(mesh);
        // The popped source mesh remains alive while the backend copies it to staging.
        // Admission reserved the largest queued mesh, so this peak is bounded.
        if free_bytes.checked_add(pending_bytes)
            .and_then(|used| used.checked_add(bytes))
            .map_or(true, |peak| peak > MAX_PENDING_SECTION_UPLOAD_BYTES) {
            break;
        }
        if !budget.allows(bytes, started.elapsed()) {
            break;
        }
        let (key, mesh) = pending.pop().expect("checked above");
        if let Err(error) = upload(key, &mesh) {
            pending.push((key, mesh));
            return DrainOutcome { free, dropped_bytes, dropped_count, error: Some(error), queue_full, retry, oversized };
        }
        uploaded = true;
        budget.record(bytes);
        pending_bytes = pending_bytes.checked_sub(bytes)
            .expect("section queue pending-byte accounting must not underflow after upload");
        free_bytes = free_bytes.checked_add(bytes)
            .expect("section queue free-byte accounting is bounded by the in-flight peak preflight");
        free.push((key, mesh));
    }
    DrainOutcome { free, dropped_bytes, dropped_count, error: None, queue_full, retry, oversized }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mesh(id: u8) -> (SectionKey, u8) { ((i32::from(id), 0, 0), id) }
    fn unlimited() -> horizon_client::gfx::upload_budget::UploadBudget {
        horizon_client::gfx::upload_budget::UploadBudget::new(0, 0, false)
    }
    fn loaded(_: SectionKey) -> bool { true }

    #[test]
    fn dropped_mesh_capacity_subtracts_exact_inline_section_headers() {
        let header = std::mem::size_of::<horizon_client::mesher::SectionMesh>() as u64;
        assert_eq!(section_mesh_dropped_capacity_bytes(header + 123, 1), Some(123));
        assert_eq!(section_mesh_dropped_capacity_bytes(header - 1, 1), None);
        assert_eq!(section_mesh_dropped_capacity_bytes(0, 0), Some(0));
    }

    #[test]
    fn budgeted_queue_uploads_nearest_first() {
        let mut pending = Vec::new();
        let mut order = Vec::new();
        let result = drain(&mut pending, vec![mesh(9), mesh(2), mesh(5)], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| 1,
            |key, _| { order.push(key.0); Ok::<_, ()>(()) });
        assert_eq!(order, [2, 5, 9]);
        assert_eq!(result.free.len(), 3);
        assert!(pending.is_empty());
        assert!(result.error.is_none());
    }

    #[test]
    fn fresh_mesh_replaces_pending_mesh_with_the_same_key() {
        let key = (4, 0, 0);
        let mut pending = vec![(key, 1_u8), ((8, 0, 0), 8_u8)];
        let result = drain(&mut pending, vec![(key, 2_u8)], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| 1, |_, _| Ok::<_, ()>(()));
        assert!(result.free.contains(&(key, 2)));
        assert!(result.free.contains(&((8, 0, 0), 8)));
        assert!(!result.free.contains(&(key, 1)));
        assert_eq!(result.dropped_bytes, 1);
        assert_eq!(result.dropped_count, 1);
        assert!(!pending.iter().any(|(pending_key, _)| *pending_key == key));
    }

    #[test]
    fn unloaded_meshes_are_dropped_while_loaded_fresh_mesh_uploads() {
        let mut pending = vec![((7, 0, 0), 7_u8)];
        let mut uploaded = Vec::new();
        let result = drain(&mut pending, vec![((8, 0, 0), 8_u8), ((2, 0, 0), 2_u8)],
            (0, 0), true, false, Some(&mut unlimited()), |key| key.0 != 7 && key.0 != 8,
            |_| 1, |key, _| { uploaded.push(key.0); Ok::<_, ()>(()) });
        assert!(!result.free.contains(&((7, 0, 0), 7)));
        assert!(!result.free.contains(&((8, 0, 0), 8)));
        assert_eq!(result.dropped_bytes, 2);
        assert_eq!(result.dropped_count, 2);
        assert!(result.free.contains(&((2, 0, 0), 2)));
        assert_eq!(uploaded, [2]);
        assert!(pending.is_empty());
    }

    #[test]
    fn upload_budget_stops_after_its_count_limit() {
        let mut pending = Vec::new();
        let mut budget = horizon_client::gfx::upload_budget::UploadBudget::new(1, 0, false);
        let mut uploaded = Vec::new();
        let result = drain(&mut pending, vec![mesh(1), mesh(2), mesh(3)], (0, 0), true, false,
            Some(&mut budget), loaded, |_| 1,
            |key, _| { uploaded.push(key.0); Ok::<_, ()>(()) });
        assert_eq!(uploaded, [1]);
        assert_eq!(pending.iter().map(|(key, _)| key.0).collect::<Vec<_>>(), [3, 2]);
        assert_eq!(result.free, vec![mesh(1)]);
    }

    #[test]
    fn failed_upload_retains_source_mesh_and_unvisited_queue() {
        let mut pending = Vec::new();
        let result = drain(&mut pending, vec![mesh(1), mesh(2), mesh(3)], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| 1,
            |key, _| if key.0 == 2 { Err("upload failed") } else { Ok(()) });
        assert_eq!(result.error, Some("upload failed"));
        assert_eq!(pending, vec![mesh(3), mesh(2)]);
        assert_eq!(result.free, vec![mesh(1)]);
    }

    #[test]
    fn pending_queue_accepts_exact_inflight_peak_and_rejects_over_half_budget_mesh() {
        let mut pending = Vec::new();
        let result = drain(&mut pending, vec![mesh(1)], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| MAX_PENDING_SECTION_UPLOAD_BYTES / 2,
            |_, _| Err::<(), _>("retry"));
        assert_eq!(result.error, Some("retry"));
        assert!(!result.queue_full);
        assert_eq!(pending.len(), 1);

        let mut pending = Vec::new();
        let mut attempted = false;
        let result = drain(&mut pending, vec![mesh(2)], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| MAX_PENDING_SECTION_UPLOAD_BYTES / 2 + 1,
            |_, _| { attempted = true; Ok::<_, ()>(()) });
        assert!(result.queue_full);
        assert!(!attempted);
        assert!(pending.is_empty());
        assert!(result.free.is_empty());
        assert_eq!(result.dropped_bytes, MAX_SECTION_UPLOAD_SOURCE_BYTES + 1);
        assert_eq!(result.dropped_count, 1);
    }

    #[test]
    fn byte_saturated_queue_drops_rejected_new_source_and_still_drains_old_work() {
        let mut pending = vec![mesh(1)];
        let mut uploaded = Vec::new();
        let rejected = mesh(2);
        let result = drain(&mut pending, vec![rejected], (0, 0), true, false,
            Some(&mut unlimited()), loaded,
            |value| if *value == 1 { MAX_SECTION_UPLOAD_SOURCE_BYTES } else { 1 },
            |key, _| { uploaded.push(key.0); Ok::<_, ()>(()) });
        assert_eq!(result.retry, vec![(2, 0, 0)]);
        assert!(result.oversized.is_empty());
        assert_eq!(uploaded, [1]);
        assert!(pending.is_empty(), "rejected source memory must not starve the saturated queue");
        assert_eq!(result.free, vec![mesh(1)]);
        assert_eq!(result.dropped_bytes, 1);
        assert_eq!(result.dropped_count, 1);
    }

    #[test]
    fn section_queue_caps_retained_keys_at_512_and_preserves_existing_work() {
        let mut pending = Vec::new();
        let uploads: Vec<_> = (0..512).map(|id| ((id, 0, 0), id)).collect();
        let result = drain(&mut pending, uploads, (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| 1,
            |_, _| Err::<(), _>("retry"));
        assert_eq!(result.error, Some("retry"));
        assert!(!result.queue_full);
        assert_eq!(pending.len(), 512);

        let extra = ((600, 0, 0), 250_i32);
        let result = drain(&mut pending, vec![extra], (0, 0), true, false,
            Some(&mut unlimited()), loaded, |_| 1,
            |_, _| Err::<(), _>("retry"));
        assert!(result.queue_full);
        assert_eq!(pending.len(), 512);
        assert!(result.free.is_empty());
        assert_eq!(result.dropped_bytes, 1);
        assert_eq!(result.dropped_count, 1);
        assert_eq!(result.retry, vec![(600, 0, 0)]);
    }

    #[test]
    fn over_budget_same_key_replacement_preserves_old_pending_mesh_for_retry() {
        let key = (7, 0, 0);
        let old = (key, 1_u8);
        let mut pending = vec![old];
        let result = drain(&mut pending, vec![(key, 2_u8)], (0, 0), true, false,
            Some(&mut unlimited()), loaded,
            |mesh| if *mesh == 1 { 10 * 1024 * 1024 } else { 12 * 1024 * 1024 },
            |_, _| Err::<(), _>("retry old"));
        assert!(result.queue_full);
        assert_eq!(result.error, Some("retry old"));
        assert_eq!(pending, vec![old]);
        assert!(result.free.is_empty());
        assert_eq!(result.dropped_bytes, 12 * 1024 * 1024);
        assert_eq!(result.dropped_count, 1);
        assert_eq!(result.retry, vec![(7, 0, 0)]);
        assert!(result.oversized.is_empty());
    }

    #[test]
    fn same_key_replacement_retry_waits_until_old_pending_mesh_drains() {
        let key = (7, 0, 0);
        let mut deferred = vec![key];
        let mut dirtied = Vec::new();
        assert_eq!(retry_deferred(&mut deferred, false, |_| true, |key| dirtied.push(key)), 0);
        assert_eq!(deferred, vec![key]);
        assert!(dirtied.is_empty());
        assert_eq!(retry_deferred(&mut deferred, true, |_| true, |key| dirtied.push(key)), 1);
        assert_eq!(dirtied, vec![key]);
        assert!(deferred.is_empty());
    }

    #[test]
    fn temporary_queue_saturation_returns_exact_loaded_retry_keys() {
        let mut pending: Vec<_> = (0..512).map(|id| ((id, 0, 0), id as u16)).collect();
        let rejected = ((900, 0, 0), 9_u16);
        let unloaded = ((901, 0, 0), 10_u16);
        let result = drain(&mut pending, vec![rejected, unloaded], (0, 0), true, false,
            Some(&mut unlimited()), |key| key.0 != 901, |_| 1, |_, _| Ok::<_, ()>(()));
        assert_eq!(result.retry, vec![(900, 0, 0)]);
        assert!(result.oversized.is_empty());
        assert!(pending.is_empty(), "existing work must drain even while fresh meshes are rejected");
        assert!(!result.free.contains(&rejected));
        assert!(!result.free.contains(&unloaded));
        assert_eq!(result.free.len(), 512);
        assert_eq!(result.dropped_bytes, 2);
        assert_eq!(result.dropped_count, 2);
    }

    #[test]
    fn individually_oversized_mesh_is_terminal_and_never_scheduled_for_retry() {
        let mut pending = Vec::new();
        let oversized = mesh(33);
        let result = drain(&mut pending, vec![oversized], (0, 0), true, false,
            Some(&mut unlimited()), loaded,
            |_| MAX_SECTION_UPLOAD_SOURCE_BYTES + 1,
            |_, _| -> Result<(), &'static str> {
                panic!("oversized mesh must be rejected before upload")
            });
        assert!(result.retry.is_empty());
        assert_eq!(result.oversized, vec![(33, 0, 0)]);
        assert!(pending.is_empty());
        assert!(result.free.is_empty());
        assert_eq!(result.dropped_bytes, MAX_SECTION_UPLOAD_SOURCE_BYTES + 1);
        assert_eq!(result.dropped_count, 1);
    }

    #[test]
    fn deferred_retries_wait_for_idle_then_retry_at_most_32_loaded_keys() {
        let mut deferred: Vec<_> = (0..40).map(|id| (id, 0, 0)).collect();
        let mut dirtied = Vec::new();
        assert_eq!(retry_deferred(&mut deferred, false, |_| true, |key| dirtied.push(key)), 0);
        assert!(dirtied.is_empty());
        assert_eq!(retry_deferred(&mut deferred, true, |_| true, |key| dirtied.push(key)), 32);
        assert_eq!(dirtied.len(), 32);
        assert_eq!(deferred.len(), 8);
        assert_eq!(retry_deferred(&mut deferred, true, |_| true, |key| dirtied.push(key)), 8);
        assert!(deferred.is_empty());
    }

    #[test]
    fn deferred_retries_deduplicate_and_discard_unloaded_keys() {
        let mut deferred = Vec::new();
        let overflow = defer_retries(&mut deferred,
            [(1, 0, 1), (1, 0, 1), (2, 0, 2)], |key| key.0 != 2);
        assert_eq!(overflow, 0);
        assert_eq!(deferred, vec![(1, 0, 1)]);
        let mut dirtied = Vec::new();
        assert_eq!(retry_deferred(&mut deferred, true, |_| false, |key| dirtied.push(key)), 0);
        assert!(deferred.is_empty());
        assert!(dirtied.is_empty());
    }

    #[test]
    fn unloaded_deferred_keys_are_pruned_while_upload_queue_is_busy() {
        let mut deferred = vec![(1, 0, 1), (2, 0, 2)];
        let mut dirtied = Vec::new();
        assert_eq!(retry_deferred(&mut deferred, false, |key| key.0 == 1,
            |key| dirtied.push(key)), 0);
        assert_eq!(deferred, vec![(1, 0, 1)]);
        assert!(dirtied.is_empty());
    }

    #[test]
    fn deferred_retry_storage_is_bounded_and_reports_overflow() {
        let mut deferred: Vec<SectionKey> = (0..MAX_DEFERRED_SECTION_RETRIES)
            .map(|id| (id as i32, 0, 0))
            .collect();
        let overflow = defer_retries(&mut deferred, [(5000, 0, 0), (5001, 0, 0)], |_| true);
        assert_eq!(overflow, 2);
        assert_eq!(deferred.len(), MAX_DEFERRED_SECTION_RETRIES);
    }

    #[test]
    fn automatic_desktop_queue_keeps_its_two_millisecond_slice() {
        let mut pending = Vec::new();
        let mut budget = unlimited();
        let mut uploaded = Vec::new();
        let result = drain(&mut pending, (1..=9).map(mesh).collect(), (0, 0), false, false,
            Some(&mut budget), loaded, |_| 1,
            |key, _| {
                uploaded.push(key.0);
                std::thread::sleep(Duration::from_millis(3));
                Ok::<_, ()>(())
            });
        assert_eq!(uploaded.len(), 1);
        assert_eq!(result.free.len(), 1);
        assert_eq!(pending.len(), 8);
    }

    #[test]
    fn small_desktop_fast_path_still_uploads_the_whole_batch() {
        let mut pending = Vec::new();
        let mut uploaded = Vec::new();
        let result = drain(&mut pending, (1..=8).map(mesh).collect(), (0, 0), false, true,
            None, loaded, |_| 1,
            |key, _| {
                uploaded.push(key.0);
                std::thread::sleep(Duration::from_millis(1));
                Ok::<_, ()>(())
            });
        assert_eq!(uploaded.len(), 8);
        assert_eq!(result.free.len(), 8);
        assert!(pending.is_empty());
    }
}
