#!/usr/bin/env python3
"""Extract Game's section upload queue policy into a fallible CPU-only helper."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
module = root / "crates/horizon-client/src/game/stream_upload.rs"
if not game.is_file() or not game.parent.joinpath("game").is_dir():
    raise SystemExit(f"Missing expected Game source/module directory under {root}")

game_text = game.read_text(encoding="utf-8")
remote = root / "crates/horizon-client/src/game/remote.rs"
packs = root / "crates/horizon-client/src/game/packs.rs"
dispense_fixture = root / "crates/horizon-client/src/game/dispense_fixture.rs"
sculk_fixture = root / "crates/horizon-client/src/game/sculk_fixture.rs"
if not all(path.is_file() for path in (remote, packs, dispense_fixture, sculk_fixture)):
    raise SystemExit("Missing Game child modules needed for deferred upload retry lifecycle")
remote_text = remote.read_text(encoding="utf-8")
packs_text = packs.read_text(encoding="utf-8")
dispense_fixture_text = dispense_fixture.read_text(encoding="utf-8")
sculk_fixture_text = sculk_fixture.read_text(encoding="utf-8")

deferred_field = "    /// Loaded section keys waiting for upload-queue capacity to recover.\n    deferred_upload_retries: Vec<stream_upload::SectionKey>,\n"
pending_field = "    pending_uploads: Vec<((i32, i32, i32), horizon_client::mesher::SectionMesh)>,\n"
if deferred_field not in game_text:
    if game_text.count(pending_field) != 1:
        raise SystemExit("Could not uniquely locate Game pending upload storage")
    game_text = game_text.replace(pending_field, pending_field + deferred_field, 1)
elif game_text.count(deferred_field) != 1:
    raise SystemExit("Duplicate deferred upload retry storage")
if "deferred_upload_retries: Vec::new()," not in game_text:
    if game_text.count("            pending_uploads: Vec::new(),") != 1:
        raise SystemExit("Could not initialize deferred upload retry storage")
    game_text = game_text.replace(
        "            pending_uploads: Vec::new(),",
        "            pending_uploads: Vec::new(),\n            deferred_upload_retries: Vec::new(),",
        1,
    )

retry_before_update = '''        // Retry deferred sections only after the previous upload queue has fully drained.
        // This prevents a saturated queue from scheduling the same expensive mesh every frame.
        if !self.deferred_upload_retries.is_empty() {
            let pending_empty = self.pending_uploads.is_empty();
            let chunks = &self.world.chunks;
            let dirty = &mut self.world.dirty_sections;
            stream_upload::retry_deferred(
                &mut self.deferred_upload_retries,
                pending_empty,
                |key| chunks.contains_key(&(key.0, key.2)),
                |key| { dirty.insert(key); },
            );
        }
'''
update_anchor = '        let (uploads, unloaded) =\n            horizon_client::spans::time("streaming", || self.streaming.update(&mut self.world));\n'
if retry_before_update not in game_text:
    if game_text.count(update_anchor) != 1:
        raise SystemExit("Could not locate Streaming::update for idle-only deferred retries")
    game_text = game_text.replace(update_anchor, retry_before_update + update_anchor, 1)

retry_capture = '''            for key in outcome.retry {
                let chunks = &self.world.chunks;
                let overflow = stream_upload::defer_retries(
                    &mut self.deferred_upload_retries,
                    [key],
                    |key| chunks.contains_key(&(key.0, key.2)),
                );
                if overflow != 0 {
                    log::warn!("Horizon: deferred section upload retry list reached its 4096-key cap; dropping retry for {key:?}");
                }
            }
            for key in outcome.oversized {
                log::error!("Horizon: section {key:?} mesh exceeds the 16 MiB source upload cap (32 MiB source+staging peak); automatic retry disabled");
            }
'''
def ensure_deferred_retry_clear(source: str) -> str:
    lines = source.splitlines(keepends=True)
    result = []
    for index, line in enumerate(lines):
        result.append(line)
        if line.strip() == "self.pending_uploads.clear();":
            next_line = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if next_line != "self.deferred_upload_retries.clear();":
                indent = line[:len(line) - len(line.lstrip())]
                result.append(indent + "self.deferred_upload_retries.clear();\n")
    return "".join(result)

for label, source in (("Game", game_text), ("Game remote module", remote_text), ("Game packs module", packs_text)):
    source = ensure_deferred_retry_clear(source)
    if source.count("self.deferred_upload_retries.clear();") < source.count("self.pending_uploads.clear();"):
        raise SystemExit(f"{label} has a pending upload clear without deferred retry cleanup")
    if label == "Game":
        game_text = source
    elif label == "Game remote module":
        remote_text = source
    else:
        packs_text = source

def ensure_retry_clear_after_fixture_world_reset(source: str) -> str:
    lines = source.splitlines(keepends=True)
    result = []
    for index, line in enumerate(lines):
        result.append(line)
        if line.strip().startswith("self.world = World::new("):
            next_line = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if next_line != "self.deferred_upload_retries.clear();":
                indent = line[:len(line) - len(line.lstrip())]
                result.append(indent + "self.deferred_upload_retries.clear();\n")
    return "".join(result)

dispense_fixture_text = ensure_retry_clear_after_fixture_world_reset(dispense_fixture_text)
sculk_fixture_text = ensure_retry_clear_after_fixture_world_reset(sculk_fixture_text)
wait_trait = "    /// Previous renderer wait used by the existing mobile upload budget.\n    /// Native backends default to zero because they have no WGPU queue wait.\n    fn upload_wait(&self) -> Duration { Duration::ZERO }\n"
wait_trait_anchor = "    fn configure_hud(&mut self, atlas: &HudAtlas);\n"
if wait_trait not in game_text:
    if game_text.count(wait_trait_anchor) != 1:
        raise SystemExit("Expected GameRendererBackend from renderer-game-object.py before upload drain")
    game_text = game_text.replace(wait_trait_anchor, wait_trait_anchor + wait_trait, 1)
elif game_text.count(wait_trait) != 1:
    raise SystemExit("Duplicate GameRendererBackend upload-wait contract")

wait_impl = "    fn upload_wait(&self) -> Duration {\n        self.last_wait\n    }\n"
wait_impl_anchor = """    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }
}"""
if wait_impl not in game_text:
    if game_text.count(wait_impl_anchor) != 1:
        raise SystemExit("Expected the WGPU GameRendererBackend adapter from renderer-game-object.py")
    game_text = game_text.replace(
        wait_impl_anchor,
        wait_impl_anchor[:-1] + "\n\n" + wait_impl + "}",
        1,
    )
elif game_text.count(wait_impl) != 1:
    raise SystemExit("Duplicate WGPU GameRendererBackend upload-wait adapter")

module_template = Path(__file__).resolve().parent / "game/stream_upload.rs"
if not module_template.is_file():
    raise SystemExit(f"Missing backend-neutral upload helper template: {module_template}")
module_text = module_template.read_text(encoding="utf-8")

module_marker = "mod game_tests;"
module_decl = "mod stream_upload;\n"
if module_decl not in game_text:
    if game_text.count(module_marker) != 1:
        raise SystemExit("Could not uniquely locate Game submodule declarations")
    game_text = game_text.replace(module_marker, module_decl + module_marker, 1)
elif game_text.count(module_decl) != 1:
    raise SystemExit("Duplicate stream_upload module declaration")

old_start = "            let g = &self.settings.horizon;\n            let mobile_uploads ="
old_end = "            self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)));"
start = game_text.find(old_start)
end = game_text.find(old_end, start)
if start >= 0 and end >= 0:
    replacement = '''            let g = &self.settings.horizon;
            let mobile_uploads =
                cfg!(target_os = "android") && self.options.execution_role.is_client();
            let budgeted = g.chunk_updates > 0 || g.upload_budget_kib > 0 || mobile_uploads;
            let fast_path = !budgeted
                && self.pending_uploads.is_empty()
                && uploads.len() <= AUTO_UPLOADS_AT_ONCE;
            let mut budget = (!fast_path).then(|| {
                let frame_dt = Duration::from_secs_f32((self.frame_ticks / 20.0).max(0.0));
                let interactive = self.screen != Screen::Playing
                    || self.last_input.elapsed() < Duration::from_millis(120);
                horizon_client::gfx::upload_budget::UploadBudget::with_frame_state(
                    g.chunk_updates as usize,
                    u64::from(g.upload_budget_kib) * 1024,
                    mobile_uploads,
                    renderer.upload_wait(),
                    frame_dt,
                    interactive,
                )
            });
            let outcome = horizon_client::spans::time("upload", || {
                stream_upload::drain(
                    &mut self.pending_uploads,
                    uploads,
                    self.streaming.center,
                    budgeted,
                    fast_path,
                    budget.as_mut(),
                    |key| self.world.chunks.contains_key(&(key.0, key.2)),
                    |mesh| stream_upload::section_mesh_capacity_bytes(mesh),
                    |key, mesh| {
                        let eye_in_section = [
                            (camera.x - f64::from(key.0) * 16.0) as f32,
                            (camera.y - f64::from(key.1) * 16.0) as f32,
                            (camera.z - f64::from(key.2) * 16.0) as f32,
                        ];
                        renderer.upload_section(key, mesh, eye_in_section)
                    },
                )
            });
            #[cfg(target_os = "android")]
            {
                let dropped_reservation_bytes = stream_upload::section_mesh_dropped_capacity_bytes(
                    outcome.dropped_bytes,
                    outcome.dropped_count,
                ).expect("queue byte accounting includes one inline header per dropped mesh");
                self.streaming.release_mesh_results(dropped_reservation_bytes, outcome.dropped_count);
            }
            self.streaming.free(outcome.free);
            if let Some(error) = outcome.error {
                log::warn!("Horizon: terrain upload deferred after backend error: {error}");
            }
            if outcome.queue_full {
                log::warn!("Horizon: section upload queue reached its 512-key / 32 MiB source+staging memory cap; rejected meshes dropped and live keys deferred until the queue drains");
            }'''
    game_text = game_text[:start] + replacement + game_text[end:]
elif "stream_upload::drain(" not in game_text:
    raise SystemExit("Could not locate the terrain-adapted Game upload policy; run after renderer-terrain-api.py and renderer-lod-api.py")
else:
    old_queue_log = 'log::warn!("Horizon: section upload queue reached its 512-key / 32 MiB source+staging memory cap; rejected meshes returned to the streaming pool");'
    new_queue_log = 'log::warn!("Horizon: section upload queue reached its 512-key / 32 MiB source+staging memory cap; rejected meshes dropped and live keys deferred until the queue drains");'
    game_text = game_text.replace(old_queue_log, new_queue_log)
    old_size_accounting = """                    |mesh| ((mesh.solid.len() + mesh.translucent.len())
                        * std::mem::size_of::<horizon_client::mesher::TerrainVertex>()) as u64,
