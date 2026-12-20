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
        raise SystemExit("Missing shader-pack dimension source: " + str(path))

game = paths["game"].read_text(encoding="utf-8")
gles2 = paths["gles2"].read_text(encoding="utf-8")
packs = paths["packs"].read_text(encoding="utf-8")
trait_start = game.find("pub(crate) trait GameRendererBackend:")
trait_end = game.find("\n}\n", trait_start)
wgpu_start = game.find("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\n}\n", wgpu_start)
gles2_start = gles2.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Missing GameRendererBackend shader-pack dimension implementation")

trait = game[trait_start:trait_end]
wgpu = game[wgpu_start:wgpu_end]
native = gles2[gles2_start:]
if trait.count("fn shader_pack_dimension(&self) -> Option<i32>;") != 1:
    raise SystemExit("GameRendererBackend shader-pack dimension declaration missing or duplicated")
if wgpu.count("Renderer::shader_pack_dimension(self)") != 1:
    raise SystemExit("WGPU must preserve Renderer::shader_pack_dimension unchanged")
if native.count("fn shader_pack_dimension(&self) -> Option<i32> {\n        None\n    }") != 1:
    raise SystemExit("GLES2 must explicitly report no WGPU shader-pack dimension")

old_call = ".is_some_and(|r| r.shader_pack_dimension() != Some(dimension))"
new_call = ".is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))"
if packs.count(new_call) != 1 or old_call in packs:
    raise SystemExit("Game shader-pack dimension lookup still reads the concrete WGPU Renderer")

print("PASS: shader-pack dimension query uses GameRendererBackend; WGPU behavior is preserved and GLES2 returns None.")
