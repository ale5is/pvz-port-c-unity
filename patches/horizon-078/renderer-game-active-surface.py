#!/usr/bin/env python3
"""Route Game Android surface and window-event work through the active backend."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-surface.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
if "fn game_backend_mut_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active surface dispatch")
initial_impl = source.find("impl ApplicationHandler for Game<'_> {")
initial_end = source.find("\nimpl ", initial_impl + 1)
initial_handler = source[initial_impl:initial_end]
active_suspend = "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n            horizon_render_api::RenderBackend::suspend_surface(renderer);"
if (
    initial_handler.count(active_suspend) == 1
    and initial_handler.count("RenderBackend::suspend_surface(renderer);") == 1
    and "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)" in source
    and "self.backgrounded || self.surface_lost || Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))" in source
    and "if !horizon_render_api::RenderBackend::is_suspended(renderer)" in initial_handler
):
    print("Game active surface/event dispatch is already installed; no changes needed.")
    raise SystemExit(0)

impl_start = source.find("impl ApplicationHandler for Game<'_> {")
impl_end = source.find("\nimpl ", impl_start + 1)
if impl_start < 0 or impl_end < 0:
    raise SystemExit("Could not isolate Game ApplicationHandler implementation")
handler = source[impl_start:impl_end]

def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one concrete WGPU callsite, found {count}")
    return text.replace(old, new, 1)

handler = replace_once(
    handler,
    "fn suspended(&mut self, _event_loop: &ActiveEventLoop)",
    "fn suspended(&mut self, event_loop: &ActiveEventLoop)",
    "Game suspend event-loop error handling",
)
handler = replace_once(
    handler,
    "if let Some(renderer) = &mut self.renderer {\n            horizon_render_api::RenderBackend::suspend_surface(renderer);",
    "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n            horizon_render_api::RenderBackend::suspend_surface(renderer);\n            if !horizon_render_api::RenderBackend::is_suspended(renderer) {\n                self.error = Some(Box::new(horizon_render_api::RenderBackendError::new(\n                    \"Android Game renderer did not confirm a successful surface suspend\",\n                )));\n                crate::game::exit_app(event_loop);\n            }",
    "Game surface suspend",
)
handler = replace_once(
    handler,
    "if let Some(renderer) = &mut self.renderer {\n            if let Some(window) = &self.window {\n                match crate::display::prepare(window) {",
    "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n            if let Some(window) = &self.window {\n                match crate::display::prepare(window) {",
    "Game surface resume/resize",
)
resume_start = handler.find("fn resumed(&mut self, event_loop: &ActiveEventLoop) {")
resume_end = handler.find("\n    fn ", resume_start + 1)
if resume_start < 0 or resume_end < 0:
    raise SystemExit("Could not isolate Game::resumed for surface-lost ordering")
resume_method = handler[resume_start:resume_end]
resume_method = replace_once(
    resume_method,
    """        #[cfg(target_os = "android")]
        {
            self.surface_lost = false;
            self.sync_server_pause();
        }""",
    """        #[cfg(target_os = "android")]
        {
            self.sync_server_pause();
        }""",
    "Game resume keeps surface lost until backend reattachment succeeds",
)
resume_method = replace_once(
    resume_method,
    """                renderer.resize(size.width, size.height);
            }""",
    """                renderer.resize(size.width, size.height);
                self.surface_lost = false;
            }""",
    "Game resume clears surface lost only after successful resize",
)
if resume_method.find("self.surface_lost = false;") < resume_method.find("renderer.resize(size.width, size.height);"):
    raise SystemExit("Game resume clears surface_lost before backend reattachment")
handler = handler[:resume_start] + resume_method + handler[resume_end:]
if "self.renderer" in handler.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
):
    remaining = [line.strip() for line in handler.splitlines() if "self.renderer" in line and "Self::game_backend_mut_from" not in line]
    if any("self.renderer = Some(" not in line for line in remaining):
        raise SystemExit("Game lifecycle handler retains unclassified concrete renderer access: " + " | ".join(remaining))
updated = source[:impl_start] + handler + source[impl_end:]

event_start = updated.find("    pub(super) fn handle_window_event(")
event_end = updated.find("    pub(super) fn shut_down(", event_start)
if event_start < 0 or event_end < 0:
    raise SystemExit("Could not isolate Game::handle_window_event")
event_handler = updated[event_start:event_end]
event_handler = replace_once(
    event_handler,
    "if let Some(r) = self.renderer.as_ref() {",
    "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {",
    "Android touch viewport size",
)
cursor_old = "if let Some(r) = &self.renderer {"
if event_handler.count(cursor_old) != 2:
    raise SystemExit(f"Game cursor viewport size: expected 2 concrete callsites, found {event_handler.count(cursor_old)}")
event_handler = event_handler.replace(cursor_old, "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {")
resize_old = "if let Some(r) = &mut self.renderer {\n                        horizon_render_api::RenderBackend::resize(r, size.width, size.height);"
resize_new = "if let Some(r) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n                        horizon_render_api::RenderBackend::resize(r, size.width, size.height);"
if event_handler.count(resize_old) != 2:
    raise SystemExit(f"Game WindowEvent::Resized: expected 2 concrete callsites, found {event_handler.count(resize_old)}")
event_handler = event_handler.replace(resize_old, resize_new)
event_handler = event_handler.replace(
    'self.renderer.as_ref().map(|r| horizon_render_api::RenderBackend::backend_info(r).name)',
    'Self::game_backend_from(&self.renderer, &self.native_backend).map(|r| horizon_render_api::RenderBackend::backend_info(r).name)',
)
event_handler = event_handler.replace(
    'self.renderer.as_ref().map(|r| horizon_render_api::RenderBackend::backend_info(r).backend_name)',
    'Self::game_backend_from(&self.renderer, &self.native_backend).map(|r| horizon_render_api::RenderBackend::backend_info(r).backend_name)',
)
event_handler = event_handler.replace(
    'self.renderer.as_ref().map(|r| r.adapter_name())',
    'Self::game_backend_from(&self.renderer, &self.native_backend).map(|r| r.adapter_name())',
)
event_handler = event_handler.replace(
    'self.renderer.as_ref().map(|r| r.backend_name())',
    'Self::game_backend_from(&self.renderer, &self.native_backend).map(|r| r.backend_name())',
)
event_handler = event_handler.replace(
    '&& let Some(r) = self.renderer.as_ref()',
    '&& let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend)',
)
event_handler = event_handler.replace(
    'if let Some(r) = self.renderer.as_mut() {',
    'if let Some(r) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {',
)
event_handler = event_handler.replace(
    'self.renderer.as_ref().is_some_and(|r| horizon_render_api::RenderBackend::metrics(r).suspended)',
    'Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::metrics(r).suspended)',
)
redraw_guard = """        #[cfg(target_os = "android")]
        if self.surface_lost && matches!(&event, WindowEvent::RedrawRequested) {
            return;
        }
