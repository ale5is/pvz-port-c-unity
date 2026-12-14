//! Backend-neutral section upload scheduling and source-mesh ownership.
use std::{collections::HashSet, time::{Duration, Instant}};

pub(super) type SectionKey = (i32, i32, i32);

pub(super) struct DrainOutcome<Mesh, Error> {
    /// Meshes successfully uploaded or deliberately discarded as stale/unloaded.
    pub(super) free: Vec<(SectionKey, Mesh)>,
    /// An upload failure leaves that mesh and all unvisited meshes pending.
    pub(super) error: Option<Error>,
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

    // Preserve the original small desktop fast path: no queueing, sorting or timer.
    if fast_path {
        let mut remaining = uploads.into_iter();
        while let Some((key, mesh)) = remaining.next() {
            if let Err(error) = upload(key, &mesh) {
                pending.push((key, mesh));
                pending.extend(remaining);
                return DrainOutcome { free, error: Some(error) };
            }
            free.push((key, mesh));
        }
        return DrainOutcome { free, error: None };
    }

    // A new mesh supersedes the old pending mesh for the same section. Work for
    // columns that have left the world is deliberately discarded as well.
    let fresh: HashSet<SectionKey> = uploads.iter().map(|(key, _)| *key).collect();
    let had_fresh = !fresh.is_empty();
    free.extend(pending.extract_if(.., |(key, _)| fresh.contains(key) || !loaded(*key)));
    for item @ (key, _) in uploads {
        if loaded(key) {
            pending.push(item);
        } else {
            free.push(item);
        }
    }

    // Sort far-to-near because the queue is popped from its end.
    if had_fresh || pending.len() <= 64 {
        let distance = |key: &SectionKey| {
            (key.0 - center.0).pow(2) + (key.2 - center.1).pow(2)
        };
        pending.sort_unstable_by_key(|(key, _)| std::cmp::Reverse(distance(key)));
    }

    let mut budget = budget.expect("budgeted drain requires the existing UploadBudget");
    let started = Instant::now();
    let mut uploaded = false;
    while let Some((_, mesh)) = pending.last() {
        // Keep the upstream automatic desktop burst's 2 ms continuation slice.
        if !budgeted && uploaded && started.elapsed() >= Duration::from_millis(2) {
            break;
        }
        let bytes = size_bytes(mesh);
        if !budget.allows(bytes, started.elapsed()) {
            break;
        }
        let (key, mesh) = pending.pop().expect("checked above");
        if let Err(error) = upload(key, &mesh) {
            pending.push((key, mesh));
            return DrainOutcome { free, error: Some(error) };
        }
        uploaded = true;
        budget.record(bytes);
        free.push((key, mesh));
    }
    DrainOutcome { free, error: None }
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
        assert!(result.free.contains(&(key, 1)));
        assert!(result.free.contains(&(key, 2)));
        assert!(!pending.iter().any(|(pending_key, _)| *pending_key == key));
    }

    #[test]
    fn unloaded_pending_and_fresh_meshes_are_freed_without_upload() {
        let mut pending = vec![((7, 0, 0), 7_u8)];
        let mut uploaded = Vec::new();
        let result = drain(&mut pending, vec![((8, 0, 0), 8_u8), ((2, 0, 0), 2_u8)],
            (0, 0), true, false, Some(&mut unlimited()), |key| key.0 != 7 && key.0 != 8,
            |_| 1, |key, _| { uploaded.push(key.0); Ok::<_, ()>(()) });
        assert!(result.free.contains(&((7, 0, 0), 7)));
        assert!(result.free.contains(&((8, 0, 0), 8)));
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
