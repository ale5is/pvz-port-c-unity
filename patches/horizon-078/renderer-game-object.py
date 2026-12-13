#!/usr/bin/env python3
"""Move Game's last concrete section-clear call behind its object-safe backend."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
source = game.read_text(encoding="utf-8")

def once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)

trait_anchor = "    fn configure_hud(&mut self, atlas: &HudAtlas);\n"
trait_methods = """    /// Clear the previous dimension's section residency and install its new vertical layout.
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError>;

    /// Apply the active backend's safe far-terrain distance limit.
    fn lod_distance_capped(&self, distance: u32) -> u32;

"""
if "fn clear_sections(\n        &mut self,\n        layout: horizon_client_render::chunk::ColumnLayout," not in source:
    source = once(source, trait_anchor, trait_anchor + "\n" + trait_methods, "GameRendererBackend section/layout contract")
else:
    for marker in ("fn lod_distance_capped(&self, distance: u32) -> u32;",):
        if marker not in source:
            raise SystemExit("GameRendererBackend section/layout contract is only partially installed")

impl_anchor = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }
}"""
impl_replacement = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }

    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }

    fn lod_distance_capped(&self, distance: u32) -> u32 {
        Renderer::lod_distance_capped(self, distance)
    }
}"""
if impl_anchor in source:
    source = once(source, impl_anchor, impl_replacement, "WGPU GameRendererBackend adapter")
elif impl_replacement not in source:
    raise SystemExit("WGPU GameRendererBackend adapter is neither pristine nor migrated")

old_clear = "            r.clear_sections(self.world.layout());"
new_clear = """            GameRendererBackend::clear_sections(r, self.world.layout())
                .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;"""
if old_clear in source:
    count = source.count(old_clear)
    if count != 3:
        raise SystemExit(f"Expected three world/dimension section-clear call sites, found {count}")
    source = source.replace(old_clear, new_clear)
if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("World/dimension section clears are neither pristine nor fully backend-dispatched")

# Game is now an object-safe backend owner. Loading deliberately keeps its
# concrete WGPU fallback because its asynchronous replacement path is separate.
game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
if game_start < 0 or game_end < 0:
    raise SystemExit("Could not isolate Game renderer owner")
owner = source[game_start:game_end]
concrete = "    renderer: Option<Renderer>,"
boxed = "    renderer: Option<Box<dyn GameRendererBackend + 'a>>,"
if concrete in owner:
    owner = owner.replace(concrete, boxed, 1)
elif boxed not in owner:
    raise SystemExit("Game renderer field is neither concrete nor the expected backend trait object")
source = source[:game_start] + owner + source[game_end:]

loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or concrete not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its isolated concrete WGPU fallback renderer")

game_impl = source.find("impl ApplicationHandler for Game<'_>")
next_impl = source.find("\nimpl ApplicationHandler for ", game_impl + 1)
if game_impl < 0 or next_impl < 0:
    raise SystemExit("Could not isolate Game ApplicationHandler renderer construction")
scope = source[game_impl:next_impl]
old_statement = "self.renderer = Some(r);"
old_match = "Ok(renderer) => self.renderer = Some(renderer),"
boxed_statement = "self.renderer = Some(Box::new(r));"
boxed_match = "Ok(renderer) => self.renderer = Some(Box::new(renderer)),"
old_statements = scope.count(old_statement)
old_matches = scope.count(old_match)
boxed_statements = scope.count(boxed_statement)
boxed_matches = scope.count(boxed_match)
if old_statements or old_matches:
    if (old_statements, old_matches, boxed_statements, boxed_matches) != (2, 1, 0, 0):
        raise SystemExit(
            "Game renderer construction inventory differs from the three known WGPU creation paths: "
            f"statements={old_statements}, match_arms={old_matches}, "
            f"boxed_statements={boxed_statements}, boxed_match_arms={boxed_matches}"
        )
    scope = scope.replace(old_statement, boxed_statement)
    scope = scope.replace(old_match, boxed_match)
elif (boxed_statements, boxed_matches) != (2, 1):
    raise SystemExit("Game renderer construction is neither pristine nor fully boxed")
source = source[:game_impl] + scope + source[next_impl:]
if scope.count("self.renderer = Some(Box::new(r));") != 2 or scope.count("Ok(renderer) => self.renderer = Some(Box::new(renderer)),") != 1:
    raise SystemExit("All three Game WGPU renderer construction paths must be boxed")

handoff = "game.renderer = Some(renderer);"
boxed_handoff = "game.renderer = Some(Box::new(renderer));"
if handoff in source:
    source = once(source, handoff, boxed_handoff, "Loading-to-Game WGPU fallback handoff")
elif source.count(boxed_handoff) != 1:
    raise SystemExit("Loading-to-Game WGPU fallback handoff is neither pristine nor boxed")

for marker in (
    boxed,
    "impl GameRendererBackend for Renderer",
    "fn clear_sections(",
    "fn lod_distance_capped(&self, distance: u32) -> u32",
    "GameRendererBackend::clear_sections(r, self.world.layout())",
    "self.renderer = Some(Box::new(r));",
    "Ok(renderer) => self.renderer = Some(Box::new(renderer)),",
    boxed_handoff,
    "renderer: Option<Renderer>,",
):
    if marker not in source:
        raise SystemExit("Game renderer object postcondition missing: " + marker)

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("Expected all three world/dimension clears to use GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains in Game")
if source.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") != 3:
    raise SystemExit("World/dimension section-clear failures must propagate; stale previous-dimension meshes must never be rendered")

game.write_text(source, encoding="utf-8")
print("Game now owns an object-safe renderer slot; WGPU remains its only installed backend until GLES2 implements the complete Frame contract.")
