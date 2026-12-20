from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

game_path = root / "crates/horizon-client/src/game.rs"
gles2_path = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
for path in (game_path, gles2_path):
    if not path.is_file():
        raise SystemExit("Missing Game menu-blur source: " + str(path))

game = game_path.read_text(encoding="utf-8")
gles2 = gles2_path.read_text(encoding="utf-8")

if game.count("fn supports_menu_blur(") != 2:
    raise SystemExit("Expected one GameRendererBackend declaration and one WGPU implementation")
trait_start = game.index("pub(crate) trait GameRendererBackend:")
trait_end = game.index("impl GameRendererBackend for Renderer {", trait_start)
trait = game[trait_start:trait_end]
if "fn supports_menu_blur(&self) -> bool;" not in trait:
    raise SystemExit("GameRendererBackend must expose menu-blur support explicitly")

wgpu_start = game.index("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\nimpl ", wgpu_start + 1)
wgpu = game[wgpu_start:wgpu_end if wgpu_end >= 0 else len(game)]
if wgpu.count("""    fn supports_menu_blur(&self) -> bool {
        true
    }
""") != 1:
    raise SystemExit("WGPU must retain menu blur support")

if gles2.count("fn supports_menu_blur(") != 1:
    raise SystemExit("Expected exactly one GLES2 menu-blur capability implementation")
gles2_start = gles2.index("impl GameRendererBackend for Gles2GameBackend {")
gles2_impl = gles2[gles2_start:]
if gles2_impl.count("""    fn supports_menu_blur(&self) -> bool {
        false
    }
""") != 1:
    raise SystemExit("GLES2 must report menu blur unsupported until its blur pass exists")

if game.count("let menu_blur_supported = self.game_backend().is_some_and(|renderer| {") != 1:
    raise SystemExit("Game must derive menu blur from the active backend capability")
gate_start = game.index("let menu_blur_supported =")
gate_end = game.index("        if !menu_blur_cache", gate_start)
gate = game[gate_start:gate_end]
ordered = (
    "let menu_blur_supported = self.game_backend().is_some_and(|renderer| {",
    "GameRendererBackend::supports_menu_blur(renderer)",
    "let menu_blur = if !menu_blur_supported {",
    "            None",
    "let menu_blur_cache = menu_blur_supported",
    "|| in_world_stationary_overlay);",
)
positions = [gate.find(marker) for marker in ordered]
if any(position < 0 for position in positions) or positions != sorted(positions):
    raise SystemExit("Unsupported GLES2 must suppress menu_blur before cache and skip-world decisions")
if "let menu_blur_cache = ((" in gate:
    raise SystemExit("Menu blur cache must be gated by backend capability")

if "GameRendererBackend::has_cached_menu_blur(renderer, r)" not in game:
    raise SystemExit("WGPU cached-menu-blur lookup must remain available")
if "GameRendererBackend::invalidate_menu_blur(renderer);" not in game:
    raise SystemExit("Existing menu-blur invalidation must remain routed through the backend")

print("Game menu-blur capability, WGPU parity, GLES2 fallback and Frame cache gating: PASS")