"""
    new_size_accounting = """                    |mesh| stream_upload::section_mesh_capacity_bytes(mesh),
"""
    if old_size_accounting in game_text:
        game_text = game_text.replace(old_size_accounting, new_size_accounting, 1)
    elif "stream_upload::section_mesh_capacity_bytes(mesh)" not in game_text:
        raise SystemExit("Existing Game upload drain has an unknown section mesh byte-accounting shape")
    queue_log = """            if let Some(error) = outcome.error {
                log::warn!("Horizon: terrain upload deferred after backend error: {error}");
            }
"""
    queue_log_new = queue_log + """            if outcome.queue_full {
                log::warn!("Horizon: section upload queue reached its 512-key / 32 MiB source+staging memory cap; rejected meshes dropped and live keys deferred until the queue drains");
            }
"""
    if "outcome.queue_full" not in game_text:
        if game_text.count(queue_log) != 1:
            raise SystemExit("Could not add the fail-closed section queue saturation warning")
        game_text = game_text.replace(queue_log, queue_log_new, 1)

if retry_capture not in game_text:
    queue_log_anchor = '''            if let Some(error) = outcome.error {
                log::warn!("Horizon: terrain upload deferred after backend error: {error}");
            }
'''
    if game_text.count(queue_log_anchor) != 1:
        raise SystemExit("Could not locate upload outcome handling for deferred retry capture")
    game_text = game_text.replace(queue_log_anchor, queue_log_anchor + retry_capture, 1)

if game_text.count("stream_upload::drain(") != 1:
    raise SystemExit("Game section upload helper call is missing or duplicated")
released_mesh_bytes = """            #[cfg(target_os = "android")]
            {
                let dropped_reservation_bytes = stream_upload::section_mesh_dropped_capacity_bytes(
                    outcome.dropped_bytes,
                    outcome.dropped_count,
                ).expect("queue byte accounting includes one inline header per dropped mesh");
                self.streaming.release_mesh_results(dropped_reservation_bytes, outcome.dropped_count);
            }
            self.streaming.free(outcome.free);
