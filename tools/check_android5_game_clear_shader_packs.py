from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
paths = {
    "game": root / "crates/horizon-client/src/game.rs",
    "gles2": root / "crates/horizon-client/src/android/gles2_game_backend.rs",
    "packs": root / "crates/horizon-client/src/game/shader_packs.rs",
}
for path in paths.values():
    if not path.is_file():
        raise SystemExit("Missing shader-pack cleanup source: " + str(path))

game = paths["game"].read_text(encoding="utf-8")
gles2 = paths["gles2"].read_text(encoding="utf-8")
packs = paths["packs"].read_text(encoding="utf-8")
trait_start = game.find("pub(crate) trait GameRendererBackend:")
trait_end = game.find("\n}\n", trait_start)
wgpu_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\n}\n", wgpu_start)
gles2_start = gles2.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Missing GameRendererBackend shader-pack cleanup implementation")

trait = game[trait_start:trait_end]
wgpu = game[wgpu_start:wgpu_end]
native = gles2[gles2_start:]
if trait.count("fn clear_shader_packs(&mut self);") != 1:
    raise SystemExit("GameRendererBackend clear_shader_packs declaration missing or duplicated")
if wgpu.count("Renderer::drop_shader_packs(self);") != 1:
    raise SystemExit("WGPU must retain its existing shader-pack cleanup behavior")
if native.count("fn clear_shader_packs(&mut self) {") != 1:
    raise SystemExit("GLES2 must explicitly implement the unsupported cleanup capability")
if native.count("GLES2 never installs WGPU shader-pack pipelines.") != 1:
    raise SystemExit("GLES2 shader-pack cleanup no-op must document the absent WGPU state")

call = "super::GameRendererBackend::clear_shader_packs(renderer);"
if packs.count(call) != 2 or "renderer.drop_shader_packs();" in packs:
    raise SystemExit("Both shader-pack cleanup callsites must dispatch through GameRendererBackend")
if packs.count("if super::GameRendererBackend::shader_packs_supported(renderer) {") < 2:
    raise SystemExit("Shader-pack cleanup must remain guarded by the existing backend support gate")

print("PASS: both shader-pack cleanup calls use the backend contract; WGPU cleanup is preserved and GLES2 remains unsupported.")
