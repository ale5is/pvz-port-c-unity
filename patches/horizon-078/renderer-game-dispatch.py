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
game_normal_new = """horizon_client::spans::time("renderer", || {
                    renderer.draw_hud(&hud, &self.gui.atlas, self.view_at)
                        .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;
                    horizon_render_api::RenderBackend::render_frame(renderer, &frame)
                        .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)
                })"""
loading = "return renderer.render(&loading_frame(&hud));"
loading_new = "return horizon_render_api::RenderBackend::render_frame(renderer, &loading_frame(&hud)).map_err(|error| Box::new(error) as Box<dyn std::error::Error>);"
normal_count = game_text.count(normal)
loading_count = game_text.count(loading)
if normal_count not in (0, 2) or loading_count not in (0, 5):
    raise SystemExit(f"Unexpected Game frame call-site inventory: normal={normal_count}, loading={loading_count}")
if normal_count == 2:
    game_text = game_text.replace(normal, game_normal_new, 1)
    game_text = game_text.replace(normal, normal_new, 1)
elif normal_count == 0:
    if game_text.count(game_normal_new) != 1 or game_text.count(normal_new) != 1:
        raise SystemExit("Normal Game and Loading frame calls are neither pristine nor fully migrated")
else:
    raise SystemExit("Unexpected split between live Game and Loading frame submissions")
if loading_count:
    game_text = game_text.replace(loading, loading_new)
elif game_text.count(loading_new) != 5:
    raise SystemExit("Game loading-frame calls are neither pristine nor fully migrated")
if normal in game_text or loading in game_text:
    raise SystemExit("Game still submits a frame through the concrete renderer API")
if game_text.count("renderer.draw_hud(&hud, &self.gui.atlas, self.view_at)") != 1:
    raise SystemExit("Live Game HUD is not submitted exactly once through GameRendererBackend")

# Screenshot requests are part of the Game backend contract, not a concrete
# WGPU ScreenshotRequest type. Preserve the auto-icon crop and scale settings.
screenshot_old = """renderer.request_screenshot(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
screenshot_new = """horizon_render_api::RenderBackend::request_screenshot(
            renderer, path, Some([64, 64]), false,
        );"""
if screenshot_old in game_text:
    if game_text.count(screenshot_old) != 1:
        raise SystemExit("Game screenshot request is ambiguous")
    game_text = game_text.replace(screenshot_old, screenshot_new, 1)
elif game_text.count(screenshot_new) != 1:
    raise SystemExit("Game screenshot request is neither pristine nor backend-dispatched")

# Game owns a swappable, event-thread backend handle. Keep Loading's WGPU
# renderer concrete: it is only the non-Android fallback and is transferred
# into this trait object after the resource handoff.
game_struct = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game_text)
if not game_struct:
    raise SystemExit("Could not isolate the lifetime-parameterized Game owner")
game_fields = game_struct.group(2)
concrete_field = "    renderer: Option<Renderer>,"
backend_field = (
    "    renderer: Option<Box<horizon_render_api::GameBackendHandle<"
    "'static, horizon_client_render::gfx::HorizonFrameFamily, horizon_client::mesher::SectionMesh>>>,"
)
if concrete_field in game_fields:
    if game_fields.count(concrete_field) != 1:
        raise SystemExit("Game has an ambiguous concrete renderer field")
    game_fields = game_fields.replace(concrete_field, backend_field, 1)
    game_text = game_text[:game_struct.start(2)] + game_fields + game_text[game_struct.end(2):]
elif backend_field not in game_fields:
    raise SystemExit("Game renderer field is neither concrete nor the expected backend handle")

handoff = "game.renderer = Some(renderer);"
boxed_handoff = "game.renderer = Some(Box::new(renderer));"
if handoff in game_text:
    if game_text.count(handoff) != 1:
        raise SystemExit("Game renderer handoff is ambiguous")
    game_text = game_text.replace(handoff, boxed_handoff, 1)
elif game_text.count(boxed_handoff) != 1:
    raise SystemExit("Game WGPU fallback is not boxed into the backend-neutral handle")

# The Loading owner must remain concrete and separate from Game's swappable
# backend slot; otherwise its asynchronous replacement worker could own EGL.
loading_start = game_text.find("struct Loading {")
loading_end = game_text.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or "renderer: Option<Renderer>" not in game_text[loading_start:loading_end]:
    raise SystemExit("Loading must retain its concrete WGPU fallback renderer")

game.write_text(game_text, encoding="utf-8")
none_old = 'None => Err("renderer".into()),'
none_new = 'None => Err(Box::new(horizon_render_api::RenderBackendError::new("renderer")) as Box<dyn std::error::Error>),'
if game_text.count(none_old) != 1:
    raise SystemExit(f"Expected one missing-renderer error branch, got {game_text.count(none_old)}")
game_text = game_text.replace(none_old, none_new)
game.write_text(game_text, encoding="utf-8")
print("Migrated all 2 normal and 5 loading Game frame submissions and normalized Game error types.")
