#!/usr/bin/env python3
"""Verify terrain streaming has a GPU-independent backend contract."""
import re
import sys
from pathlib import Path
if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_terrain_backend.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
api_manifest = root / "crates/horizon-render-api/Cargo.toml"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
game = root / "crates/horizon-client/src/game.rs"
manifest = root / "crates/horizon-client/Cargo.toml"
egl = root / "crates/horizon-client/src/android/gles2_egl.rs"
if not all(path.is_file() for path in (api, api_manifest, gfx, game, manifest, egl)):
    raise SystemExit("FAIL: renderer API, wgpu implementation, Game or manifest is missing")
a = api.read_text(encoding="utf-8")
api_deps = api_manifest.read_text(encoding="utf-8")
g = gfx.read_text(encoding="utf-8")
m = game.read_text(encoding="utf-8")
d = manifest.read_text(encoding="utf-8")
e = egl.read_text(encoding="utf-8")
for marker in (
    "pub type SectionKey = (i32, i32, i32);",
    "pub trait TerrainStreamBackend<Mesh>",
    "fn upload_section(&mut self, key: SectionKey, mesh: &Mesh);",
    "fn evict_columns(&mut self, columns: &[(i32, i32)]);",
    "fn section_lod_revision(&self) -> u64;",
    "fn update_occlusion(&mut self, camera: [f64; 3], distance: f32);",
):
    if marker not in a:
        raise SystemExit(f"FAIL: neutral terrain API missing {marker}")
if any(token in a for token in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint", "DVec3")):
    raise SystemExit("FAIL: neutral terrain API leaks a GPU/window/math implementation type")
if 'horizon-render-types = { path = "../horizon-render-types" }' not in api_deps:
    raise SystemExit("FAIL: neutral renderer API must depend on the shared GPU-independent render-types crate")
impl_marker = "impl horizon_render_api::TerrainStreamBackend<SectionMesh> for Renderer {"
if g.count(impl_marker) != 1:
    raise SystemExit("FAIL: wgpu Renderer must implement TerrainStreamBackend exactly once")
for marker in (
    "Renderer::upload(self, key, mesh)",
    "Renderer::remove_columns(self, columns.iter().copied())",
    "Renderer::lod_detail_revision(self)",
    "Renderer::start_occlusion(self, DVec3::new(camera[0], camera[1], camera[2]), distance)",
):
    if marker not in g:
        raise SystemExit(f"FAIL: wgpu terrain adapter missing {marker}")
camera_scope = """        let (far_distance, far_reduced) = self.far_terrain_choice();
        // Terrain side selection only needs the latest resolved world-space camera.
        // Reuse Game's view state instead of recalculating collision-aware camera motion
        // in the streaming update path.
        let camera = glam::DVec3::from_array(self.view.position);
        if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {"""
if m.count(camera_scope) != 1:
    raise SystemExit("FAIL: resolved camera position must be declared in the terrain streaming upload scope")
for marker in (
    "stream_upload::drain(",
    "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)",
    "self.streaming.free(outcome.free);",
    "if let Some(error) = outcome.error",
    "self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)))",
    "GameRendererBackend::evict_columns(renderer, &pending_columns)",
    "self.pending_column_evictions.clear()", "self.pending_column_evictions.clear();\n",
    "GameRendererBackend::update_occlusion(",
    "camera.to_array()",
    "cave occlusion update deferred",
    "GameRendererBackend::section_lod_revision(renderer)",
):
    if marker not in m:
        raise SystemExit(f"FAIL: Game does not use terrain backend contract: {marker}")
    if m.count("stream_upload::drain(") != 1:
        raise SystemExit("FAIL: Game must submit terrain through the backend-neutral fallible upload drain exactly once")
    if "renderer.upload_section(key, &mesh, eye_in_section)" in m or "renderer.upload(" in m:
        raise SystemExit("FAIL: Game retains the pre-drain concrete terrain upload path")
if "self.pending_uploads.extend(uploads)" in m:
    raise SystemExit("FAIL: immediate terrain upload still requeues already-uploaded meshes")
retry_guard = """        if !self.flush_pending_column_evictions() {
            return;
        }
        let (far_distance, far_reduced) = self.far_terrain_choice();"""
if m.count(retry_guard) != 1:
    raise SystemExit("FAIL: deferred column evictions must retry before any new terrain upload")
eviction_start = m.find("self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)))")
eviction_success = m.find("self.pending_column_evictions.clear()", eviction_start)
if eviction_start < 0 or eviction_success < eviction_start:
    raise SystemExit("FAIL: unloaded columns must remain queued until backend eviction succeeds")
world_resets = re.findall(
    r"self\.pending_uploads\.clear\(\);\s*"
    r"(?:self\.deferred_upload_retries\.clear\(\);\s*)?"
    r"if let Some\(r\) = Self::game_backend_mut_from\(&mut self\.renderer, &mut self\.native_backend\) \{\s*"
    r"GameRendererBackend::clear_sections\(r, self\.world\.layout\(\)\)\s*"
    r"\.map_err\(\|error\| Box::new\(error\) as Box<dyn std::error::Error>\)\?;\s*"
    r"self\.pending_column_evictions\.clear\(\);\s*\}",
    m,
)
if len(world_resets) != 3:
    raise SystemExit("FAIL: deferred evictions must reset only after each fallible world/dimension section clear succeeds")
if 'horizon-render-api = { path = "../horizon-render-api" }' not in d:
    raise SystemExit("FAIL: horizon-client does not depend on the neutral renderer API")
for stale in ("renderer.upload(", "renderer.remove_columns(", "renderer.start_occlusion(", "renderer.update_occlusion(", "renderer.lod_detail_revision()"):
    if stale in m:
        raise SystemExit(f"FAIL: concrete Game terrain call remains: {stale}")
print("PASS: terrain residency operations have a GPU-independent contract.")
print("PASS: wgpu Renderer adapts upload, eviction, LOD revision and occlusion.")
print("PASS: Game streaming uses generation-safe wrappers and retains meshes when upload fails.")
