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
        raise SystemExit("Missing detailed GPU timing backend source: " + str(path))

game = game_path.read_text(encoding="utf-8")
gles2 = gles2_path.read_text(encoding="utf-8")
trait_start = game.find("pub(crate) trait GameRendererBackend:")
trait_end = game.find("\n}\n", trait_start)
wgpu_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\n}\n", wgpu_start)
gles2_start = gles2.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Missing GameRendererBackend detailed GPU timing contract")

trait = game[trait_start:trait_end]
wgpu = game[wgpu_start:wgpu_end]
native = gles2[gles2_start:]
if trait.count("fn set_detailed_gpu_timing(&mut self, enabled: bool);") != 1:
    raise SystemExit("GameRendererBackend detailed GPU timing declaration is missing or duplicated")
if wgpu.count("Renderer::set_detailed_gpu_timing(self, enabled);") != 1:
    raise SystemExit("WGPU detailed GPU timing must continue forwarding the requested state")
if native.count("fn set_detailed_gpu_timing(&mut self, _enabled: bool)") != 1:
    raise SystemExit("GLES2 must explicitly leave detailed GPU timestamp collection unsupported")

idle_start = game.find("pub(super) fn idle(")
idle_end = game.find("\n    }", idle_start)
if idle_start < 0 or idle_end < 0:
    raise SystemExit("Could not isolate Game::idle")
idle = game[idle_start:idle_end]
call = """GameRendererBackend::set_detailed_gpu_timing(
                renderer,
                crate::performance::active() || crate::device_runtime::preferences().gpu_profile,
            );"""
if (idle.count(call) != 1 or "renderer.set_detailed_gpu_timing(" in idle
        or "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)" not in idle):
    raise SystemExit("Game::idle still calls the concrete WGPU timing setter")

print("PASS: Game::idle uses the neutral capability; WGPU timing is preserved and GLES2 remains a no-op.")
