#!/usr/bin/env python3
"""Move the Game shader-pack dimension query behind its backend capability."""
from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
gles2 = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
packs = root / "crates/horizon-client/src/game/shader_packs.rs"
for path in (game, gles2, packs):
    if not path.is_file():
        raise SystemExit("Missing shader-pack dimension backend source: " + str(path))

game_source = game.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")
packs_source = packs.read_text(encoding="utf-8")

trait_anchor = "    fn shader_packs_supported(&self) -> bool;\n"
trait_method = "    /// Current dimension whose WGPU shader pack is installed, if any.\n    fn shader_pack_dimension(&self) -> Option<i32>;\n"
if game_source.count(trait_method) != 1:
    if game_source.count(trait_anchor) != 1 or "fn shader_pack_dimension(&self) -> Option<i32>;" in game_source:
        raise SystemExit("Could not uniquely add GameRendererBackend::shader_pack_dimension")
    game_source = game_source.replace(trait_anchor, trait_method + trait_anchor, 1)

wgpu_anchor = "    fn shader_packs_supported(&self) -> bool {\n        true\n    }\n"
wgpu_method = "    fn shader_pack_dimension(&self) -> Option<i32> {\n        Renderer::shader_pack_dimension(self)\n    }\n\n"
if "    fn shader_pack_dimension(&self) -> Option<i32> {" not in game_source:
    if game_source.count(wgpu_anchor) != 1:
        raise SystemExit("Could not uniquely add WGPU shader-pack dimension forwarding")
    game_source = game_source.replace(wgpu_anchor, wgpu_method + wgpu_anchor, 1)
elif game_source.count("    fn shader_pack_dimension(&self) -> Option<i32> {") != 1:
    raise SystemExit("WGPU shader-pack dimension implementation is duplicated")

gles2_anchor = "    fn shader_packs_supported(&self) -> bool {\n        false\n    }\n"
gles2_method = "    fn shader_pack_dimension(&self) -> Option<i32> {\n        None\n    }\n\n"
if "    fn shader_pack_dimension(&self) -> Option<i32> {" not in gles2_source:
    if gles2_source.count(gles2_anchor) != 1:
        raise SystemExit("Could not uniquely add the unsupported GLES2 shader-pack dimension result")
    gles2_source = gles2_source.replace(gles2_anchor, gles2_method + gles2_anchor, 1)
elif gles2_source.count("    fn shader_pack_dimension(&self) -> Option<i32> {") != 1:
    raise SystemExit("GLES2 shader-pack dimension implementation is duplicated")

old_call = ".is_some_and(|r| r.shader_pack_dimension() != Some(dimension))"
new_call = ".is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))"
if packs_source.count(new_call) != 1:
    if packs_source.count(old_call) != 1:
        raise SystemExit(
            "Expected exactly one concrete or installed shader-pack dimension query; "
            f"found concrete={packs_source.count(old_call)}, backend={packs_source.count(new_call)}"
        )
    packs_source = packs_source.replace(old_call, new_call, 1)

trait_start = game_source.find("pub(crate) trait GameRendererBackend:")
trait_end = game_source.find("\n}\n", trait_start)
wgpu_start = game_source.find("impl GameRendererBackend for Renderer {")
wgpu_end = game_source.find("\n}\n", wgpu_start)
gles2_start = gles2_source.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Could not isolate shader-pack dimension backend implementations")
trait = game_source[trait_start:trait_end]
wgpu_impl = game_source[wgpu_start:wgpu_end]
gles2_impl = gles2_source[gles2_start:]
if trait.count("fn shader_pack_dimension(&self) -> Option<i32>;") != 1:
    raise SystemExit("GameRendererBackend shader-pack dimension declaration is missing or duplicated")
if wgpu_impl.count("Renderer::shader_pack_dimension(self)") != 1:
    raise SystemExit("WGPU shader-pack dimension must forward its existing value")
if gles2_impl.count("fn shader_pack_dimension(&self) -> Option<i32> {\n        None\n    }") != 1:
    raise SystemExit("GLES2 must report no installed WGPU shader-pack dimension")
if packs_source.count(new_call) != 1 or old_call in packs_source:
    raise SystemExit("Shader-pack dimension callsite was not fully migrated")

for path, original, updated in (
    (game, game.read_text(encoding="utf-8"), game_source),
    (gles2, gles2.read_text(encoding="utf-8"), gles2_source),
    (packs, packs.read_text(encoding="utf-8"), packs_source),
):
    if original != updated:
        path.write_text(updated, encoding="utf-8", newline="")

print("Routed shader-pack dimension lookup through GameRendererBackend; WGPU value is preserved and GLES2 returns None.")
