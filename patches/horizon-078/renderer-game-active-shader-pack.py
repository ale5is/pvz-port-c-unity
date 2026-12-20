#!/usr/bin/env python3
"""Route Game's active shader-pack state query through its backend capability."""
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
        raise SystemExit("Missing active shader-pack backend source: " + str(path))

game_source = game.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")
packs_source = packs.read_text(encoding="utf-8")

trait_anchor = "    fn shader_packs_supported(&self) -> bool;\n"
trait_method = "    /// Whether the backend currently has an active custom shader-pack pass.\n    fn has_active_shader_pack(&self) -> bool;\n"
if game_source.count(trait_method) != 1:
    if game_source.count(trait_anchor) != 1 or "fn has_active_shader_pack(&self) -> bool;" in game_source:
        raise SystemExit("Could not uniquely add GameRendererBackend::has_active_shader_pack")
    game_source = game_source.replace(trait_anchor, trait_method + trait_anchor, 1)

wgpu_anchor = "    fn shader_packs_supported(&self) -> bool {\n        true\n    }\n"
wgpu_method = "    fn has_active_shader_pack(&self) -> bool {\n        Renderer::has_active_shader_pack(self)\n    }\n\n"
if "    fn has_active_shader_pack(&self) -> bool {" not in game_source:
    if game_source.count(wgpu_anchor) != 1:
        raise SystemExit("Could not uniquely add WGPU active shader-pack forwarding")
    game_source = game_source.replace(wgpu_anchor, wgpu_method + wgpu_anchor, 1)
elif game_source.count("    fn has_active_shader_pack(&self) -> bool {") != 1:
    raise SystemExit("WGPU active shader-pack implementation is duplicated")

gles2_anchor = "    fn shader_packs_supported(&self) -> bool {\n        false\n    }\n"
gles2_method = "    fn has_active_shader_pack(&self) -> bool {\n        false\n    }\n\n"
if "    fn has_active_shader_pack(&self) -> bool {" not in gles2_source:
    if gles2_source.count(gles2_anchor) != 1:
        raise SystemExit("Could not uniquely add GLES2 active shader-pack result")
    gles2_source = gles2_source.replace(gles2_anchor, gles2_method + gles2_anchor, 1)
elif gles2_source.count("    fn has_active_shader_pack(&self) -> bool {") != 1:
    raise SystemExit("GLES2 active shader-pack implementation is duplicated")

old = "renderer.has_active_shader_pack()"
new = "super::GameRendererBackend::has_active_shader_pack(renderer)"
old_count = packs_source.count(old)
new_count = packs_source.count(new)
if old_count == 2 and new_count == 0:
    packs_source = packs_source.replace(old, new)
elif old_count != 0 or new_count != 2:
    raise SystemExit(
        "Expected exactly two pristine or installed active shader-pack queries; "
        f"found concrete={old_count}, backend={new_count}"
    )

trait_start = game_source.find("pub(crate) trait GameRendererBackend:")
trait_end = game_source.find("\n}\n", trait_start)
wgpu_start = game_source.find("impl GameRendererBackend for Renderer {")
wgpu_end = game_source.find("\n}\n", wgpu_start)
gles2_start = gles2_source.find("impl GameRendererBackend for Gles2GameBackend {")
if min(trait_start, trait_end, wgpu_start, wgpu_end, gles2_start) < 0:
    raise SystemExit("Could not isolate active shader-pack backend implementations")
trait = game_source[trait_start:trait_end]
wgpu_impl = game_source[wgpu_start:wgpu_end]
gles2_impl = gles2_source[gles2_start:]
if trait.count("fn has_active_shader_pack(&self) -> bool;") != 1:
    raise SystemExit("GameRendererBackend active shader-pack declaration missing or duplicated")
if wgpu_impl.count("Renderer::has_active_shader_pack(self)") != 1:
    raise SystemExit("WGPU must preserve Renderer::has_active_shader_pack")
if gles2_impl.count("fn has_active_shader_pack(&self) -> bool {\n        false\n    }") != 1:
    raise SystemExit("GLES2 must report no active WGPU shader pack")
if packs_source.count(new) != 2 or old in packs_source:
    raise SystemExit("Both active shader-pack queries must use GameRendererBackend")

for path, original, updated in (
    (game, game.read_text(encoding="utf-8"), game_source),
    (gles2, gles2.read_text(encoding="utf-8"), gles2_source),
    (packs, packs.read_text(encoding="utf-8"), packs_source),
):
    if original != updated:
        path.write_text(updated, encoding="utf-8", newline="")

print("Routed both active shader-pack queries through GameRendererBackend; WGPU state is preserved and GLES2 returns false.")
