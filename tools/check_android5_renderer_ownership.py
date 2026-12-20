#!/usr/bin/env python3
"""Audit boxed Game renderer ownership and the event-thread GLES2 Runtime handoff."""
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
if not game_owner or "renderer: Option<Box<dyn GameRendererBackend>>" not in game_owner.group(2):
    raise SystemExit("Game must own the boxed WGPU/GLES2 GameRendererBackend")
if not loading_owner or "renderer: Option<Renderer>" not in loading_owner.group(2):
    raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")
if "gles2: Option<super::gles2_egl::Runtime>" not in loading_owner.group(2):
    raise SystemExit("Loading must retain the thread-affine GLES2 Runtime until finish transfers it")
if "impl GameRendererBackend for Renderer" not in source:
    raise SystemExit("The WGPU fallback does not implement GameRendererBackend")

finish_start = source.find("fn finish(&mut self, loaded: Loaded)")
finish_end = source.find("\nenum App {", finish_start)
finish = source[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
runtime_take = finish.find("self.gles2.take()")
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(renderer);")
guard = finish.find("Game still lacks the complete native Frame pass graph")
if (runtime_take < 0 or consume < 0 or handoff < 0 or runtime_take > handoff
        or "let renderer: Box<dyn GameRendererBackend>" not in finish
        or guard < 0 or guard > runtime_take or guard > consume
        or "renderer.wait_idle();" not in finish
        or "renderer.suspend_surface();" not in finish
        or "RenderBackend::recreate_surface(previous)" not in finish
        or "drop(backend);" not in finish
        or finish.find("drop(backend);") > finish.find("Box::new(build_wgpu_renderer!())")
        or "drop(self.prepared_renderer.take())" not in finish):
    raise SystemExit("Loading::finish must keep the staged Runtime transfer behind the fail-closed Frame-graph guard")

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("All three world/dimension transitions must clear sections through GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains")

print(
    "Renderer ownership audit passed: Game owns the boxed WGPU/GLES2 backend; "
    "Loading retains its existing GLES2 Runtime behind the fail-closed Frame-graph guard and keeps its WGPU fallback."
)
