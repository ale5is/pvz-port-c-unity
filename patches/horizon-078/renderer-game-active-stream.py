#!/usr/bin/env python3
"""Route Game section/stream/LOD work through its active renderer backend."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-stream.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
if "fn game_backend_mut_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active stream dispatch")
if (
    "renderer.lod_distance_capped(distance)" in source
    and source.count("self.game_backend().is_some()") == 2
    and source.count("GameRendererBackend::clear_sections(r, self.world.layout())") == 3
    and "self.streaming.mesh = self.game_backend().is_some();" in source
    and "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)" in source
    and "GameRendererBackend::queue_lods(renderer, meshes, removed, cutout)" in source
):
    print("Game active section/stream/LOD dispatch is already installed; no changes needed.")
    raise SystemExit(0)

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one source callsite, found {count}")
    source = source.replace(old, new, 1)

lod_start = source.find("    fn lod_distance(&self) -> u32 {")
lod_end = source.find("    /// Only enabled LOD worlds", lod_start)
if lod_start < 0 or lod_end < 0:
    raise SystemExit("Could not isolate Game::lod_distance")
lod_method = source[lod_start:lod_end]
if lod_method.count("match &self.renderer {") != 1 or lod_method.count(
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)"
) != 1:
    raise SystemExit(
        "LOD distance cap: expected one concrete renderer match; "
        f"match={lod_method.count('match &self.renderer {{')}, "
        f"call={lod_method.count('horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)')}, "
        f"method={lod_method[:260]!r}"
    )
lod_method = lod_method.replace("match &self.renderer {", "match self.game_backend() {", 1)
lod_method = lod_method.replace(
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)",
    "renderer.lod_distance_capped(distance)",
    1,
)
source = source[:lod_start] + lod_method + source[lod_end:]

replace_once(
    """        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = GameRendererBackend::clear_lods(renderer) {""",
    """        if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {
            if let Err(error) = GameRendererBackend::clear_lods(renderer) {""",
    "LOD clear",
)
replace_once(
    "&& self.renderer.is_some()",
    "&& self.game_backend().is_some()",
    "LOD backend readiness",
)
replace_once(
    """        let result = match self.renderer.as_mut() {
            Some(renderer) => GameRendererBackend::evict_columns(renderer, &pending_columns),""",
    """        let result = match Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {
            Some(renderer) => GameRendererBackend::evict_columns(renderer, &pending_columns),""",
    "pending column eviction",
)
replace_once(
    "self.streaming.mesh = self.renderer.is_some();",
    "self.streaming.mesh = self.game_backend().is_some();",
    "headless mesh readiness",
)

update_start = source.find("    fn update_world(&mut self) {")
update_end = source.find("\n}\nimpl ApplicationHandler for Game<'_>", update_start)
if update_start < 0 or update_end < 0:
    raise SystemExit("Could not isolate Game::update_world active streaming block")
update_world = source[update_start:update_end]
old_renderer = "if let Some(renderer) = self.renderer.as_mut() {"
new_renderer = "if let Some(renderer) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {"
if update_world.count(old_renderer) != 1:
    raise SystemExit("Game::update_world must have exactly one active backend upload/LOD block")
update_world = update_world.replace(old_renderer, new_renderer, 1)
if "self.renderer" in update_world.replace(new_renderer, ""):
    raise SystemExit("Game::update_world retains a direct concrete WGPU stream call")
source = source[:update_start] + update_world + source[update_end:]

old_clear = """        if let Some(r) = self.renderer.as_mut() {
            GameRendererBackend::clear_sections(r, self.world.layout())"""
new_clear = """        if let Some(r) = Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend) {
            GameRendererBackend::clear_sections(r, self.world.layout())"""
clear_count = source.count(old_clear)
if clear_count != 3:
    raise SystemExit(f"World/dimension section clear consumers: expected 3, found {clear_count}")
source = source.replace(old_clear, new_clear)

for method_start, method_end, label in (
    ("    fn lod_distance(&self) -> u32 {", "    /// Only enabled LOD worlds", "LOD distance"),
    ("    fn clear_lod(&mut self) {", "    fn prepare_lod(&mut self) {", "LOD clear"),
    ("    fn prepare_lod(&mut self) {", "    /// Retry every queued column", "LOD preparation"),
    ("    fn flush_pending_column_evictions(&mut self) -> bool {", "    fn update_world(&mut self) {", "column eviction"),
    ("    fn update_world(&mut self) {", "\n}\nimpl ApplicationHandler for Game<'_>", "world streaming"),
):
    a = source.find(method_start)
    b = source.find(method_end, a + 1)
    if a < 0 or b < 0:
        raise SystemExit("Could not isolate Game " + label)
    section = source[a:b]
    if "self.renderer" in section:
        section = section.replace(
            "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)", ""
        )
        if "self.renderer" in section:
            raise SystemExit("Game " + label + " still uses the concrete WGPU owner")

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("All three world/dimension section clears must remain backend-neutral")
if source.count("self.game_backend().is_some()") < 2:
    raise SystemExit("LOD and headless mesh readiness must use the active backend")

original = game_path.read_text(encoding="utf-8")
if source != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game section clears, terrain streaming uploads/evictions and LOD queue/update now use the active backend.")
