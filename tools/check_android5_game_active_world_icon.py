from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_world_icon.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("    fn tick_world_icon(&mut self) {")
end = game.index("    fn render(&mut self) -> Result<bool> {", start)
method = game[start:end]

if method.count("let Some(renderer) = self.game_backend_mut() else {") != 1:
    raise SystemExit("Game world-icon must acquire the active backend exactly once")
if method.count("self.game_backend_mut()") != 1:
    raise SystemExit("Game world-icon must not duplicate its active backend borrow")
if "self.renderer.as_mut()" in method:
    raise SystemExit("Game world-icon still reads the concrete WGPU owner")
if method.count("RenderBackend::metrics(renderer).drawn_sections") != 1:
    raise SystemExit("World-icon must retain the rendered-section readiness threshold")
if method.count("RenderBackend::metrics(renderer).screenshot_pending") != 1:
    raise SystemExit("World-icon must retain F2/agent screenshot arbitration")
if method.count("RenderBackend::request_screenshot(") != 1:
    raise SystemExit("World-icon must request exactly one screenshot through RenderBackend")
if "Some([64, 64])" not in method or "false," not in method:
    raise SystemExit("World-icon screenshot dimensions and HUD capture policy changed")

print("Game automatic world-icon uses active backend metrics and preserves screenshot request policy: PASS")
