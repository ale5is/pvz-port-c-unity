#!/usr/bin/env python3
"""Exercise the lifecycle patcher at its actual pre-Launcher-GLES2 workflow stage."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


if len(sys.argv) != 1:
    raise SystemExit("usage: test_android5_game_lifecycle_patcher.py")

workspace = Path(__file__).resolve().parents[1]
patcher = workspace / "patches/horizon-078/renderer-game-lifecycle.py"
api_fixture = """pub trait RenderBackend<Frame> {
    fn resize(&mut self, width: u32, height: u32);
    fn suspend_surface(&mut self);
    fn recreate_surface(&mut self) -> Result<(), String>;
    fn release_surface(&mut self);
}
"""
game_fixture = """struct Game { error: Option<Box<dyn std::error::Error>> }
fn lifecycle(&mut self, renderer: &mut Renderer) {
    renderer.suspend_surface();
    let _ = renderer.recreate_surface();
    renderer.resize(1, 1);
    renderer.release_surface();
    if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
        self.error = Some(error);
    }
    if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
        self.error = Some(error);
    }
}
"""
launcher_fixture = """struct Launcher { renderer: Option<Renderer>, window: Option<Window> }
impl Launcher {
    fn resumed(&mut self) -> Result<(), String> {
        if let (Some(renderer), Some(window)) = (&mut self.renderer, &self.window) {
            if let Some(size) = prepare(window)? {
                renderer.resize(size[0], size[1]);
            }
            renderer.recreate_surface()?;
            let size = window.inner_size();
            renderer.resize(size.width, size.height);
            return Ok(());
        }
        Ok(())
    }
    fn suspended(&mut self) {
        if let Some(renderer) = &mut self.renderer {
            renderer.suspend_surface();
        }
    }
}
"""

with tempfile.TemporaryDirectory(prefix="android5-game-lifecycle-order-") as temporary:
    fixture = Path(temporary) / "horizon-078"
    api = fixture / "crates/horizon-render-api/src/lib.rs"
    game = fixture / "crates/horizon-client/src/game.rs"
    launcher = fixture / "crates/horizon-client/src/android/launcher.rs"
    for target, content in ((api, api_fixture), (game, game_fixture), (launcher, launcher_fixture)):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(patcher), str(fixture)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise SystemExit(
            "Lifecycle patcher must accept the pristine Launcher stage before GLES2 fields exist:\n"
            + result.stdout
            + result.stderr
        )

    game_after = game.read_text(encoding="utf-8")
    launcher_after = launcher.read_text(encoding="utf-8")
    for label, source, markers in (
        ("Game", game_after, ("RenderBackend::suspend_surface(", "RenderBackend::recreate_surface(", "RenderBackend::resize(")),
        ("Launcher WGPU fallback", launcher_after, ("RenderBackend::suspend_surface(", "RenderBackend::recreate_surface(", "RenderBackend::resize(")),
    ):
        missing = [marker for marker in markers if marker not in source]
        if missing:
            raise SystemExit(f"{label} lost backend-neutral lifecycle calls: {missing}")

print("PASS: Game/Launcher lifecycle patcher supports its actual pre-GLES2 workflow stage.")
