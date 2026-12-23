#!/usr/bin/env python3
"""Add a backend-neutral terrain residency contract and adapt the wgpu renderer."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
api_manifest = root / "crates/horizon-render-api/Cargo.toml"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
game = root / "crates/horizon-client/src/game.rs"
remote = root / "crates/horizon-client/src/game/remote.rs"
manifest = root / "crates/horizon-client/Cargo.toml"
for path in (api, api_manifest, gfx, game, remote, manifest):
    if not path.is_file():
        raise SystemExit(f"Missing expected source: {path}")
api_text = api.read_text(encoding="utf-8")
api_manifest_text = api_manifest.read_text(encoding="utf-8")
gfx_text = gfx.read_text(encoding="utf-8")
game_text = game.read_text(encoding="utf-8")
remote_text = remote.read_text(encoding="utf-8")
manifest_text = manifest.read_text(encoding="utf-8")

trait = """/// Stable section identity shared by the game streaming queue and render backends.
pub type SectionKey = (i32, i32, i32);

/// Terrain residency operations used by the streamed-world game loop.
///
/// The mesh is a backend-neutral CPU value supplied by the caller. Implementors
/// may upload it immediately or retain/convert it, but must preserve replacement
/// semantics for an already resident section. Column removals are slices so the
/// contract remains object-safe and does not expose a backend iterator type.
pub trait TerrainStreamBackend<Mesh> {
    fn upload_section(&mut self, key: SectionKey, mesh: &Mesh);
    fn evict_columns(&mut self, columns: &[(i32, i32)]);
    fn section_lod_revision(&self) -> u64;
    fn update_occlusion(&mut self, camera: [f64; 3], distance: f32);
}

"""
marker = "#[cfg(test)]\nmod tests {"
if "pub trait TerrainStreamBackend<Mesh>" not in api_text:
    if api_text.count(marker) != 1:
        raise SystemExit("Could not uniquely locate backend API test module")
    api_text = api_text.replace(marker, trait + marker, 1)
else:
    for required in ("pub type SectionKey", "fn upload_section(", "fn evict_columns(", "fn section_lod_revision(", "fn update_occlusion("):
        if required not in api_text:
            raise SystemExit(f"Existing terrain stream API is incomplete: {required}")

impl_marker = "impl horizon_render_api::TerrainStreamBackend<SectionMesh> for Renderer {"
if impl_marker not in gfx_text:
    implementation = """
impl horizon_render_api::TerrainStreamBackend<SectionMesh> for Renderer {
    fn upload_section(&mut self, key: horizon_render_api::SectionKey, mesh: &SectionMesh) {
        Renderer::upload(self, key, mesh);
    }

    fn evict_columns(&mut self, columns: &[(i32, i32)]) {
        Renderer::remove_columns(self, columns.iter().copied());
    }

    fn section_lod_revision(&self) -> u64 {
        Renderer::lod_detail_revision(self)
    }