"""
if released_mesh_bytes not in game_text:
    if game_text.count("            self.streaming.free(outcome.free);\n") != 1:
        raise SystemExit("Game must release dropped producer bytes and recycle successful uploads through Streaming")
    game_text = game_text.replace(
        "            self.streaming.free(outcome.free);\n",
        released_mesh_bytes,
        1,
    )
if "let budget = (!fast_path).then(|| {" in game_text:
    game_text = game_text.replace("let budget = (!fast_path).then(|| {", "let mut budget = (!fast_path).then(|| {", 1)
elif "let mut budget = (!fast_path).then(|| {" not in game_text:
    raise SystemExit("Game upload drain has no recognized optional UploadBudget binding")
if module.exists():
    current = module.read_text(encoding="utf-8")
    if current != module_text:
        required_existing = (
            "pub(super) fn defer_retries(",
            "pub(super) fn retry_deferred(",
            "pub(super) fn section_mesh_capacity_bytes(",
            "pub(super) struct DrainOutcome",
            "pub(super) fn drain<Mesh, Error>(",
        )
        if any(marker not in current for marker in required_existing):
            raise SystemExit(f"Existing stream upload helper has an unknown API shape: {module}")
        # A known older helper is upgraded to the canonical bounded queue
        # implementation below; do not reject clean Horizon snapshots.

game.write_text(game_text, encoding="utf-8")
remote.write_text(remote_text, encoding="utf-8")
packs.write_text(packs_text, encoding="utf-8")
dispense_fixture.write_text(dispense_fixture_text, encoding="utf-8")
sculk_fixture.write_text(sculk_fixture_text, encoding="utf-8")
module.parent.mkdir(parents=True, exist_ok=True)
module.write_text(module_text, encoding="utf-8")
print("Installed backend-neutral Game section upload drain and WGPU adapter.")
