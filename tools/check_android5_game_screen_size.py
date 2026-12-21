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
require(
    function_body(game, "fn capture(", "Game::capture"),
    "|r| GameRendererBackend::screen_size(r),",
    "Game::capture",
)
require(game, "GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height)", "Android touch viewport")
require(game, "HudBatch::new(GameRendererBackend::screen_size(renderer))", "loading overlays", 4)
draw_body = function_body(game, "fn draw(&mut self)", "Game::draw")
require(
    draw_body,
    ".map(|renderer| GameRendererBackend::screen_size(renderer))",
    "Game draw viewport",
)
reject(draw_body, ".map(|renderer| renderer.screen_size())", "Game draw concrete renderer accessor")
reject(game, ".config.width", "Game parent framebuffer dimensions")
reject(game, ".config.height", "Game parent framebuffer dimensions")
require(
    function_body(game, "fn render(&mut self) -> Result<bool>", "Game::render"),
    ".map(|r| GameRendererBackend::screen_size(r))",
    "render touch viewport",
)
reject(game, "|r| [r.config.width, r.config.height],", "Game::capture")
reject(game, "winit::dpi::PhysicalSize::new(r.config.width, r.config.height)", "Android touch viewport")
reject(game, "HudBatch::new([renderer.config.width, renderer.config.height])", "loading overlays")

expected = {
    "agent": 2, "android_input": 1, "block_editor": 2, "chat": 4,
    "command_blocks": 1, "debug_options": 2, "loom": 1, "mount_menu": 1,
    "native_hooks": 2, "native_panel": 1, "options": 5, "pad_menu": 1,
    "recipe_book": 1, "remote": 1, "saving": 1, "screens": 3,
    "station_control": 1, "stations": 2, "trading": 1, "tweaks": 1,
    "startup_menu": 2,
}
for name, count in expected.items():
    text = source(name)
    require(
        text, "super::GameRendererBackend::screen_size(",
        f"game/{name}.rs backend framebuffer calls", count,
    )
    if name == "android_input":
        # android_performance_context intentionally reports WGPU surface
        # telemetry. It remains the sole child-module direct-read exception.
        require(text, '"surface":[r.config.width,r.config.height]', "android_input WGPU surface telemetry")
        reject(
            text,
            "PhysicalSize::new(r.config.width, r.config.height)",
            "android_input touch viewport",
        )
        if text.count(".config.width") != 1 or text.count(".config.height") != 1:
            raise SystemExit("FAIL: android_input must retain only its single WGPU surface telemetry dimension pair")
        continue
    reject(text, ".config.width", f"game/{name}.rs")
    reject(text, ".config.height", f"game/{name}.rs")

control = source("control")
if "renderer_diagnostics = self.renderer.as_ref().map(|r| super::GameRendererBackend::diagnostics(r));" in control:
    require(control, '"size": d.size,', "control status backend diagnostics framebuffer size")
    require(control, "super::GameRendererBackend::screen_size(", "control backend framebuffer calls", 0)
else:
    # The clean upstream patcher chain has not moved this status payload to
    # RendererDiagnostics yet. Its intermediate contract is one backend size
    # call, which a later metrics migration may replace with d.size.
    require(control, "super::GameRendererBackend::screen_size(", "control backend framebuffer calls", 1)
    reject(control, ".config.width", "control backend framebuffer dimensions")
    reject(control, ".config.height", "control backend framebuffer dimensions")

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

# Parent Game input, menu, loading and draw callsites are backend-owned dimensions.
parent_callsites = {
    "Game::search_tab_hotbar_key": ("fn search_tab_hotbar_key(", ".map(|r| GameRendererBackend::screen_size(r))", 1),
    "Game::inventory_hotkey": ("fn inventory_hotkey(", ".map(|r| GameRendererBackend::screen_size(r))", 1),
    "Game::inventory_pick_key": ("fn inventory_pick_key(", ".map(|r| GameRendererBackend::screen_size(r))", 1),
    "Game::inventory_drag_move": ("fn inventory_drag_move(", "HudBatch::new(GameRendererBackend::screen_size(r))", 1),
    "Game::inventory_target": ("fn inventory_target(", "HudBatch::new(GameRendererBackend::screen_size(r))", 1),
    "Game::click_inventory": ("fn click_inventory(", ".map(|r| GameRendererBackend::screen_size(r))", 1),
    "Game::click_creative": ("fn click_creative(", ".map(|r| GameRendererBackend::screen_size(r))", 1),
    "Game::handle_window_event": ("pub(super) fn handle_window_event(", "GameRendererBackend::screen_size(r)", 8),
    "Game::draw": ("fn draw(&mut self)", ".map(|renderer| GameRendererBackend::screen_size(renderer))", 1),
}
for label, (anchor, marker, count) in parent_callsites.items():
    require(function_body(game, anchor, label), marker, label, count)
render_body = function_body(game, "fn render(&mut self) -> Result<bool>", "Game::render")
require(render_body, "HudBatch::new(GameRendererBackend::screen_size(renderer))", "Game render Loading overlays", 4)
event_body = function_body(game, "pub(super) fn handle_window_event(", "Game::handle_window_event")
require(
    event_body,
    "{ let [width, height] = GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height) }",
    "window-event Android touch PhysicalSize",
)
require(event_body, "HudBatch::new(GameRendererBackend::screen_size(r))", "window-event cursor viewports", 2)
require(event_body, ".map(|r| GameRendererBackend::screen_size(r))", "window-event title/book/sign viewports", 3)
require(
    event_body,
    ".map_or([1, 1], |r| GameRendererBackend::screen_size(r))",
    "window-event advancement/stats viewports",
    2,
)
require(event_body, "GameRendererBackend::screen_size(r)", "window-event total backend size reads", 8)
reject(game, ".config.width", "Game parent framebuffer accessors")
reject(game, ".config.height", "Game parent framebuffer accessors")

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
