#!/usr/bin/env python3
"""Verify the Game upload patcher applies once and is idempotent."""
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PATCHER = REPO / "patches/horizon-078/game-stream-upload-drain.py"

GAME = r'''use std::time::Duration;

mod game_tests;

struct Renderer;
trait GameRendererBackend {
    fn configure_hud(&mut self, atlas: &HudAtlas);
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
}
impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, _atlas: &HudAtlas) {}
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }
}

impl Game {
    fn upload(&mut self) {
            let g = &self.settings.horizon;
            let mobile_uploads =
                cfg!(target_os = "android") && self.options.execution_role.is_client();
            let budgeted = g.chunk_updates > 0 || g.upload_budget_kib > 0 || mobile_uploads;
            let fast_path = !budgeted
                && self.pending_uploads.is_empty()
                && uploads.len() <= AUTO_UPLOADS_AT_ONCE;
            if fast_path {
                for (key, mesh) in uploads {
                    renderer.upload(key, mesh);
                }
            }
            self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)));
    }
}
'''

with tempfile.TemporaryDirectory(prefix="android5-game-stream-upload-") as temp:
    root = Path(temp)
    game_dir = root / "crates/horizon-client/src/game"
    game_dir.mkdir(parents=True)
    game_path = root / "crates/horizon-client/src/game.rs"
    game_path.write_text(GAME, encoding="utf-8")
    command = [sys.executable, str(PATCHER), str(root)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise SystemExit(f"Patcher attempt 1 failed:\n{result.stdout}\n{result.stderr}")
    # Simulate a previously generated helper before the mutability correction;
    # replay must normalize both the Game binding and helper without conflict.
    game_text = game_path.read_text(encoding="utf-8")
    helper_path = game_dir / "stream_upload.rs"
    helper_text = helper_path.read_text(encoding="utf-8")
    game_text = game_text.replace(
        "let mut budget = (!fast_path).then(|| {",
        "let budget = (!fast_path).then(|| {",
        1,
    )
    helper_text = helper_text.replace(
        "let budget = budget.expect(",
        "let mut budget = budget.expect(",
        1,
    )
    game_path.write_text(game_text, encoding="utf-8")
    helper_path.write_text(helper_text, encoding="utf-8")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise SystemExit(f"Patcher attempt 2 failed:\n{result.stdout}\n{result.stderr}")
    game = game_path.read_text(encoding="utf-8")
    helper = (game_dir / "stream_upload.rs").read_text(encoding="utf-8")
    if game.count("stream_upload::drain(") != 1 or game.count("mod stream_upload;") != 1:
        raise SystemExit("Patcher did not install exactly one Game upload helper")
    if game.count("fn upload_wait(&self) -> Duration { Duration::ZERO }") != 1:
        raise SystemExit("Patcher did not add the backend-neutral native wait default")
    if "fn upload_wait(&self) -> Duration {\n        self.last_wait\n    }" not in game:
        raise SystemExit("Patcher did not preserve WGPU last_wait through the trait adapter")
    if "fn failed_upload_retains_source_mesh_and_unvisited_queue()" not in helper:
        raise SystemExit("Patcher-generated Rust ownership regression test is missing")
    if "let budget = budget.expect(" not in helper or "let mut budget = budget.expect(" in helper:
        raise SystemExit("UploadBudget's borrowed mutable reference should not require a mutable binding")
    if "renderer.upload_section(key, mesh, eye_in_section)" not in game:
        raise SystemExit("Game WGPU adapter did not use the fallible backend upload method")
    if "let mut budget = (!fast_path).then(|| {" not in game:
        raise SystemExit("UploadBudget must be mutable before the optional budget is borrowed for drain")

print("PASS: Game stream upload patcher applies after the backend contract and is idempotent.")
