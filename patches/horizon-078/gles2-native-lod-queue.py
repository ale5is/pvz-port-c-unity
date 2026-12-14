#!/usr/bin/env python3
"""Add a bounded, generation-aware GLES2 LOD queue on the EGL owner thread."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
egl = root / "crates/horizon-client/src/android/gles2_egl.rs"
for path in (api, egl):
    if not path.is_file():
        raise SystemExit("Missing source for bounded native LOD queue: " + str(path))

api_text = api.read_text(encoding="utf-8")
egl_text = egl.read_text(encoding="utf-8")


def replace_runtime_method(source, start_marker, end_marker, old, new, label):
    start = source.find(start_marker)
    end = source.find(end_marker, start)
    if start < 0 or end < 0:
        raise SystemExit("Could not isolate Runtime method for " + label)
    method = source[start:end]
    if old in method:
        if method.count(old) != 1:
            raise SystemExit("Expected one revision commit point for " + label)
        method = method.replace(old, new, 1)
    elif new not in method:
        raise SystemExit("Could not find detail revision commit point for " + label)
    return source[:start] + method + source[end:]


trait_old = """pub trait NativeLodStreamBackend<Mesh> {
    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &Mesh,
    ) -> Result<(), RenderBackendError>;

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), RenderBackendError>;
}
"""
trait_new = """pub trait NativeLodStreamBackend<Mesh> {
    /// Whether this backend preserves the WGPU cutout-column residency policy.
    /// Native GLES2 currently returns false until that policy is migrated.
    fn supports_cutout_columns(&self) -> bool { false }

    /// Update the set of full-detail columns that far meshes must leave uncovered.
    /// The default refuses non-empty cutout data instead of silently dropping it.
    fn set_native_cutout_columns(
        &mut self,
        _generation: WindowGeneration,
        columns: Option<Vec<(i32, i32)>>,
    ) -> Result<(), RenderBackendError> {
        if columns.is_some() && !self.supports_cutout_columns() {
            return Err(RenderBackendError::new(
                "Native LOD backend does not support cutout-column residency",
            ));
        }
        Ok(())
    }

    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &Mesh,
    ) -> Result<(), RenderBackendError>;

    fn queue_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: Mesh,
    ) -> Result<(), (RenderBackendError, Mesh)>;

    fn queue_native_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn upload_queued_native_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<(), RenderBackendError>;

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), RenderBackendError>;
}
"""
if trait_old in api_text:
    api_text = api_text.replace(trait_old, trait_new, 1)
elif all(x in api_text for x in ("fn queue_native_lod(", "fn queue_native_lod_removal(", "fn upload_queued_native_lods(")):
    pass
else:
    raise SystemExit("Native LOD trait has an unexpected shape; refusing to rewrite it")

field_anchor = "    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,\n"
fields = field_anchor + """    /// Pending far meshes are bounded independently of resident recovery data.
    pending_lods: std::collections::VecDeque<PendingLodOperation>,
    pending_lod_bytes: usize,
"""
if "pending_lods: std::collections::VecDeque<PendingLodOperation>" not in egl_text:
    if egl_text.count(field_anchor) != 1:
        raise SystemExit("Could not uniquely locate Runtime LOD fields")
    egl_text = egl_text.replace(field_anchor, fields, 1)

init_anchor = "            retiring_lods: std::collections::HashMap::new(),\n"
init = init_anchor + "            pending_lods: std::collections::VecDeque::new(), pending_lod_bytes: 0,\n"
if "pending_lods: std::collections::VecDeque::new()" not in egl_text:
    if egl_text.count(init_anchor) != 1:
        raise SystemExit("Could not uniquely locate Runtime LOD initialization")
    egl_text = egl_text.replace(init_anchor, init, 1)

enum_anchor = "pub(crate) struct Runtime {\n"
enum_source = """const MAX_PENDING_LOD_OPERATIONS: usize = 24;
const MAX_PENDING_LOD_BYTES: usize = 8 * 1024 * 1024;

