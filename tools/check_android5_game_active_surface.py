from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_surface.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("impl ApplicationHandler for Game<'_> {")
end = game.index("\nimpl ", start + 1)
handler = game[start:end]
event_start = game.index("    pub(super) fn handle_window_event(")
event_end = game.index("    pub(super) fn shut_down(", event_start)
event_handler = game[event_start:event_end]
idle_start = game.index("    pub(super) fn idle(&mut self, event_loop: &dyn EventLoopCtl) {")
idle_end = game.index("    fn new(", idle_start)
idle = game[idle_start:idle_end]

remaining_lifecycle = [line.strip() for line in handler.splitlines() if "self.renderer" in line and "Self::game_backend_mut_from" not in line]
if any("self.renderer = Some(" not in line for line in remaining_lifecycle):
    raise SystemExit("Game lifecycle still accesses the concrete renderer directly")
if "self.renderer" in event_handler.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
).replace("Self::game_backend_from(&self.renderer, &self.native_backend)", ""):
    raise SystemExit("Game window events still access the concrete renderer directly")
if handler.count("RenderBackend::suspend_surface(renderer)") != 1:
    raise SystemExit("Android Game surface suspend must remain exactly once")
if handler.count("RenderBackend::recreate_surface(renderer)") != 1:
    raise SystemExit("Android Game surface recreation must remain exactly once")
if handler.count("RenderBackend::resize(renderer, size[0], size[1])") != 1:
    raise SystemExit("Android display-scale resume resize must be preserved")
if handler.count("RenderBackend::resize(renderer, size.width, size.height)") != 1:
    raise SystemExit("Post-recreate physical window resize must be preserved")
if event_handler.count("RenderBackend::resize(r, size.width, size.height)") != 2:
    raise SystemExit("Both normal and file-fixer window resize paths must be preserved")
if event_handler.count("Self::game_backend_from(&self.renderer, &self.native_backend)") < 3:
    raise SystemExit("Touch and both cursor sizing paths must use the active backend")
if "self.renderer" in idle.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
).replace("Self::game_backend_from(&self.renderer, &self.native_backend)", ""):
    raise SystemExit("Game idle still accesses the concrete renderer directly")
if "GameRendererBackend::set_detailed_gpu_timing(renderer," not in idle:
    raise SystemExit("Android detailed GPU timing must use the active backend capability")
if "Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::metrics(r).suspended)" not in idle:
    raise SystemExit("Android idle pause must observe the active backend suspended state")
if "self.surface_lost = true;" not in handler or "self.surface_lost = false;" not in handler:
    raise SystemExit("Android surface-lost state transitions must remain unchanged")

print("Game Android surface suspend/resume/recreate, window resize, touch and cursor dispatch: PASS")
