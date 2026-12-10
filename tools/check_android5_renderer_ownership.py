#!/usr/bin/env python3
"""Audit the deliberately small set of remaining game-to-wgpu ownership leaks."""
import collections
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_renderer_ownership.py <horizon-source-root>")

root = Path(sys.argv[1])
game = root / "crates/horizon-client/src/game.rs"
launcher = root / "crates/horizon-client/src/android/launcher.rs"
source = game.read_text(encoding="utf-8")
launcher_source = launcher.read_text(encoding="utf-8")

# The launcher creates the loading renderer before Game exists. Audit this
# independent owner too, so a Game-only check cannot miss a second surface.
launcher_field = re.findall(r"(?m)^\s*renderer:\s*Option<Renderer>,\s*$", launcher_source)
loading_factory = re.findall(r"game::loading_renderer\s*\(", launcher_source)
if len(launcher_field) != 1 or len(loading_factory) != 1:
    raise SystemExit(
        "Unexpected launcher renderer boundary: "
        f"Renderer fields={len(launcher_field)}, "
        f"loading_renderer factory calls={len(loading_factory)}"
    )

game_owner = re.search(r"(?ms)(^struct Game<'a> \\{\\n)(.*?)(^\\})", source)
loading_owner = re.search(r"(?ms)(^struct Loading \\{\\n)(.*?)(^\\})", source)
if not game_owner or "renderer: Option<Renderer>" not in game_owner.group(2):
    raise SystemExit("Game must retain concrete WGPU state while existing game modules still use WGPU-specific fields and methods")
if "GameBackendHandle<" in game_owner.group(2) or "renderer: Option<Box<dyn GameRendererBackend" in game_owner.group(2):
    raise SystemExit("Game renderer was erased behind an incomplete backend trait object")
if not loading_owner or "gles2: Option<super::gles2_egl::Runtime>" not in loading_owner.group(2):
    raise SystemExit("Native GLES2 Runtime must remain owned by Loading until full Game integration")
finish_start = source.find("fn finish(&mut self, loaded: Loaded)")
finish_end = source.find("\\nenum App {", finish_start)
finish = source[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
guard = finish.find("Game still lacks the complete native Frame pass graph and event-thread backend handoff")
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(renderer);")
if guard < 0 or consume < 0 or handoff < 0 or guard > consume or guard > handoff:
    raise SystemExit("Loading::finish must fail closed before consuming state or handing WGPU to Game")

print(
    "Renderer ownership audit passed: Game retains concrete WGPU state for its remaining legacy call sites; "
    "the GLES2 Runtime stays in Loading and the incomplete world handoff remains fail-closed."
)
