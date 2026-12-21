#!/usr/bin/env python3
"""Route Game's detailed-GPU-timing toggle through its renderer backend."""
from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
gles2 = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
for path in (game, gles2):
    if not path.is_file():
        raise SystemExit("Missing detailed GPU timing backend source: " + str(path))

source = game.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")
old = """        if let Some(renderer) = &mut self.renderer {
            renderer.set_detailed_gpu_timing(
                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,
            );
        }
"""
new = """        if let Some(renderer) = &mut self.renderer {
            GameRendererBackend::set_detailed_gpu_timing(
                renderer,
                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,
            );
        }
"""

active_old = """        if let Some(renderer) = &mut self.renderer {
            renderer.set_detailed_gpu_timing(
                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,
            );
        }
"""
active_new = """        if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {
            GameRendererBackend::set_detailed_gpu_timing(
                renderer,
                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,
            );
        }
"""
active_compact = (
    "        if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {\n"
    "            GameRendererBackend::set_detailed_gpu_timing(renderer,"
    " \n"
    "                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,\n"
    "            );\n"
    "        }\n"
)

if source.count(active_new) == 1:
    pass
elif source.count(active_compact) == 1:
    source = source.replace(active_compact, active_new, 1)
elif source.count(new) == 1:
    source = source.replace(new, active_new, 1)
elif source.count(active_old) == 1:
    source = source.replace(active_old, active_new, 1)
elif source.count(old) == 1:
    source = source.replace(old, new, 1)
else:
        raise SystemExit(
            "Game::idle detailed-GPU-timing call must have exactly one pristine or installed form; "
            f"found pristine={source.count(old)}, installed={source.count(new)}, active={source.count(active_new)}"
        )

trait_start = source.find("pub(crate) trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
gles2_start = gles2_source.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Detailed GPU timing capability must be installed before its Game callsite migration")
trait = source[trait_start:trait_end]
wgpu_impl = source[wgpu_start:wgpu_end]
gles2_impl = gles2_source[gles2_start:]
if trait.count("fn set_detailed_gpu_timing(&mut self, enabled: bool);") != 1:
    raise SystemExit("GameRendererBackend must declare detailed GPU timing exactly once")
if wgpu_impl.count("Renderer::set_detailed_gpu_timing(self, enabled);") != 1:
    raise SystemExit("WGPU must preserve its existing detailed GPU timing behavior")
if gles2_impl.count("fn set_detailed_gpu_timing(&mut self, _enabled: bool)") != 1:
    raise SystemExit("GLES2 must keep detailed GPU timing explicitly unsupported")

idle_start = source.find("pub(super) fn idle(")
idle_end = source.find("\n    }", idle_start)
if idle_start < 0 or idle_end < 0:
    raise SystemExit("Could not isolate Game::idle after detailed GPU timing migration")
idle = source[idle_start:idle_end]
if (idle.count("GameRendererBackend::set_detailed_gpu_timing(") != 1
        or "renderer.set_detailed_gpu_timing(" in idle
        or "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)" not in idle):
    raise SystemExit("Game::idle must dispatch detailed GPU timing only through GameRendererBackend")

game.write_text(source, encoding="utf-8", newline="")
print("Routed Game::idle detailed GPU timing through GameRendererBackend; WGPU behavior and GLES2 no-op remain explicit.")