enum PendingLodOperation {
    Upload {
        generation: WindowGeneration,
        detail_revision: u64,
        key: [i32; 3],
        mesh: horizon_client::mesher::SectionMesh,
        bytes: usize,
    },
    Remove {
        generation: WindowGeneration,
        key: [i32; 3],
    },
}

"""
if "enum PendingLodOperation" not in egl_text:
    if egl_text.count(enum_anchor) != 1:
        raise SystemExit("Could not uniquely locate Runtime declaration for queue types")
    egl_text = egl_text.replace(enum_anchor, enum_source + enum_anchor, 1)

method_anchor = "    pub(crate) fn window_generation(&self) -> WindowGeneration {\n"
methods = r'''    fn pending_lod_mesh_bytes(mesh: &horizon_client::mesher::SectionMesh) -> Result<usize, String> {
        mesh.solid.capacity().checked_add(mesh.translucent.capacity())
            .and_then(|count| count.checked_mul(std::mem::size_of::<horizon_client::mesher::TerrainVertex>()))
            .ok_or_else(|| "Pending GLES2 LOD mesh size overflow".to_owned())
    }

    fn pending_lod_queue_accounting(&self) -> Result<usize, String> {
        if self.pending_lods.len() > MAX_PENDING_LOD_OPERATIONS {
            return Err("Pending GLES2 LOD operation count exceeds its hard limit".to_owned());
        }
        let measured = self.pending_lods.iter().try_fold(0usize, |total, operation| {
            let actual_bytes = match operation {
                PendingLodOperation::Upload { mesh, bytes, .. } => {
                    let actual = Self::pending_lod_mesh_bytes(mesh)?;
                    if actual != *bytes {
                        return Err(format!(
                            "Pending GLES2 LOD mesh capacity changed while queued: recorded={} actual={}",
                            bytes, actual
                        ));
                    }
                    actual
                }
                PendingLodOperation::Remove { .. } => 0,
            };
            total.checked_add(actual_bytes)
                .ok_or_else(|| "Pending GLES2 LOD queue byte accounting overflow".to_owned())
        })?;
        if measured != self.pending_lod_bytes {
            return Err(format!(
                "Pending GLES2 LOD queue accounting mismatch: tracked={} measured={}",
                self.pending_lod_bytes, measured
            ));
        }
        if measured > MAX_PENDING_LOD_BYTES {
            return Err("Pending GLES2 LOD queue exceeds its hard byte limit".to_owned());
        }
        Ok(measured)
    }

    pub(crate) fn queue_lod_mesh(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: [i32; 3],
        mesh: horizon_client::mesher::SectionMesh,
    ) -> Result<(), (String, horizon_client::mesher::SectionMesh)> {
        // All fallible checks run before the queue is mutated. On rejection,
        // return ownership of the CPU mesh so Game can retain/retry it.
        let preflight = (|| -> Result<(usize, usize, usize), String> {
            self.ensure_window_generation(generation)?;
            if expected_detail_revision != self.detail_revision {
                return Err(format!(
                    "Rejecting stale GLES2 far mesh from detail revision {}; active revision is {}",
                    expected_detail_revision, self.detail_revision,
                ));
            }
            let queued_bytes = self.pending_lod_queue_accounting()?;
            let bytes = Self::pending_lod_mesh_bytes(&mesh)?;
            if bytes > MAX_PENDING_LOD_BYTES {
                return Err("GLES2 LOD mesh exceeds the pending upload budget".to_owned());
            }
            let replaced_bytes = self.pending_lods.iter().filter_map(|operation| match operation {
                PendingLodOperation::Upload { key: queued_key, bytes, .. } if *queued_key == key => Some(*bytes),
                _ => None,
            }).try_fold(0usize, |total, value| total.checked_add(value))
                .ok_or_else(|| "Pending GLES2 LOD replacement accounting overflow".to_owned())?;
            let replaced_count = self.pending_lods.iter().filter(|operation| match operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            }).count();
            let next_count = self.pending_lods.len().checked_sub(replaced_count)
                .and_then(|remaining| remaining.checked_add(1))
                .ok_or_else(|| "Pending GLES2 LOD operation count overflow/underflow".to_owned())?;
            let next_bytes = queued_bytes.checked_sub(replaced_bytes)
                .and_then(|used| used.checked_add(bytes))
                .ok_or_else(|| "Pending GLES2 LOD queue accounting overflow".to_owned())?;
            if next_count > MAX_PENDING_LOD_OPERATIONS || next_bytes > MAX_PENDING_LOD_BYTES {
                return Err("Pending GLES2 LOD queue is full; previous residency was preserved".to_owned());
            }
            Ok((bytes, next_count, next_bytes))
        })();
        let (bytes, next_count, next_bytes) = match preflight {
            Ok(values) => values,
            Err(error) => return Err((error, mesh)),
        };
        let mut retained = std::collections::VecDeque::with_capacity(next_count);
        while let Some(operation) = self.pending_lods.pop_front() {
            let same_key = match &operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            };
            if !same_key {
                retained.push_back(operation);
            }
        }
        self.pending_lods = retained;
        self.pending_lods.push_back(PendingLodOperation::Upload {
            generation, detail_revision: expected_detail_revision, key, mesh, bytes,
        });
        self.pending_lod_bytes = next_bytes;
        Ok(())
    }

    pub(crate) fn queue_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: [i32; 3],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        let queued_bytes = self.pending_lod_queue_accounting()?;
        let replaced_bytes = self.pending_lods.iter().filter_map(|operation| match operation {
            PendingLodOperation::Upload { key: queued_key, bytes, .. } if *queued_key == key => Some(*bytes),
            _ => None,
        }).try_fold(0usize, |total, value| total.checked_add(value))
            .ok_or_else(|| "Pending GLES2 LOD removal accounting overflow".to_owned())?;
        let replaced_count = self.pending_lods.iter().filter(|operation| match operation {
            PendingLodOperation::Upload { key: queued_key, .. }
            | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
        }).count();
        let next_count = self.pending_lods.len().checked_sub(replaced_count)
                .and_then(|remaining| remaining.checked_add(1))
                .ok_or_else(|| "Pending GLES2 LOD operation count overflow/underflow".to_owned())?;
        let next_bytes = queued_bytes.checked_sub(replaced_bytes)
            .ok_or_else(|| "Pending GLES2 LOD removal accounting underflow".to_owned())?;
        if next_count > MAX_PENDING_LOD_OPERATIONS {
            return Err("Pending GLES2 LOD queue is full; removal was not silently discarded".to_owned());
        }
        let mut retained = std::collections::VecDeque::with_capacity(next_count);
        while let Some(operation) = self.pending_lods.pop_front() {
            let same_key = match &operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            };
            if !same_key {
                retained.push_back(operation);
            }
        }
        self.pending_lods = retained;
        self.pending_lod_bytes = next_bytes;
        self.pending_lods.push_back(PendingLodOperation::Remove { generation, key });
        Ok(())
    }

    pub(crate) fn upload_queued_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<usize, String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.pending_lod_queue_accounting()?;
        let started = Instant::now();
        let mut completed = 0usize;
        while !self.pending_lods.is_empty()
            && (completed == 0 || started.elapsed() < budget)
        {
            // Validate accounting while the operation is still in the queue,
            // before popping it or issuing any GPU work.
            let next_pending_bytes = match self.pending_lods.front().expect("queue checked non-empty") {
                PendingLodOperation::Upload { bytes, .. } => self.pending_lod_bytes.checked_sub(*bytes)
                    .ok_or_else(|| "Pending GLES2 LOD queue byte accounting underflow before upload".to_owned())?,
                PendingLodOperation::Remove { .. } => self.pending_lod_bytes,
            };
            let operation = self.pending_lods.pop_front().expect("queue checked non-empty");
            let result = match &operation {
                PendingLodOperation::Upload {
                    generation: queued_generation, detail_revision, key, mesh, ..
                } => {
                    if *detail_revision != self.detail_revision {
                        Ok(())
                    } else {
                        self.ensure_window_generation(*queued_generation)
                            .and_then(|_| self.upload_lod_mesh(
                                *queued_generation, *detail_revision, *key, mesh,
                            ))
                    }
                }
                PendingLodOperation::Remove { generation: queued_generation, key } => {
                    self.ensure_window_generation(*queued_generation)
                        .and_then(|_| self.remove_lod(*queued_generation, *key))
                }
            };
            if let Err(error) = result {
                self.pending_lods.push_front(operation);
                return Err(error);
            }
            self.pending_lod_bytes = next_pending_bytes;
            completed += 1;
        }
        Ok(completed)
    }

'''
resume_anchor = """        let generation = self.egl.resume(window)?;
        self.advance_window_generation()?;
        self.surface_attached = true;
