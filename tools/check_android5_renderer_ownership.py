#!/usr/bin/env python3
"""Audit concrete desktop WGPU ownership and the single-owner Android GLES2 handoff."""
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
    raise SystemExit("Loading must own the native GLES2 Runtime before its one-time Game handoff")
if "impl GameRendererBackend for Renderer" not in source:
    raise SystemExit("The WGPU fallback does not implement GameRendererBackend")

finish_start = source.find("fn finish(&mut self, loaded: Loaded)")
finish_end = source.find("\nenum App {", finish_start)
finish = source[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
preflight = finish.find("Gles2GameBackend::initialize_runtime_world_assets(")
consume = finish.find("self.options.take()")
start_game = finish.find("start_game(")
runtime_take = finish.find("self.gles2.take()")
native_handoff = finish.find("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))")
desktop_handoff = finish.find("game.renderer = renderer;")
if not (0 <= preflight < consume < start_game < runtime_take < native_handoff):
    raise SystemExit("Loading::finish must preflight assets and transfer its existing EGL Runtime only after start_game returns")
if "game.renderer = None;" not in finish or desktop_handoff < 0 or "game.renderer = Some(renderer);" in finish:
    raise SystemExit("Android must own GLES2 only; desktop must retain the concrete optional WGPU Renderer")
if '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' not in finish:
    raise SystemExit("Desktop WGPU owner assignment must remain cfg-isolated")
if '#[cfg(not(target_os = "android"))]\n        {' in finish:
    raise SystemExit("Shared Loading -> Game startup must not remain inside the desktop-only WGPU block")

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("All three world/dimension transitions must clear sections through GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains")

print(
    "Renderer ownership audit passed: Game retains the concrete WGPU owner; "
    "Android receives the unique event-thread GLES2 Runtime after start_game; desktop WGPU remains unchanged."
)
