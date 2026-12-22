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
game_modules = game_path.parent / "game"
block_entity_anims_path = game_modules / "block_entity_anims.rs"
render_tick_path = game_modules / "render_tick.rs"
if not block_entity_anims_path.is_file() or not render_tick_path.is_file():
    raise SystemExit("Missing Game block-entity animation or render-tick source")

source = game_path.read_text(encoding="utf-8")
block_entity_anims = block_entity_anims_path.read_text(encoding="utf-8")
render_tick = render_tick_path.read_text(encoding="utf-8")
if "fn game_backend_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active entity dispatch")

active_owner = "Self::game_backend_from(&self.renderer, &self.native_backend)"
anims_old = "let Some(r) = &self.renderer else {"
anims_new = f"let Some(r) = {active_owner} else {{"
if anims_new not in block_entity_anims:
    if block_entity_anims.count(anims_old) != 1:
        raise SystemExit(
            "Block-entity animation owner: expected one concrete WGPU sidecar or one active-backend call, "
            f"found concrete={block_entity_anims.count(anims_old)}, active={block_entity_anims.count(anims_new)}"
        )
    block_entity_anims = block_entity_anims.replace(anims_old, anims_new, 1)
elif anims_old in block_entity_anims:
    raise SystemExit("Block-entity animation contains both concrete and active backend owners")
if block_entity_anims.count(anims_new) != 1:
    raise SystemExit("Block-entity animation must have exactly one active-backend owner")
if "self.tick_gateway_servers();" not in block_entity_anims:
    raise SystemExit("Block-entity animation lost the no-renderer server gateway fallback")

campfire_old = "if let Some(r) = &self.renderer {"
campfire_new = f"if let Some(r) = {active_owner} {{"
if campfire_new not in render_tick:
    if render_tick.count(campfire_old) != 1:
        raise SystemExit(
            "Campfire particle owner: expected one concrete WGPU sidecar or one active-backend call, "
            f"found concrete={render_tick.count(campfire_old)}, active={render_tick.count(campfire_new)}"
        )
    render_tick = render_tick.replace(campfire_old, campfire_new, 1)
elif campfire_old in render_tick:
    raise SystemExit("Campfire particle extraction contains both concrete and active backend owners")
if render_tick.count(campfire_new) != 1:
    raise SystemExit("Campfire particle extraction must have exactly one active-backend owner")
if "super::GameRendererBackend::visit_block_entities(r, &mut |pos, state|" not in render_tick:
    raise SystemExit("Campfire particle extraction lost the allocation-free backend visitor")
if campfire_old in render_tick:
    raise SystemExit("Campfire particle extraction still depends on the concrete WGPU sidecar")

start = source.find("    fn entity_geometry(")
end = source.find("    pub(crate) fn destroy_block_progress(", start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Game::entity_geometry")
method = source[start:end]
without_active_slot = method.replace(
    "Self::game_backend_from(&self.renderer, &self.native_backend)", ""
)

game_already_active = (
    "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))" in method
    and method.count("if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {") == 1
    and "self.renderer" not in without_active_slot
)

if not game_already_active:
    shadow_old = "self.renderer.as_ref().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
    shadow_new = "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
    if method.count(shadow_old) != 1:
        raise SystemExit(f"Entity shadow capability: expected one concrete renderer call, found {method.count(shadow_old)}")
    method = method.replace(shadow_old, shadow_new, 1)

if not game_already_active:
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

updated = source if game_already_active else source[:start] + method + source[end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

for path, original, changed in (
    (block_entity_anims_path, block_entity_anims_path.read_text(encoding="utf-8"), block_entity_anims),
    (render_tick_path, render_tick_path.read_text(encoding="utf-8"), render_tick),
):
    if changed != original:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(changed)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

print("Game entity shadows, vanilla/mod block-entity extraction, animation ticks and campfire particles use the active backend.")