"""
resume_replacement = """        let generation = self.egl.resume(window)?;
        self.advance_window_generation()?;
        // Queued operations belong to the previous window generation. Game
        // must resubmit them after resume; never let stale work block the queue.
        self.pending_lods.clear();
        self.pending_lod_bytes = 0;
        self.surface_attached = true;
"""
if resume_anchor in egl_text:
    egl_text = egl_text.replace(resume_anchor, resume_replacement, 1)
elif "Queued operations belong to the previous window generation." not in egl_text:
    raise SystemExit("Could not invalidate pending LOD work when EGL window generation advances")

if "pub(crate) fn queue_lod_mesh(" not in egl_text:
    if egl_text.count(method_anchor) != 1:
        raise SystemExit("Could not uniquely locate Runtime method insertion point")
    egl_text = egl_text.replace(method_anchor, methods + method_anchor, 1)
elif "let next_bytes = queued_bytes.checked_sub(replaced_bytes)" not in egl_text:
    # An older queue helper may already exist in the pinned Runtime. Replace
    # that whole pre-generation block rather than treating its presence as a
    # completed migration or appending duplicate methods.
    method_start = egl_text.find("    fn pending_lod_mesh_bytes(")
    if method_start < 0:
        method_start = egl_text.find("    pub(crate) fn queue_lod_mesh(")
    method_end = egl_text.find(method_anchor, method_start)
    if method_start < 0 or method_end < 0 or egl_text.count(method_anchor) != 1:
        raise SystemExit("Could not isolate an older Runtime LOD queue for replacement")
    egl_text = egl_text[:method_start] + methods + egl_text[method_end:]

impl_anchor = "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {"
native_lod_impl = r'''impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {
    fn supports_cutout_columns(&self) -> bool { false }

    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &horizon_client::mesher::SectionMesh,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn queue_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: horizon_client::mesher::SectionMesh,
    ) -> Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)> {
        self.queue_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)
            .map_err(|(error, mesh)| (horizon_render_api::RenderBackendError::new(error), mesh))
    }

    fn queue_native_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.queue_lod_removal(generation, [key.0, key.1, key.2])
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn upload_queued_native_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_queued_lods(generation, budget)
            .map(|_| ())
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.remove_lod(generation, [key.0, key.1, key.2])
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.clear_lods(generation).map_err(horizon_render_api::RenderBackendError::new)
    }
}
'''
if impl_anchor not in egl_text:
    egl_text += "\n" + native_lod_impl + "\n"
else:
    impl_start = egl_text.find(impl_anchor)
    impl_end = egl_text.find("\n}\n", impl_start)
    if impl_end < 0:
        raise SystemExit("Could not isolate existing Runtime NativeLodStreamBackend implementation")
    existing_impl = egl_text[impl_start:impl_end + 3]
    required_methods = ("fn queue_native_lod(", "fn queue_native_lod_removal(",
                        "fn upload_queued_native_lods(", "fn clear_native_lods(")
    if not all(marker in existing_impl for marker in required_methods):
        legacy_methods = ("fn upload_native_lod(", "fn remove_native_lod(", "fn clear_native_lods(")
        if not all(marker in existing_impl for marker in legacy_methods):
            raise SystemExit("Existing Runtime NativeLodStreamBackend implementation has an unknown shape")
        egl_text = egl_text[:impl_start] + native_lod_impl + egl_text[impl_end + 3:]

coverage_anchor = """        if coverage_changed {
            let retained_section_bytes = self.cached_sections.values()
"""
coverage_replacement = """        if coverage_changed {
            // All queued LOD work was produced for the previous detail layout.
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
            let retained_section_bytes = self.cached_sections.values()
"""
if coverage_anchor in egl_text:
    egl_text = egl_text.replace(coverage_anchor, coverage_replacement, 1)
elif "All queued LOD work was produced for the previous detail layout." not in egl_text:
    raise SystemExit("Could not invalidate queued LOD work on detail-layout changes")

for start_marker, end_marker, label in (
    ("    fn set_detail_section(", "    fn ensure_window_generation(", "section coverage changes"),
    ("    pub(crate) fn remove_column(", "    pub(crate) fn clear_sections(", "column eviction"),
    ("    pub(crate) fn clear_sections(", "    pub(crate) fn draw_sections(", "section cache clearing"),
):
    egl_text = replace_runtime_method(
        egl_text,
        start_marker,
        end_marker,
        "        self.detail_revision = next_revision;",
        """        if next_revision != self.detail_revision {
            // A coverage transition makes all queued far meshes obsolete.
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
        }
        self.detail_revision = next_revision;""",
        label,
    )

clear_old = """        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| self.clear_lods(generation))
"""
clear_new = """        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| self.clear_lods(generation))
            .map(|_| {
                self.pending_lods.clear();
                self.pending_lod_bytes = 0;
            })
