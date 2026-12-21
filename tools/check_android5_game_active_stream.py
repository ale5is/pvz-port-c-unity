from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_stream.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")

def section(start: str, end: str) -> str:
    a = game.index(start)
    b = game.index(end, a + 1)
    return game[a:b]

for start, end, label in (
    ("    fn lod_distance(&self) -> u32 {", "    /// Only enabled LOD worlds", "LOD distance"),
    ("    fn clear_lod(&mut self) {", "    fn prepare_lod(&mut self) {", "LOD clear"),
    ("    fn prepare_lod(&mut self) {", "    /// Retry every queued column", "LOD preparation"),
    ("    fn flush_pending_column_evictions(&mut self) -> bool {", "    fn update_world(&mut self) {", "column eviction"),
    ("    fn update_world(&mut self) {", "\n}\nimpl ApplicationHandler for Game<'_>", "world streaming"),
):
    code = section(start, end)
    without_helper = code.replace(
        "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
    )
    if "self.renderer" in without_helper:
        raise SystemExit(f"Game {label} still accesses the concrete WGPU owner")

if game.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("All three world/dimension clears must use GameRendererBackend")
if "self.game_backend().is_some()" not in section("    fn prepare_lod(&mut self) {", "    /// Retry every queued column"):
    raise SystemExit("LOD enablement must depend on the active backend")
if "renderer.upload_wait()" not in section("    fn update_world(&mut self) {", "\n}\nimpl ApplicationHandler for Game<'_>"):
    raise SystemExit("Adaptive section upload budget must retain backend upload-wait feedback")
for marker in (
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)",
    "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)",
    "GameRendererBackend::evict_columns(renderer, &pending_columns)",
    "GameRendererBackend::queue_lods(renderer, meshes, removed, cutout)",
    "GameRendererBackend::upload_lods(renderer, std::time::Duration::from_millis(2))",
):
    if marker not in game:
        raise SystemExit("Active streaming backend lost " + marker)

print("Game section/LOD/streaming upload, eviction and retry dispatch: PASS")