"""
if redraw_guard not in event_handler:
    event_handler = replace_once(
        event_handler,
        "        if !ours {\n            return;\n        }\n",
        "        if !ours {\n            return;\n        }\n" + redraw_guard,
        "Game lost-surface queued redraw guard",
    )
remaining = [line.strip() for line in event_handler.splitlines() if "self.renderer" in line and "Self::game_backend_mut_from" not in line and "Self::game_backend_from" not in line]
if remaining:
    raise SystemExit("Game window-event handler retains unclassified concrete renderer access: " + " | ".join(remaining))
updated = updated[:event_start] + event_handler + updated[event_end:]

idle_start = updated.find("    pub(super) fn idle(&mut self, event_loop: &dyn EventLoopCtl) {")
idle_end = updated.find("    fn new(", idle_start)
if idle_start < 0 or idle_end < 0:
    raise SystemExit("Could not isolate Game::idle between frames")
idle = updated[idle_start:idle_end]
idle_old_suspended_metrics = "self.renderer.as_ref().is_some_and(|r| horizon_render_api::RenderBackend::metrics(r).suspended)"
idle_old_suspended_capability = "self.renderer.as_ref().is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))"
idle_new_suspended = "self.surface_lost || Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))"
old_suspended_count = idle.count(idle_old_suspended_metrics) + idle.count(idle_old_suspended_capability)
if old_suspended_count == 1:
    idle = idle.replace(idle_old_suspended_metrics, idle_new_suspended, 1)
    idle = idle.replace(idle_old_suspended_capability, idle_new_suspended, 1)
elif idle.count(idle_new_suspended) != 1:
    raise SystemExit(
        "Game idle Android suspended check must have exactly one concrete metrics/capability "
        f"query or one active-backend query; found metrics={idle.count(idle_old_suspended_metrics)}, "
        f"capability={idle.count(idle_old_suspended_capability)}, active={idle.count(idle_new_suspended)}"
    )
updated = updated[:idle_start] + idle + updated[idle_end:]

original = game_path.read_text(encoding="utf-8")
if updated != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game Android surface suspend/resume, both window resize events, touch and cursor sizing now use the active backend.")
