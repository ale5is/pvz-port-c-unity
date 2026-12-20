from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_frame.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("    fn render(&mut self) -> Result<bool> {")
end = game.index("    /// The frame shows the title's panorama", start)
render = game[start:end]
without_active_slot_access = render.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
)
if "self.renderer" in without_active_slot_access:
    raise SystemExit("Game::render still calls the concrete WGPU owner")
for marker in (
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)",
    "GameRendererBackend::display_changed(renderer)",
    "GameRendererBackend::invalidate_menu_blur(renderer)",
    "self.game_backend()",
    "GameRendererBackend::has_cached_menu_blur(renderer, r)",
    "GameRendererBackend::update_occlusion(",
    "let result = match Self::game_backend_mut_from(",
    "renderer.render_game_frame(",
    "let rest_loader = self.rest_loader.as_ref().map(|loader|",
):
    if marker not in render:
        raise SystemExit("Active Game frame dispatch is missing " + marker)
if render.count("renderer.render_game_frame(") != 6:
    raise SystemExit("Expected the five loading overlays and live world frame to use the active backend")
if "&self.gui.atlas,\n                    loader.progress.line(),\n                    loader.progress.fraction()," in render:
    raise SystemExit("Pending-entry progress must be copied before the active backend is mutably borrowed")
if "self.renderer.as_mut().is_some_and(|r| r.display_changed())" in render:
    raise SystemExit("Game display-change still dispatches directly to WGPU")

print("Game active Frame submission, loading overlays, blur and occlusion dispatch: PASS")
