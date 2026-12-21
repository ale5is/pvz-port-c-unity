#!/usr/bin/env python3
"""Route entity and block-entity extraction through the active Game backend."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-entities.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
if "fn game_backend_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active entity dispatch")

start = source.find("    fn entity_geometry(")
end = source.find("    pub(crate) fn destroy_block_progress(", start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Game::entity_geometry")
method = source[start:end]
without_active_slot = method.replace(
    "Self::game_backend_from(&self.renderer, &self.native_backend)", ""
)

if (
    "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))" in method
    and method.count("if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {") == 1
    and "self.renderer" not in without_active_slot
):
    print("Game entity/block-entity extraction already uses the active backend; no changes needed.")
    raise SystemExit(0)

shadow_old = "self.renderer.as_ref().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
shadow_new = "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
if method.count(shadow_old) != 1:
    raise SystemExit(f"Entity shadow capability: expected one concrete renderer call, found {method.count(shadow_old)}")
method = method.replace(shadow_old, shadow_new, 1)

block_anchor = "        // Block entities (BlockEntityRenderers): chests, shulker boxes, banners, skulls...\n        if let Some(r) = &self.renderer {"
block_new = "        // Block entities (BlockEntityRenderers): chests, shulker boxes, banners, skulls...\n        if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {"
if method.count(block_anchor) != 1:
    raise SystemExit("Block-entity visibility/geometry must have one renderer-owned block")
method = method.replace(block_anchor, block_new, 1)

without_active_slot = method.replace(
    "Self::game_backend_from(&self.renderer, &self.native_backend)", ""
)
if "self.renderer" in without_active_slot:
    remaining = [line.strip() for line in without_active_slot.splitlines() if "self.renderer" in line]
    raise SystemExit("Game::entity_geometry still reaches concrete WGPU: " + " | ".join(remaining))
if method.count("visible_block_entities(self.settings.chunk_fade)") != 2:
    raise SystemExit("Both vanilla and modded block-entity scans must retain chunk-fade visibility")
if "r.visible_block_entities(self.settings.chunk_fade)" not in method:
    raise SystemExit("Block-entity fade visibility was lost")

updated = source[:start] + method + source[end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game entity shadows and vanilla/mod block-entity extraction now use the active backend.")
