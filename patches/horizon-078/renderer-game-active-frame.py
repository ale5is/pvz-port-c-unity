#!/usr/bin/env python3
"""Move Game's live frame submission and loading overlays to the active backend."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-frame.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
if "fn game_backend_mut_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active frame dispatch")

start = source.find("    fn render(&mut self) -> Result<bool> {")
end = source.find("    /// The frame shows the title's panorama", start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Game::render active-backend consumers")
render = source[start:end]

already_active = render.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
)
if (
    render.count("Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend).is_some_and(|renderer| GameRendererBackend::display_changed(renderer))") == 1
    and render.count("renderer.render_game_frame(") == 6
    and "self.renderer" not in already_active
    and "self.game_backend()" in render
):
    print("Game active frame dispatch is already installed; no changes needed.")
    raise SystemExit(0)

def replace_once(old: str, new: str, label: str) -> None:
    global render
    count = render.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one source callsite, found {count}")
    render = render.replace(old, new, 1)

replace_once(
    "self.renderer.as_mut().is_some_and(|renderer| GameRendererBackend::display_changed(renderer))",
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend).is_some_and(|renderer| GameRendererBackend::display_changed(renderer))",
    "display-change detection",
)

loading_renderer_old = "if let Some(renderer) = &mut self.renderer {"
loading_renderer_new = "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {"
loading_count = render.count(loading_renderer_old)
if loading_count != 3:
    raise SystemExit(f"loading overlay renderer owners: expected 3, found {loading_count}")
render = render.replace(loading_renderer_old, loading_renderer_new)

pending_old = """            if let (Some(renderer), Some(loader)) = (&mut self.renderer, &self.rest_loader) {
                horizon_client::widgets::begin_screen(|| {
                    screen_info::level_loading(Some(loader.progress.fraction()), &screen_info::tr)
                });
                let mut hud = HudBatch::new(GameRendererBackend::screen_size(renderer));
                horizon_client::level_loading::draw_progress(
                    &mut hud,
                    &self.gui.atlas,
                    loader.progress.line(),
                    loader.progress.fraction(),
                );"""
pending_new = """            let rest_loader = self.rest_loader.as_ref().map(|loader| {
                (loader.progress.fraction(), loader.progress.line().to_owned())
            });
            if let (Some(renderer), Some((fraction, line))) = (
                Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend),
                rest_loader,
            ) {
                horizon_client::widgets::begin_screen(|| {
                    screen_info::level_loading(Some(fraction), &screen_info::tr)
                });
                let mut hud = HudBatch::new(GameRendererBackend::screen_size(renderer));
                horizon_client::level_loading::draw_progress(
                    &mut hud,
                    &self.gui.atlas,
                    &line,
                    fraction,
                );"""
replace_once(pending_old, pending_new, "pending-entry loading overlay")

replace_once(
    """        let Some(size) = self
            .renderer
            .as_ref()
            .map(|r| GameRendererBackend::screen_size(r))
        else {""",
    """        let Some(size) = self
            .game_backend()
            .map(GameRendererBackend::screen_size)
        else {""",
    "active framebuffer size",
)

replace_once(
    "if let Some(renderer) = self.renderer.as_mut() {\n                GameRendererBackend::invalidate_menu_blur(renderer);",
    "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n                GameRendererBackend::invalidate_menu_blur(renderer);",
    "menu-blur invalidation",
)
replace_once(
    "self.renderer\n                    .as_ref()\n                    .is_some_and(|renderer| GameRendererBackend::has_cached_menu_blur(renderer, r))",
    "self.game_backend()\n                    .is_some_and(|renderer| GameRendererBackend::has_cached_menu_blur(renderer, r))",
    "menu-blur cache query",
)
replace_once(
    "&& let Some(renderer) = self.renderer.as_mut()\n        {\n            horizon_client::spans::time(\"occlusion\"",
    "&& let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)\n        {\n            horizon_client::spans::time(\"occlusion\"",
    "cave-occlusion update",
)
replace_once(
    "let result = match self.renderer.as_mut() {",
    "let result = match Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {",
    "final Game Frame submission",
)

remaining_render = render.replace(
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
)
if "self.renderer" in remaining_render:
    remaining = [line.strip() for line in remaining_render.splitlines() if "self.renderer" in line]
    raise SystemExit("Game::render still reaches the concrete WGPU owner instead of the active backend: " + " | ".join(remaining))
if render.count("GameRendererBackend::display_changed(renderer)") != 1:
    raise SystemExit("Game::render must have exactly one backend-neutral display-change query")
if render.count("GameRendererBackend::invalidate_menu_blur(renderer)") != 1:
    raise SystemExit("Game::render must retain exactly one backend-neutral menu-blur invalidation")
if render.count("renderer.render_game_frame(") != 6:
    raise SystemExit(f"All five loading overlays and the live world frame must submit through the active backend: found {render.count('renderer.render_game_frame(')}")
if "let rest_loader = self.rest_loader.as_ref().map(|loader|" not in render:
    raise SystemExit("Pending-entry progress must be copied before borrowing the active backend")

updated = source[:start] + render + source[end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game display-change, loading overlays, blur, occlusion and live Frame submission use the active backend.")
