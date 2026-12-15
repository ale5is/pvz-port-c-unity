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
                    |mesh| ((mesh.solid.len() + mesh.translucent.len())
                        * std::mem::size_of::<horizon_client::mesher::TerrainVertex>()) as u64,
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
            self.streaming.free(outcome.free);
            if let Some(error) = outcome.error {
                log::warn!("Horizon: terrain upload deferred after backend error: {error}");
            }'''
    game_text = game_text[:start] + replacement + game_text[end:]
elif "stream_upload::drain(" not in game_text:
    raise SystemExit("Could not locate the terrain-adapted Game upload policy; run after renderer-terrain-api.py and renderer-lod-api.py")

if game_text.count("stream_upload::drain(") != 1:
    raise SystemExit("Game section upload helper call is missing or duplicated")
if "let budget = (!fast_path).then(|| {" in game_text:
    game_text = game_text.replace("let budget = (!fast_path).then(|| {", "let mut budget = (!fast_path).then(|| {", 1)
elif "let mut budget = (!fast_path).then(|| {" not in game_text:
    raise SystemExit("Game upload drain has no recognized optional UploadBudget binding")
if module.exists():
    current = module.read_text(encoding="utf-8")
    if current != module_text:
        normalized = current.replace(
            "let mut budget = budget.expect(",
            "let budget = budget.expect(",
            1,
        )
        if normalized != module_text:
            raise SystemExit(f"Generated helper already exists with different contents: {module}")

game.write_text(game_text, encoding="utf-8")
module.parent.mkdir(parents=True, exist_ok=True)
module.write_text(module_text, encoding="utf-8")
print("Installed backend-neutral Game section upload drain and WGPU adapter.")
