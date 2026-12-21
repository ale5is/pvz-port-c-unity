#!/usr/bin/env python3
"""Verify Android display scaling uses only the backend-neutral Game contract."""
from __future__ import annotations

import argparse
from pathlib import Path
import re


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()


def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"FAIL: missing {path}")
    return path.read_text(encoding="utf-8")


def require(text: str, marker: str, label: str, count: int = 1) -> None:
    actual = text.count(marker)
    if actual != count:
        raise SystemExit(f"FAIL: {label}: expected {count} occurrences, found {actual}: {marker!r}")


def reject(text: str, marker: str, label: str) -> None:
    if marker in text:
        raise SystemExit(f"FAIL: {label}: forbidden marker {marker!r}")


def function_body(text: str, anchor: str, label: str) -> str:
    start = text.find(anchor)
    if start < 0:
        raise SystemExit(f"FAIL: {label}: missing function anchor {anchor!r}")
    brace = text.find("{", start + len(anchor))
    if brace < 0:
        raise SystemExit(f"FAIL: {label}: missing function body")
    depth = 0
    in_string = False
    escaped = False
    for index in range(brace, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise SystemExit(f"FAIL: {label}: unterminated function body")


game = read("crates/horizon-client/src/game.rs")
display = read("crates/horizon-client/src/android/display.rs")
android_input = read("crates/horizon-client/src/game/android_input.rs")
launcher = read("crates/horizon-client/src/android/launcher.rs")

require(game, "pub(crate) trait GameRendererBackend:", "GameRendererBackend visibility")
reject(game, "\ntrait GameRendererBackend:", "private GameRendererBackend declaration")

apply = function_body(display, "pub fn apply<R>(", "display::apply")
for marker, label in (
    ("R: crate::game::GameRendererBackend + ?Sized", "unsized/object-safe backend bound"),
    ("RenderBackend::<horizon_client_render::frame::Frame<'_>>::is_suspended(renderer)", "inherited suspension capability"),
    ("crate::game::GameRendererBackend::screen_size(renderer)", "backend framebuffer dimensions"),
    ("RenderBackend::<horizon_client_render::frame::Frame<'_>>::resize(\n            renderer, size[0], size[1],\n        );", "inherited resize dispatch"),
):
    require(apply, marker, label)
for marker in (
    "horizon_client::gfx::Renderer",
    "config",
    ".suspended",
    "suspend_surface",
    "recreate_surface",
    "release_surface",
    "suspend(",
    "recreate(",
    "release(",
    "EGL",
    "resume(",
):
    reject(apply, marker, "display::apply")
if re.search(r"\bRenderer\b", apply):
    raise SystemExit("FAIL: display::apply retains a concrete Renderer type reference")

game_scale = function_body(
    android_input,
    "pub(crate) fn android_apply_display_scale(&mut self)",
    "Game android_apply_display_scale",
)
require(game_scale, "if let (Some(window), Some(renderer)) = (&self.window, &mut self.renderer)", "Game None guard")
require(game_scale, "let renderer: &mut dyn super::GameRendererBackend = renderer;", "Game trait-object coercion")
require(game_scale, "crate::display::apply(window, renderer)", "Game apply dispatch")
require(game_scale, "crate::display::set_scale(crate::display::RenderScale::default());", "Game reset-scale-on-error policy")
require(game_scale, 'log::warn!("Android display scale: {error}");', "Game warning-on-error policy")

launcher_loop = function_body(launcher, "fn about_to_wait(&mut self, events: &ActiveEventLoop)", "Launcher about_to_wait")
launcher_call = "crate::display::apply(window, renderer)"
require(launcher_loop, launcher_call, "Launcher apply dispatch")
launcher_at = launcher_loop.index(launcher_call)
launcher_context = launcher_loop[max(0, launcher_at - 180):launcher_at + 280]
require(launcher_context, "if let (Some(window), Some(renderer)) = (&self.window, &mut self.renderer)", "Launcher None guard")
require(launcher_context, "crate::display::set_scale(crate::display::RenderScale::default());", "Launcher reset-scale-on-error policy")
if "self.fail(error);" not in launcher_context:
    raise SystemExit("FAIL: Launcher fail-on-error policy is missing from the display error branch")

loading_start = game.find("struct Loading {")
if loading_start < 0:
    raise SystemExit("FAIL: missing Loading owner")
loading_loop = function_body(game[loading_start:], "fn about_to_wait(&mut self, event_loop: &ActiveEventLoop)", "Loading about_to_wait")
loading_call = "let _ = crate::display::apply(w, r);"
require(loading_loop, loading_call, "Loading intentionally ignored error policy")
loading_at = loading_loop.index(loading_call)
loading_context = loading_loop[max(0, loading_at - 160):loading_at + 100]
require(loading_context, "if let (Some(w), Some(r)) = (&self.window, &mut self.renderer)", "Loading None guard")
reject(loading_context, "if let Err", "Loading intentionally ignored error policy")

require(android_input, "crate::display::apply(window, renderer)", "Game caller count")
require(launcher, "crate::display::apply(window, renderer)", "Launcher caller count")
require(game, "crate::display::apply(w, r)", "Loading caller count")

expected_callers = {
    "game/android_input.rs": 1,
    "android/launcher.rs": 1,
    "game.rs": 1,
}
actual_callers: dict[str, int] = {}
source_root = root / "crates/horizon-client/src"
for path in source_root.rglob("*.rs"):
    count = path.read_text(encoding="utf-8").count("crate::display::apply(")
    if count:
        actual_callers[path.relative_to(source_root).as_posix()] = count
if actual_callers != expected_callers:
    raise SystemExit(
        "FAIL: display::apply caller inventory changed: "
        f"expected {expected_callers}, found {actual_callers}"
    )

print("PASS: Android display scaling dispatches through the object-safe Game backend; all three callers preserve guards and error policies.")
