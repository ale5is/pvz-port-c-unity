#!/usr/bin/env python3
"""Route Game shader-pack cleanup through the renderer backend capability."""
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
        raise SystemExit("Missing shader-pack cleanup backend source: " + str(path))

game_source = game.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")
packs_source = packs.read_text(encoding="utf-8")

trait_anchor = "    fn shader_packs_supported(&self) -> bool;\n"
trait_method = "    /// Drop any currently installed WGPU shader-pack pipelines and cached state.\n    fn clear_shader_packs(&mut self);\n"
if game_source.count(trait_method) != 1:
    if game_source.count(trait_anchor) != 1 or "fn clear_shader_packs(&mut self);" in game_source:
        raise SystemExit("Could not uniquely add GameRendererBackend::clear_shader_packs")
    game_source = game_source.replace(trait_anchor, trait_method + trait_anchor, 1)

wgpu_anchor = "    fn shader_packs_supported(&self) -> bool {\n        true\n    }\n"
wgpu_method = "    fn clear_shader_packs(&mut self) {\n        Renderer::drop_shader_packs(self);\n    }\n\n"
if "    fn clear_shader_packs(&mut self) {" not in game_source:
    if game_source.count(wgpu_anchor) != 1:
        raise SystemExit("Could not uniquely add WGPU shader-pack cleanup forwarding")
    game_source = game_source.replace(wgpu_anchor, wgpu_method + wgpu_anchor, 1)
elif game_source.count("    fn clear_shader_packs(&mut self) {") != 1:
    raise SystemExit("WGPU shader-pack cleanup implementation is duplicated")

gles2_anchor = "    fn shader_packs_supported(&self) -> bool {\n        false\n    }\n"
gles2_method = "    fn clear_shader_packs(&mut self) {\n        // GLES2 never installs WGPU shader-pack pipelines.\n    }\n\n"
if "    fn clear_shader_packs(&mut self) {" not in gles2_source:
    if gles2_source.count(gles2_anchor) != 1:
        raise SystemExit("Could not uniquely add GLES2 shader-pack cleanup no-op")
    gles2_source = gles2_source.replace(gles2_anchor, gles2_method + gles2_anchor, 1)
elif gles2_source.count("    fn clear_shader_packs(&mut self) {") != 1:
    raise SystemExit("GLES2 shader-pack cleanup implementation is duplicated")

old = "renderer.drop_shader_packs();"
new = "super::GameRendererBackend::clear_shader_packs(renderer);"
count = packs_source.count(old)
installed = packs_source.count(new)
if count == 2 and installed == 0:
    packs_source = packs_source.replace(old, new)
elif count != 0 or installed != 2:
    raise SystemExit(
        "Expected exactly two shader-pack cleanup calls in pristine or installed form; "
        f"found concrete={count}, backend={installed}"
    )

trait_start = game_source.find("pub(crate) trait GameRendererBackend:")
trait_end = game_source.find("\n}\n", trait_start)
wgpu_start = game_source.find("impl GameRendererBackend for Renderer {")
wgpu_end = game_source.find("\n}\n", wgpu_start)
gles2_start = gles2_source.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Could not isolate shader-pack cleanup backend implementations")
trait = game_source[trait_start:trait_end]
wgpu_impl = game_source[wgpu_start:wgpu_end]
gles2_impl = gles2_source[gles2_start:]
if trait.count("fn clear_shader_packs(&mut self);") != 1:
    raise SystemExit("GameRendererBackend shader-pack cleanup declaration missing or duplicated")
if wgpu_impl.count("Renderer::drop_shader_packs(self);") != 1:
    raise SystemExit("WGPU must preserve Renderer::drop_shader_packs behavior")
if gles2_impl.count("fn clear_shader_packs(&mut self) {") != 1:
    raise SystemExit("GLES2 shader-pack cleanup no-op is missing or duplicated")
if packs_source.count(new) != 2 or old in packs_source:
    raise SystemExit("Both Game shader-pack cleanup callsites must use the backend capability")

for path, original, updated in (
    (game, game.read_text(encoding="utf-8"), game_source),
    (gles2, gles2.read_text(encoding="utf-8"), gles2_source),
    (packs, packs.read_text(encoding="utf-8"), packs_source),
):
    if original != updated:
        path.write_text(updated, encoding="utf-8", newline="")

print("Routed both shader-pack cleanup callsites through GameRendererBackend; WGPU cleanup is preserved and GLES2 remains a no-op.")
