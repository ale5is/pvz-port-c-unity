from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_entities.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("    fn entity_geometry(")
end = game.index("    pub(crate) fn destroy_block_progress(", start)
method = game[start:end]
without_active_slot = method.replace(
    "Self::game_backend_from(&self.renderer, &self.native_backend)", ""
)

if "self.renderer" in without_active_slot:
    raise SystemExit("Game::entity_geometry still reaches the concrete WGPU owner")
if "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))" not in method:
    raise SystemExit("Entity-shadow suppression must query the active backend capability")
if "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {" not in method:
    raise SystemExit("Block-entity extraction must use the active backend")
if method.count("visible_block_entities(self.settings.chunk_fade)") != 2:
    raise SystemExit("Both vanilla and mod block entities must preserve chunk-fade visibility")
for marker in (
    "std::iter::once(block)",
    "self.res.block_entity_render()",
    "visible, &mut out",
    "self.mod_block_entity_geometry(mods, camera, alpha as f32, &mut out);",
    "render_breaking(&scene, pos, state.0, stage, &mut out)",
):
    if marker not in method:
        raise SystemExit("Block-entity extraction lost existing vanilla/mod behavior: " + marker)
if "let pack_shadows =\n            self.dim == Dim::Overworld && self.game_backend()" not in method:
    raise SystemExit("Entity-shadow capability must remain Overworld-only")

print("Game entity shadow and vanilla/mod block-entity active-backend dispatch: PASS")
