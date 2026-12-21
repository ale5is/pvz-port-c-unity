#!/usr/bin/env python3
"""Gate Game menu blur by an explicit renderer-backend capability."""
from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

game = root / "crates/horizon-client/src/game.rs"
gles2 = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
required = (game, gles2)
missing = [str(path) for path in required if not path.is_file()]
if missing:
    raise SystemExit("Missing Game menu-blur source: " + ", ".join(missing))


def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count = source.count(old)
    new_count = source.count(new)
    if new_count == 1:
        return source
    if old_count != 1 or new_count != 0:
        raise SystemExit(
            f"{label}: expected one pristine anchor or one installed form; "
            f"found pristine={old_count}, installed={new_count}"
        )
    return source.replace(old, new, 1)


game_source = game.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")

if game_source.count("fn supports_menu_blur(") not in (0, 2):
    raise SystemExit("Game menu-blur capability is partially installed or duplicated")
if gles2_source.count("fn supports_menu_blur(") not in (0, 1):
    raise SystemExit("GLES2 menu-blur capability is partially installed or duplicated")
if game_source.count("let menu_blur_supported =") not in (0, 1):
    raise SystemExit("Game menu-blur frame gate is partially installed or duplicated")

trait_anchor = """    /// Whether the backend has a reusable menu blur for this radius.
    fn has_cached_menu_blur(&self, radius: f32) -> bool;
"""
trait_method = """    /// Whether this backend can produce the menu-blur render target.
    fn supports_menu_blur(&self) -> bool;

"""
game_source = replace_once(
    game_source,
    trait_anchor,
    trait_anchor + "\n" + trait_method,
    "GameRendererBackend::supports_menu_blur declaration",
)

wgpu_anchor = """    fn has_cached_menu_blur(&self, radius: f32) -> bool {
        Renderer::has_cached_menu_blur(self, radius)
    }
"""
wgpu_method = """    fn supports_menu_blur(&self) -> bool {
        true
    }

"""
game_source = replace_once(
    game_source,
    wgpu_anchor,
    wgpu_anchor + "\n" + wgpu_method,
    "WGPU GameRendererBackend::supports_menu_blur",
)

gles2_anchor = """    fn has_cached_menu_blur(&self, _radius: f32) -> bool {
        false
    }
"""
gles2_method = """    fn supports_menu_blur(&self) -> bool {
        false
    }

"""
gles2_source = replace_once(
    gles2_source,
    gles2_anchor,
    gles2_anchor + "\n" + gles2_method,
    "GLES2 GameRendererBackend::supports_menu_blur",
)

old_menu_block = """        let menu_blur = if in_world_stationary_overlay {
            raw_menu_blur.or(Some(0.0))
        } else {
            raw_menu_blur
        };
        let menu_blur_cache = ((self.singleplayer_paused() || self.screen == Screen::Options)
            && !self.shows_panorama()
            && menu_blur.is_some())
            || in_world_stationary_overlay;
"""
new_menu_block = """        let menu_blur_supported = self.game_backend().is_some_and(|renderer| {
            GameRendererBackend::supports_menu_blur(renderer)
        });
        let menu_blur = if !menu_blur_supported {
            None
        } else if in_world_stationary_overlay {
            raw_menu_blur.or(Some(0.0))
        } else {
            raw_menu_blur
        };
        let menu_blur_cache = menu_blur_supported
            && (((self.singleplayer_paused() || self.screen == Screen::Options)
                && !self.shows_panorama()
                && menu_blur.is_some())
                || in_world_stationary_overlay);
"""
legacy_menu_block = """        let menu_blur_supported = self.renderer.as_ref().is_some_and(|renderer| {
            GameRendererBackend::supports_menu_blur(renderer)
        });
        let menu_blur = if !menu_blur_supported {
            None
        } else if in_world_stationary_overlay {
            raw_menu_blur.or(Some(0.0))
        } else {
            raw_menu_blur
        };
        let menu_blur_cache = menu_blur_supported
            && (((self.singleplayer_paused() || self.screen == Screen::Options)
                && !self.shows_panorama()
                && menu_blur.is_some())
                || in_world_stationary_overlay);
"""
if game_source.count(legacy_menu_block) == 1 and game_source.count(new_menu_block) == 0:
    game_source = game_source.replace(legacy_menu_block, new_menu_block, 1)
game_source = replace_once(
    game_source,
    old_menu_block,
    new_menu_block,
    "Game Frame menu-blur capability gate",
)

if game_source.count("fn supports_menu_blur(") != 2:
    raise SystemExit("Expected one trait declaration and one WGPU menu-blur capability")
if gles2_source.count("fn supports_menu_blur(") != 1:
    raise SystemExit("Expected one GLES2 menu-blur capability")
if game_source.count("let menu_blur_supported =") != 1:
    raise SystemExit("Expected one Game menu-blur capability gate")

gate_start = game_source.index("let menu_blur_supported =")
gate_end = game_source.index("        if !menu_blur_cache", gate_start)
gate = game_source[gate_start:gate_end]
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
    raise SystemExit("Menu blur must be disabled before cache/skip-world decisions on unsupported backends")
if "let menu_blur_cache = ((" in gate:
    raise SystemExit("Menu blur cache must be gated by backend capability")

for path, original, updated in (
    (game, game.read_text(encoding="utf-8"), game_source),
    (gles2, gles2.read_text(encoding="utf-8"), gles2_source),
):
    if updated != original:
        path.write_text(updated, encoding="utf-8", newline="")

print("Installed explicit WGPU/GLES2 menu-blur capability and fail-closed frame fallback.")