"""
if clear_old in egl_text:
    egl_text = egl_text.replace(clear_old, clear_new, 1)
elif "self.pending_lods.clear();" not in egl_text:
    raise SystemExit("Could not add pending-queue cleanup to clear_native_lods")

for marker in (
    "const MAX_PENDING_LOD_OPERATIONS: usize = 24;",
    "const MAX_PENDING_LOD_BYTES: usize = 8 * 1024 * 1024;",
    "pub(crate) fn queue_lod_mesh(",
    "Result<(), (String, horizon_client::mesher::SectionMesh)>",
    "Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)>",
    "Err(error) => return Err((error, mesh)),",
    "pub(crate) fn queue_lod_removal(",
    "pub(crate) fn upload_queued_lods(",
    "self.pending_lods.push_front(operation);",
    "let next_count = self.pending_lods.len().checked_sub(replaced_count)",
    "VecDeque::with_capacity(next_count)",
    "let next_bytes = queued_bytes.checked_sub(replaced_bytes)",
    "Queued operations belong to the previous window generation.",
):
    if marker not in egl_text:
        raise SystemExit("Bounded LOD queue is missing required behavior: " + marker)

for marker in (
    impl_anchor,
    "fn supports_cutout_columns(&self) -> bool { false }",
    "fn upload_native_lod(",
    "fn queue_native_lod(",
    "fn queue_native_lod_removal(",
    "fn upload_queued_native_lods(",
    "fn remove_native_lod(",
    "fn clear_native_lods(",
):
    if marker not in egl_text[egl_text.find(impl_anchor):]:
        raise SystemExit("Runtime NativeLodStreamBackend adapter is missing: " + marker)

api.write_text(api_text, encoding="utf-8")
egl.write_text(egl_text, encoding="utf-8")
print("Installed bounded GLES2 LOD queue: 24 operations, 8 MiB pending CPU meshes, replacement/removal ordering, generation checks, retry-on-failure and event-thread time budget.")
