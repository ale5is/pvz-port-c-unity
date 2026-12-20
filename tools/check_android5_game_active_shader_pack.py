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
        raise SystemExit("Missing active shader-pack source: " + str(path))

game = paths["game"].read_text(encoding="utf-8")
gles2 = paths["gles2"].read_text(encoding="utf-8")
packs = paths["packs"].read_text(encoding="utf-8")
trait_start = game.find("pub(crate) trait GameRendererBackend:")
trait_end = game.find("\n}\n", trait_start)
wgpu_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\n}\n", wgpu_start)
gles2_start = gles2.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Missing GameRendererBackend active shader-pack implementation")

trait = game[trait_start:trait_end]
wgpu = game[wgpu_start:wgpu_end]
native = gles2[gles2_start:]
if trait.count("fn has_active_shader_pack(&self) -> bool;") != 1:
    raise SystemExit("GameRendererBackend active shader-pack declaration missing or duplicated")
if wgpu.count("Renderer::has_active_shader_pack(self)") != 1:
    raise SystemExit("WGPU must preserve its existing active shader-pack state")
if native.count("fn has_active_shader_pack(&self) -> bool {\n        false\n    }") != 1:
    raise SystemExit("GLES2 must report no active WGPU shader pack")

call = "super::GameRendererBackend::has_active_shader_pack(renderer)"
if packs.count(call) != 2 or "renderer.has_active_shader_pack()" in packs:
    raise SystemExit("Both active shader-pack state queries must use GameRendererBackend")
if packs.count("if super::GameRendererBackend::shader_packs_supported(renderer) {") < 2:
    raise SystemExit("Active shader-pack state queries must remain behind the existing support gate")

print("PASS: both active shader-pack queries use the backend contract; WGPU state is preserved and GLES2 returns false.")
