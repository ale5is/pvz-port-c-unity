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
if "if !horizon_render_api::RenderBackend::is_suspended(renderer)" not in handler:
    raise SystemExit("Android Game must stop if the active backend did not confirm surface suspension")
if "self.error = Some(Box::new(horizon_render_api::RenderBackendError::new(" not in handler or "crate::game::exit_app(event_loop);" not in handler:
    raise SystemExit("Android Game suspend failure must use the established error/exit path")
if handler.count("RenderBackend::recreate_surface(renderer)") != 1:
    raise SystemExit("Android Game surface recreation must remain exactly once")
resumed_start = handler.find("fn resumed(&mut self, event_loop: &ActiveEventLoop)")
resumed_end = handler.find("fn window_event(", resumed_start)
if resumed_start < 0 or resumed_end < 0:
    raise SystemExit("Game::resumed callback could not be isolated")
resumed = handler[resumed_start:resumed_end]
recreate_at = resumed.find("RenderBackend::recreate_surface(renderer)")
clear_at = resumed.find("self.surface_lost = false;")
if recreate_at < 0 or clear_at < recreate_at:
    raise SystemExit("Game must keep surface_lost set until backend surface recreation succeeds")
if "crate::game::exit_app(event_loop);\n                return;" not in resumed:
    raise SystemExit("Game surface recreation failure must return before clearing surface_lost")
if "self.sync_server_pause();" not in resumed[clear_at:]:
    raise SystemExit("Game must synchronize integrated-server pause only after surface reattachment")
if handler.count("RenderBackend::resize(renderer, size[0], size[1])") != 1:
    raise SystemExit("Android display-scale resume resize must be preserved")
if handler.count("RenderBackend::resize(renderer, size.width, size.height)") != 1:
    raise SystemExit("Post-recreate physical window resize must be preserved")
if event_handler.count("RenderBackend::resize(r, size.width, size.height)") != 2:
    raise SystemExit("Both normal and file-fixer window resize paths must be preserved")
if event_handler.count("Self::game_backend_from(&self.renderer, &self.native_backend)") < 3:
    raise SystemExit("Touch and both cursor sizing paths must use the active backend")
if "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)" not in event_handler:
    raise SystemExit("Queued Game redraws must be blocked while the Android surface is lost")
if "self.backgrounded || self.surface_lost || Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))" not in idle:
    raise SystemExit("Android idle must stop scheduling frames while the surface is lost or backend suspended")
if "self.surface_lost = true;" not in handler or "self.surface_lost = false;" not in handler:
    raise SystemExit("Android surface-lost state transitions must remain unchanged")

print("Game Android surface suspend/resume/recreate, window resize, touch and cursor dispatch: PASS")
