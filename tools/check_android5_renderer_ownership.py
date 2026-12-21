#!/usr/bin/env python3
"""Audit Game's concrete WGPU owner and Loading's fail-closed GLES2 Runtime boundary."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_renderer_ownership.py <horizon-source-root>")

root = Path(sys.argv[1])
game_path = root / "crates/horizon-client/src/game.rs"
launcher_path = root / "crates/horizon-client/src/android/launcher.rs"
source = game_path.read_text(encoding="utf-8")
launcher_source = launcher_path.read_text(encoding="utf-8")

launcher_field = re.findall(r"(?m)^\s*renderer:\s*Option<Renderer>,\s*$", launcher_source)
loading_factory = re.findall(r"game::loading_renderer\s*\(", launcher_source)
if len(launcher_field) != 1 or len(loading_factory) != 1:
    raise SystemExit(
        "Unexpected launcher renderer boundary: "
        f"Renderer fields={len(launcher_field)}, loading_renderer factory calls={len(loading_factory)}"
    )

game_owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", source)
loading_owner = re.search(r"(?ms)(^struct Loading \{\n)(.*?)(^\})", source)
if not game_owner or "renderer: Option<Renderer>" not in game_owner.group(2):
    raise SystemExit("Game must retain its concrete WGPU Renderer while cross-module services remain")
if "renderer: Option<Box<dyn GameRendererBackend + 'a>>" in game_owner.group(2) or "GameBackendHandle<" in game_owner.group(2):
    raise SystemExit("Game object slot was enabled before its WGPU-only service consumers were migrated")
if not loading_owner or "renderer: Option<Renderer>" not in loading_owner.group(2):
    raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")
if "gles2: Option<super::gles2_egl::Runtime>" not in loading_owner.group(2):
    raise SystemExit("Native GLES2 Runtime must remain owned by Loading until full Game integration")
if "impl GameRendererBackend for Renderer" not in source:
    raise SystemExit("The WGPU fallback does not implement GameRendererBackend")

finish_start = source.find("fn finish(&mut self, loaded: Loaded)")
finish_end = source.find("\nenum App {", finish_start)
finish = source[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
guard = finish.find("Game still lacks the complete native Frame pass graph and event-thread backend handoff")
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(renderer);")
if guard < 0 or consume < 0 or handoff < 0 or guard > consume or guard > handoff:
    raise SystemExit("Loading::finish must fail closed before consuming state or handing off the incomplete GLES2 backend")
if "game.renderer = Some(Box::new(renderer));" in finish or "self.gles2.take()" in finish:
    raise SystemExit("Loading must not transfer the native Runtime or box the concrete WGPU fallback yet")

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("All three world/dimension transitions must clear sections through GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains")

print(
    "Renderer ownership audit passed: Game retains the concrete WGPU owner; "
    "Loading retains its isolated GLES2 Runtime and the incomplete world handoff remains fail-closed."
)
