# This contract also gates the explicitly requested ARMv7/API-22 native-library validation.
from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_world_icon.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("    fn tick_world_icon(&mut self) {")
end = game.index("    fn render(&mut self) -> Result<bool> {", start)
method = game[start:end]

shared_owner = "let Some(renderer) = self.game_backend() else {"
mutable_owner = "let Some(renderer) = self.game_backend_mut() else {"
if method.count(shared_owner) != 1 or method.count(mutable_owner) != 1:
    raise SystemExit("Game world-icon must acquire the active backend exactly once for metrics and screenshot request")
if method.count("self.game_backend()") != 1 or method.count("self.game_backend_mut()") != 1:
    raise SystemExit("Game world-icon must not duplicate its active backend borrows")
if "self.renderer.as_mut()" in method:
    raise SystemExit("Game world-icon still reads the concrete WGPU owner")
snapshot = "let Some((path, last_attempt)) = self.world_icon.as_ref().map(|icon| (icon.path.clone(), icon.last_attempt)) else {"
if snapshot not in method or method.count("icon.path.clone()") != 1 or "if path.is_file()" not in method:
    raise SystemExit("World-icon must snapshot the owned screenshot path and retry timestamp before backend access")
if "if icon.path.is_file()" in method or "let path = icon.path.clone()" in method:
    raise SystemExit("World-icon must not retain an immutable icon borrow across backend access")
if method.count("RenderBackend::metrics(renderer)") != 1:
    raise SystemExit("World-icon must read backend metrics once through the active backend")
if method.count("RenderBackend::request_screenshot(") != 1:
    raise SystemExit("World-icon must request exactly one screenshot through RenderBackend")
metrics_scope = "let (drawn_sections, screenshot_pending) = {"
if method.count(metrics_scope) != 1 or "let metrics = horizon_render_api::RenderBackend::metrics(renderer);" not in method:
    raise SystemExit("World-icon metrics must be copied out of a bounded shared-borrow scope")
if method.index(snapshot) > method.index(shared_owner):
    raise SystemExit("World-icon path snapshot must precede the shared metrics borrow")
if method.index("};", method.index(metrics_scope)) > method.index("self.world_icon.as_mut()"):
    raise SystemExit("Shared metrics borrow must end before the world-icon retry state is mutated")
if method.index("self.world_icon.as_mut()") > method.index(mutable_owner):
    raise SystemExit("World-icon retry timestamp must be updated before the mutable screenshot backend borrow")
if method.index(mutable_owner) > method.index("RenderBackend::request_screenshot("):
    raise SystemExit("World-icon screenshot request must use the separate mutable backend borrow")
if "Some([64, 64])" not in method or "false," not in method:
    raise SystemExit("World-icon screenshot dimensions and HUD capture policy changed")
if "self.streaming.pending() != 0" not in method or "!self.pending_uploads.is_empty()" not in method or "self.remote_backlog() != 0" not in method:
    raise SystemExit("World-icon must wait for all terrain streaming and remote backlog to drain")
if "!drawn_sections.is_some_and(|drawn| drawn > 10) || screenshot_pending" not in method:
    raise SystemExit("World-icon readiness and screenshot arbitration changed")

print("Game automatic world-icon uses bounded shared metrics and a separate mutable screenshot borrow: PASS")
