#!/usr/bin/env python3
"""Check that audited Game framebuffer queries use the backend-neutral API."""
import argparse
from pathlib import Path
import re


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game_dir = root / "crates/horizon-client/src/game"


def source(name: str) -> str:
    path = game_dir / f"{name}.rs"
    if not path.is_file():
        raise SystemExit(f"FAIL: missing {path}")
    return path.read_text(encoding="utf-8")


def require(text: str, marker: str, label: str, count: int = 1) -> None:
    actual = text.count(marker)
    if actual != count:
        raise SystemExit(f"FAIL: {label}: expected {count} occurrences, found {actual}")


def reject(text: str, marker: str, label: str) -> None:
    if marker in text:
        raise SystemExit(f"FAIL: {label} retains direct WGPU dimensions: {marker}")


def require_at_least(text: str, marker: str, label: str) -> None:
    if marker not in text:
        raise SystemExit(f"FAIL: {label}: expected preserved fallback {marker!r}")


def function_body(text: str, anchor: str, label: str) -> str:
    start = text.find(anchor)
    if start < 0:
        raise SystemExit(f"FAIL: {label}: missing function {anchor!r}")
    next_function = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", text[start + len(anchor):])
    end = start + len(anchor) + next_function.start() if next_function else len(text)
    return text[start:end]


game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
require(game, "|r| GameRendererBackend::screen_size(r),", "Game::capture")
require(game, "GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height)", "Android touch viewport")
require(game, "HudBatch::new(GameRendererBackend::screen_size(renderer))", "loading overlays", 4)
require(game, ".map(|r| GameRendererBackend::screen_size(r))", "render touch viewport")
reject(game, "|r| [r.config.width, r.config.height],", "Game::capture")
reject(game, "winit::dpi::PhysicalSize::new(r.config.width, r.config.height)", "Android touch viewport")
reject(game, "HudBatch::new([renderer.config.width, renderer.config.height])", "loading overlays")

expected = {
    "agent": 2, "android_input": 1, "block_editor": 2, "chat": 4,
    "command_blocks": 1, "debug_options": 2, "loom": 1, "mount_menu": 1,
    "native_hooks": 2, "native_panel": 1, "options": 5, "pad_menu": 1,
    "recipe_book": 1, "remote": 1, "saving": 1, "screens": 3,
    "station_control": 1, "stations": 2, "trading": 1, "tweaks": 1,
}
for name, count in expected.items():
    text = source(name)
    require(
        text, "super::GameRendererBackend::screen_size(",
        f"game/{name}.rs backend framebuffer calls", count,
    )
    if name == "android_input":
        # android_performance_context intentionally reports WGPU surface
        # telemetry. It is outside this viewport migration and may retain the
        # concrete config fields; verify only the targeted touch callsite.
        reject(
            text,
            "PhysicalSize::new(r.config.width, r.config.height)",
            "android_input touch viewport",
        )
        continue
    reject(text, ".config.width", f"game/{name}.rs")
    reject(text, ".config.height", f"game/{name}.rs")

# These are the exact pre-migration fallbacks: backend absence must keep the
# original default, early return, or window-size fallback at each callsite.
require(source("block_editor"), "map_or([1, 1], |r| super::GameRendererBackend::screen_size(r))", "block editor no-renderer fallback", 2)
require(source("chat"), "map_or([1280, 720], |r| super::GameRendererBackend::screen_size(r))", "chat layout fallback")
require(source("chat"), "map_or(720.0, |r|", "chat height fallbacks", 2)
require(source("chat"), "map_or(1280.0, |r|", "chat width fallback")
require(source("command_blocks"), "map_or([1, 1], |r| super::GameRendererBackend::screen_size(r))", "command-block click fallback")
require(source("screens"), "map_or([1, 1], |r| super::GameRendererBackend::screen_size(r))", "pause/death click fallbacks", 3)
require(source("agent"), '.ok_or("no renderer yet")?', "agent operation missing-renderer errors", 2)
require(source("station_control"), '.ok_or("no renderer yet")?', "station-control missing-renderer error")
remote_click_body = function_body(source("remote"), "pub(super) fn remote_click(", "remote_click")
require_at_least(remote_click_body, "else {\n            return;\n        };", "remote click early return")
require(source("pad_menu"), ".or_else(|| {\n                self.window.as_ref().map", "pad-menu window-size fallback")
options_text = source("options")
gui_fallbacks = options_text.count("map_or([1280, 720], |r| super::GameRendererBackend::screen_size(r))")
gui_fallbacks += options_text.count("map_or([1280, 720], |renderer| super::GameRendererBackend::screen_size(renderer))")
if gui_fallbacks != 1:
    raise SystemExit(f"FAIL: options GUI-size fallback: expected 1, found {gui_fallbacks}")
input_fallbacks = options_text.count("map_or([1280, 720], |r| {")
input_fallbacks += options_text.count("map_or([1280, 720], |renderer| {")
if input_fallbacks != 4:
    raise SystemExit(f"FAIL: options input defaults: expected 4, found {input_fallbacks}")
require(source("debug_options"), "map_or([1280, 720], |r|", "debug GUI-scale default")
require(source("debug_options"), "map_or([w as u32, h as u32], |r|", "debug overlay input-size default")
require_at_least(source("loom"), "else {\n            return;\n        };", "loom drag early return")
require_at_least(source("trading"), "else {\n            return;\n        };", "merchant drag early return")
require_at_least(source("stations"), "else {\n            return true;\n        };", "station click consumed without renderer")
require_at_least(source("stations"), "else {\n            return;\n        };", "station drag early return")
require_at_least(source("mount_menu"), "else {\n            return true;\n        };", "mount click consumed without renderer")
require_at_least(source("tweaks"), "else {\n            return false;\n        };", "sort click ignored without renderer")
require(source("recipe_book"), "let r = self.renderer.as_ref()?;", "recipe book Option propagation")
require(source("native_panel"), "let r = self.renderer.as_ref()?;", "browser panel Option propagation")
require(source("native_hooks"), "let renderer = self.renderer.as_ref()?;", "native screen view Option propagation")
require(source("native_hooks"), "let r = self.renderer.as_ref()?;", "native screen hit-test Option propagation")
require(source("saving"), "let Some(renderer) = &mut self.renderer else {\n            return Ok(());\n        };", "saving screen no-renderer success")
require(game, "|| window.inner_size().into(),", "Game capture window-size fallback")
require(game, "else if let Some(w) = self.window.as_ref() {\n                w.inner_size()\n            } else {\n                return;\n            };", "Game touch window-size fallback")
render_body = function_body(game, "fn render(&mut self) -> Result<bool>", "Game::render")
require(render_body, "else {\n            return Ok(false);\n        };", "Game render fail-closed without renderer")
frame_dispatches = render_body.count("render_game_frame(")
if frame_dispatches not in (0, 6):
    raise SystemExit(f"FAIL: Game render frame dispatches: expected pristine 0 or ordered-chain 6, found {frame_dispatches}")
require(
    render_body,
    "self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),",
    "Game render_game_frame framebuffer arguments",
    frame_dispatches,
)
reject(
    render_body,
    "self.settings.extras.fullbright, renderer.screen_size(),",
    "Game render_game_frame framebuffer arguments",
)

print("PASS: audited Game screen-size callsites use GameRendererBackend and preserve Option fallbacks.")