    fn update_occlusion(&mut self, camera: [f64; 3], distance: f32) {
        Renderer::start_occlusion(self, DVec3::new(camera[0], camera[1], camera[2]), distance);
    }
}
"""
    gfx_text = gfx_text.rstrip() + "\n\n" + implementation
elif gfx_text.count(impl_marker) != 1:
    raise SystemExit("Duplicate TerrainStreamBackend implementation detected")

if any(token in api_text for token in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint", "DVec3")):
    raise SystemExit("Terrain stream API leaks a GPU, window, EGL or math-library type")

types_dependency = 'horizon-render-types = { path = "../horizon-render-types" }\n'
if types_dependency not in api_manifest_text:
    dependency_anchor = "[dependencies]\n"
    if api_manifest_text.count(dependency_anchor) != 1:
        raise SystemExit("Could not uniquely add horizon-render-types to the neutral API manifest")
    api_manifest_text = api_manifest_text.replace(dependency_anchor, dependency_anchor + types_dependency, 1)
for required in ("Renderer::upload(self, key, mesh)", "columns.iter().copied()", "Renderer::lod_detail_revision(self)", "DVec3::new(camera[0], camera[1], camera[2])"):
    if required not in gfx_text:
        raise SystemExit(f"wgpu terrain adapter is incomplete: {required}")

dependency = 'horizon-render-api = { path = "../horizon-render-api" }\n'
if dependency not in manifest_text:
    anchor = 'horizon-client-render = { path = "../horizon-client-render" }\n'
    if manifest_text.count(anchor) != 1:
        raise SystemExit("Could not uniquely add the neutral renderer API dependency to horizon-client")
    manifest_text = manifest_text.replace(anchor, anchor + dependency, 1)

import_anchor = "use android_bundled::{\n"
# No trait import is needed: the final GameRendererBackend object exposes the
# native stream wrapper methods after the Loading handoff patcher runs.

if "        let (far_distance, far_reduced) = self.far_terrain_choice();\\n        if let Some(renderer) = self.renderer.as_mut() {" in game_text:
    camera_anchor = "        let (far_distance, far_reduced) = self.far_terrain_choice();\n        if let Some(renderer) = self.renderer.as_mut() {"
    eviction_helper = """    /// Retry every queued column removal before accepting new streamed uploads.
        /// The queue is cleared only after the active backend confirms the eviction.
        fn flush_pending_column_evictions(&mut self) -> bool {
            if self.pending_column_evictions.is_empty() {
                return true;
            }
            let pending_columns: Vec<_> = self.pending_column_evictions.iter().copied().collect();
            let result = match self.renderer.as_mut() {
                Some(renderer) => GameRendererBackend::evict_columns(renderer, &pending_columns),
                None => return false,
            };
            if let Err(error) = result {
                log::warn!("Horizon: terrain column eviction retry deferred: {error}");
                return false;
            }
            self.pending_column_evictions.clear();
            true
        }

    """
    update_world_anchor = "    fn update_world(&mut self) {"
    if eviction_helper not in game_text:
        if game_text.count(update_world_anchor) != 1:
            raise SystemExit("Could not locate Game::update_world for the shared column eviction retry helper")
        game_text = game_text.replace(update_world_anchor, eviction_helper + update_world_anchor, 1)
    elif game_text.count(eviction_helper) != 1:
        raise SystemExit("Game column eviction retry helper is duplicated")
    camera_declaration = """        // Terrain side selection only needs the latest resolved world-space camera.
            // Reuse Game's view state instead of recalculating collision-aware camera motion
            // in the streaming update path.
            let camera = glam::DVec3::from_array(self.view.position);
    """
    camera_with_declaration = """        if !self.flush_pending_column_evictions() {
                return;
            }
            let (far_distance, far_reduced) = self.far_terrain_choice();
    """+camera_declaration+"""        if let Some(renderer) = self.renderer.as_mut() {"""
    if camera_with_declaration not in game_text:
        if game_text.count(camera_anchor) != 1:
            raise SystemExit("Could not locate Game streaming renderer boundary for camera-relative section uploads")
        game_text = game_text.replace(camera_anchor, camera_with_declaration, 1)
    elif game_text.count(camera_with_declaration) != 1:
        raise SystemExit("Game camera declaration is duplicated or outside its streaming scope")
    # Dimension/world transitions clear the native terrain residency wholesale.
    # Any queued per-column evictions from the previous world are then obsolete.
    pending_clear_old = """        self.pending_uploads.clear();
            if let Some(r) = self.renderer.as_mut() {
                r.clear_sections(self.world.layout());
            }"""
    pending_clear_new = """        self.pending_uploads.clear();
            if let Some(r) = self.renderer.as_mut() {
                r.clear_sections(self.world.layout());
                self.pending_column_evictions.clear();
            }"""
    pending_clear_old_count = game_text.count(pending_clear_old)
    pending_clear_new_count = game_text.count(pending_clear_new)
    if pending_clear_new_count == 0 and pending_clear_old_count == 3:
        game_text = game_text.replace(pending_clear_old, pending_clear_new)
    elif pending_clear_new_count != 3:
        raise SystemExit(
            "Expected three world/dimension clears to retire deferred column evictions only after renderer clear succeeds: "
            f"old={pending_clear_old_count}, new={pending_clear_new_count}"
        )

    burst_old = """horizon_client::spans::time("upload", || {
                        for (key, mesh) in &uploads {
                            renderer.upload(*key, mesh);
                        }
                    });
                    self.streaming.free(uploads);"""
    burst_new = """let upload_result = horizon_client::spans::time("upload", || {
                        let mut remaining_uploads = uploads.into_iter();
                        let mut uploaded = Vec::new();
                        while let Some((key, mesh)) = remaining_uploads.next() {
                            let eye_in_section = [
                                (camera.x - f64::from(key.0) * 16.0) as f32,
                                (camera.y - f64::from(key.1) * 16.0) as f32,
                                (camera.z - f64::from(key.2) * 16.0) as f32,
                            ];
                            if let Err(error) = renderer.upload_section(key, &mesh, eye_in_section) {
                                // Release only meshes accepted by the backend. Keep the
                                // failed mesh and untouched tail in their original order.
                                self.streaming.free(uploaded);
                                self.pending_uploads.push((key, mesh));
                                self.pending_uploads.extend(remaining_uploads);
                                return Err(error);
                            }
                            uploaded.push((key, mesh));
                        }
                        self.streaming.free(uploaded);
                        Ok::<(), horizon_render_api::RenderBackendError>(())
                    });
                    if let Err(error) = upload_result {
                        log::warn!("Horizon: terrain upload deferred after backend error: {error}");
                        return;
                    }"""
    if burst_old in game_text:
        game_text = game_text.replace(burst_old, burst_new, 1)
    elif burst_new not in game_text and "stream_upload::drain(" not in game_text:
        raise SystemExit("Could not adapt immediate Game terrain upload burst")

    pending_old = """                let upload_started = Instant::now();
                    let mut uploaded = false;
                    horizon_client::spans::time("upload", || {
                        while let Some((_, mesh)) = pending.last() {"""
    pending_new = """                let upload_started = Instant::now();
                    let mut uploaded = false;
                    let mut upload_error = None;
                    horizon_client::spans::time("upload", || {
                        while let Some((_, mesh)) = pending.last() {"""
    if pending_old in game_text:
        game_text = game_text.replace(pending_old, pending_new, 1)
    elif pending_new not in game_text:
        if "stream_upload::drain(" not in game_text:
            raise SystemExit("Could not locate Game pending terrain upload loop")

    pending_upload_old = """                        let (key, mesh) = pending.pop().expect("checked above");
                            renderer.upload(key, &mesh);
                            uploaded = true;"""
    pending_upload_new = """                        let (key, mesh) = pending.pop().expect("checked above");
                            let eye_in_section = [
                                (camera.x - f64::from(key.0) * 16.0) as f32,
                                (camera.y - f64::from(key.1) * 16.0) as f32,
                                (camera.z - f64::from(key.2) * 16.0) as f32,
                            ];
                            if let Err(error) = renderer.upload_section(key, &mesh, eye_in_section) {
                                pending.push((key, mesh));
                                upload_error = Some(error);
                                break;
                            }
                            uploaded = true;"""
    if pending_upload_old in game_text:
        game_text = game_text.replace(pending_upload_old, pending_upload_new, 1)
    elif pending_upload_new not in game_text:
        if "stream_upload::drain(" not in game_text:
            raise SystemExit("Could not adapt budgeted Game terrain upload")

    spent_old = """                });
                    self.streaming.free(spent);
                }
                renderer.remove_columns(unloaded.iter().map(|c| (c.x, c.z)));"""
    spent_new = """                });
                    self.streaming.free(spent);
                    if let Some(error) = upload_error {
                        log::warn!("Horizon: budgeted terrain upload deferred after backend error: {error}");
                    }
                }
                self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)));
                if !self.pending_column_evictions.is_empty() {
                    let pending_columns: Vec<_> =
                        self.pending_column_evictions.iter().copied().collect();
                    if let Err(error) = GameRendererBackend::evict_columns(renderer, &pending_columns) {
                        log::warn!("Horizon: terrain column eviction deferred after backend error: {error}");
                    } else {
                        self.pending_column_evictions.clear();
                    }
                }"""
    if spent_old in game_text:
        game_text = game_text.replace(spent_old, spent_new, 1)
    elif spent_new not in game_text:
        if "stream_upload::drain(" not in game_text:
            raise SystemExit("Could not adapt Game terrain eviction/error handling")

    occlusion_old = """horizon_client::spans::time("occlusion", || {
                    renderer.start_occlusion(camera, (self.streaming.radius * 16) as f32)
                });"""
    occlusion_new = """horizon_client::spans::time("occlusion", || {
                    renderer.update_occlusion([camera.x, camera.y, camera.z], (self.streaming.radius * 16) as f32)
                })?;"""
    if occlusion_old in game_text:
        game_text = game_text.replace(occlusion_old, occlusion_new, 1)
    elif occlusion_new not in game_text:
        raise SystemExit("Could not adapt Game occlusion call to native backend")

    revision_old = "renderer.lod_detail_revision()"
    revision_new = "renderer.section_lod_revision()"
    if revision_old in game_text:
        game_text = game_text.replace(revision_old, revision_new, 1)
    elif revision_new not in game_text:
        raise SystemExit("Could not adapt Game detail revision query")

    remote_drop_old = """        if let Some(renderer) = self.renderer.as_mut() {
                renderer.remove_columns(gone.iter().copied());
            }
    """
    remote_drop_new = """        self.pending_column_evictions.extend(gone.iter().copied());
            let _ = self.flush_pending_column_evictions();
    """
    if remote_drop_old in remote_text:
        remote_text = remote_text.replace(remote_drop_old, remote_drop_new, 1)
    elif remote_drop_new not in remote_text:
        raise SystemExit("Could not route out-of-range remote chunk eviction through the retryable backend contract")

    remote_forget_old = """                if let Some(renderer) = self.renderer.as_mut() {
                        renderer.remove_columns([(x, z)]);
                    }
    """
    remote_forget_new = """                self.pending_column_evictions.insert((x, z));
                    let _ = self.flush_pending_column_evictions();
    """
    if remote_forget_old in remote_text:
        remote_text = remote_text.replace(remote_forget_old, remote_forget_new, 1)
    elif remote_forget_new not in remote_text:
        raise SystemExit("Could not route ForgetLevelChunk eviction through the retryable backend contract")

    for stale in ("renderer.upload(", "renderer.remove_columns(", "renderer.start_occlusion(", "renderer.lod_detail_revision()"):
        if stale in game_text:
            raise SystemExit(f"Game still calls concrete terrain API: {stale}")
    if "renderer.remove_columns(" in remote_text:
        raise SystemExit("Remote chunk handlers still call the concrete WGPU remove_columns API")

else:
    # Install the neutral API early; Game/remote callsites are generated by
    # the later Game object, LOD and upload-drain patchers.
    print("Game terrain residency callsites deferred until Game/LOD/upload backend is installed")

api.write_text(api_text, encoding="utf-8")
api_manifest.write_text(api_manifest_text, encoding="utf-8")
gfx.write_text(gfx_text, encoding="utf-8")
game.write_text(game_text, encoding="utf-8")
remote.write_text(remote_text, encoding="utf-8")
manifest.write_text(manifest_text, encoding="utf-8")
print("Installed the neutral terrain contract, wgpu adapter and Game-side trait call sites.")
