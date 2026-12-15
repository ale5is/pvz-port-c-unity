#!/usr/bin/env python3
"""Verify all Game frame submissions use the shared backend contract."""
import re
import sys
from pathlib import Path
if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_backend_dispatch.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
api = (root / "crates/horizon-render-api/src/lib.rs").read_text(encoding="utf-8")
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
for marker in ("pub trait RenderBackend<Frame>", "fn render_frame("):
    if marker not in api:
        raise SystemExit(f"FAIL: backend API missing {marker}")
for marker in ("pub struct RendererMetrics", "pub drawn_sections: Option<usize>,", "fn metrics(&self) -> RendererMetrics;"):
    if marker not in api:
        raise SystemExit(f"FAIL: backend metrics contract missing {marker}")
normal = "horizon_render_api::RenderBackend::render_frame(renderer, &frame)"
loading = "renderer.render_game_frame(\n                        &loading_frame(&hud), &hud, &self.gui.atlas,"
# One ordinary frame uses RenderBackend::render_frame; the live Game frame
# uses GameRendererBackend::render_game_frame so its HUD and atlas travel with it.
if game.count(normal) != 1:
    raise SystemExit(f"FAIL: expected 1 generic backend-dispatched normal frame, got {game.count(normal)}")
if game.count(loading) != 5:
    raise SystemExit(f"FAIL: expected 5 GameRendererBackend loading frames with HUD, got {game.count(loading)}")
if game.count("renderer.screen_size()") < 6:
    raise SystemExit("FAIL: loading/Game frame adapters must pass physical framebuffer dimensions from renderer.screen_size()")
screenshot = "horizon_render_api::RenderBackend::request_screenshot("
if game.count(screenshot) != 1 or "renderer.request_screenshot(" in game:
    raise SystemExit("FAIL: Game screenshot request does not use the backend-neutral API")
if game.count("renderer.render_game_frame(\n                    &frame, &hud, &self.gui.atlas, self.settings.gamma,") != 1 or "self.settings.extras.fullbright" not in game or "renderer.screen_size()" not in game:
    raise SystemExit("FAIL: live Game frame and HUD are not submitted exactly once through the backend handle")
for stale in ("renderer.render(&frame)", "renderer.render(&loading_frame(&hud))"):
    if stale in game:
        raise SystemExit(f"FAIL: concrete Game frame submission remains: {stale}")
owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game)
if not owner or "renderer: Option<Box<dyn GameRendererBackend + 'a>>" not in owner.group(2) or "renderer: Option<Renderer>" in owner.group(2):
    raise SystemExit("FAIL: Game must own the object-safe event-thread GameRendererBackend slot")
if "game.renderer = Some(Box::new(renderer));" not in game or "game.renderer = Some(renderer);" in game:
    raise SystemExit("FAIL: WGPU fallback handoff must be boxed at the backend boundary")
loading_owner = re.search(r"(?ms)(^struct Loading \{\n)(.*?)(^\})", game)
if not loading_owner or "renderer: Option<Renderer>" not in loading_owner.group(2):
    raise SystemExit("FAIL: Loading must retain its concrete WGPU fallback until event-thread handoff")
print("PASS: both ordinary frames use RenderBackend and all 5 Game loading frames carry their HUD through GameRendererBackend.")
print("PASS: Game owns an object-safe backend slot and the WGPU fallback is boxed at handoff.")
print("LIMITATION: Loading still blocks native Runtime transfer until the complete Horizon Frame graph is installed.")
