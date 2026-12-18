#!/usr/bin/env python3
"""Route every Game frame submission through the backend-neutral render contract."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
game = root / "crates/horizon-client/src/game.rs"
if not api.is_file() or not game.is_file():
    raise SystemExit("Missing backend API or Game source")
api_text = api.read_text(encoding="utf-8")
game_text = game.read_text(encoding="utf-8")
for marker in ("pub trait RenderBackend<Frame>", "fn render_frame(", "fn resize(", "fn suspend_surface(", "fn recreate_surface(", "fn release_surface("):
    if marker not in api_text:
        raise SystemExit(f"Backend render contract is incomplete: {marker}")

normal = "renderer.render(&frame)"
normal_new = "horizon_render_api::RenderBackend::render_frame(renderer, &frame).map_err(|error| Box::new(error) as Box<dyn std::error::Error>)"
game_normal_new = """renderer.render_game_frame(
                    &frame, &hud, &self.gui.atlas, self.settings.gamma,
                    self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),
                )
                    .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)"""
game_normal_previous = """renderer.render_game_frame(
                    &frame, &hud, &self.gui.atlas, self.settings.gamma,
                    self.settings.extras.fullbright, self.view_at,
                )
                    .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)"""
loading = "return renderer.render(&loading_frame(&hud));"
loading_new = """return renderer.render_game_frame(
                        &loading_frame(&hud), &hud, &self.gui.atlas,
                        self.settings.gamma, self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),
                    ).map_err(|error| Box::new(error) as Box<dyn std::error::Error>);"""
loading_previous_backend = "return horizon_render_api::RenderBackend::render_frame(renderer, &loading_frame(&hud)).map_err(|error| Box::new(error) as Box<dyn std::error::Error>);"
normal_count = game_text.count(normal)
loading_count = game_text.count(loading)
if normal_count not in (0, 2) or loading_count not in (0, 5):
    raise SystemExit(f"Unexpected Game frame call-site inventory: normal={normal_count}, loading={loading_count}")
if normal_count == 2:
    game_text = game_text.replace(normal, game_normal_new, 1)
    game_text = game_text.replace(normal, normal_new, 1)
elif normal_count == 0:
    if game_text.count(game_normal_previous) == 1:
        game_text = game_text.replace(game_normal_previous, game_normal_new, 1)
    if game_text.count(game_normal_new) != 1 or game_text.count(normal_new) not in (0, 1):
        raise SystemExit("Normal Game and Loading frame calls are neither pristine nor fully migrated")
else:
    raise SystemExit("Unexpected split between live Game and Loading frame submissions")
if loading_count:
    game_text = game_text.replace(loading, loading_new)
elif game_text.count(loading_previous_backend) == 5:
    game_text = game_text.replace(loading_previous_backend, loading_new)
elif game_text.count(loading_new) != 5:
    raise SystemExit("Game loading-frame calls are neither pristine nor routed through GameRendererBackend")
if normal in game_text or loading in game_text:
    raise SystemExit("Game still submits a frame through the concrete renderer API")
if game_text.count("renderer.render_game_frame(\n                    &frame, &hud, &self.gui.atlas, self.settings.gamma,") != 1:
    raise SystemExit("Live Game frame and HUD are not submitted exactly once through GameRendererBackend")

# Screenshot requests are part of the Game backend contract, not a concrete
# WGPU ScreenshotRequest type. Preserve the auto-icon crop and scale settings.
screenshot_old = """renderer.request_screenshot(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
screenshot_metrics_old = """renderer.set_screenshot_request(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
screenshot_new = """horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );"""
if screenshot_old in game_text:
    if game_text.count(screenshot_old) != 1:
        raise SystemExit("Game screenshot request is ambiguous")
    game_text = game_text.replace(screenshot_old, screenshot_new, 1)
elif screenshot_metrics_old in game_text:
    if game_text.count(screenshot_metrics_old) != 1:
        raise SystemExit("Game metrics-boundary screenshot request is ambiguous")
    game_text = game_text.replace(screenshot_metrics_old, screenshot_new, 1)
elif game_text.count(screenshot_new) != 1:
    raise SystemExit("Game screenshot request is neither pristine nor backend-dispatched")

# Game may be at either side of the object-safe owner migration; all frame
# submissions in both states must already use the backend contract.
game_struct = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game_text)
if not game_struct:
    raise SystemExit("Could not isolate the lifetime-parameterized Game owner")
game_fields = game_struct.group(2)
concrete_owner = game_fields.count("    renderer: Option<Renderer>,")
object_owner = game_fields.count("    renderer: Option<Box<dyn GameRendererBackend>>,")
if concrete_owner + object_owner != 1:
    raise SystemExit("Game must own exactly one concrete or object-safe renderer field")
handoff = "game.renderer = Some(renderer);"
boxed_handoff = "game.renderer = Some(Box::new(renderer));"
if boxed_handoff in game_text:
    if game_text.count(boxed_handoff) != 1:
        raise SystemExit("Game renderer handoff is ambiguous")
    game_text = game_text.replace(boxed_handoff, handoff, 1)
elif game_text.count(handoff) != 1:
    raise SystemExit("Game WGPU fallback handoff is not concrete")
# The Loading owner must remain concrete and separate from Game's swappable
# backend slot; otherwise its asynchronous replacement worker could own EGL.
loading_start = game_text.find("struct Loading {")
loading_end = game_text.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or "renderer: Option<Renderer>" not in game_text[loading_start:loading_end]:
    raise SystemExit("Loading must retain its concrete WGPU fallback renderer")

none_old = 'None => Err("renderer".into()),'
none_new = 'None => Err(Box::new(horizon_render_api::RenderBackendError::new("renderer")) as Box<dyn std::error::Error>),'
none_count = game_text.count(none_old)
new_count = game_text.count(none_new)
if none_count == 1 and new_count == 0:
    game_text = game_text.replace(none_old, none_new)
elif none_count == 0 and new_count == 1:
    pass  # Already migrated; keep the patcher idempotent.
else:
    raise SystemExit(f"Expected exactly one pristine or migrated missing-renderer branch, got old={none_count}, new={new_count}")
# Commit the staged source only after every anchor and postcondition has passed.
game.write_text(game_text, encoding="utf-8")
print("Migrated all 2 normal and 5 loading Game frame submissions and normalized Game error types.")
