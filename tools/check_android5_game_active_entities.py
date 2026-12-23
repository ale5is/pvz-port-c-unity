from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_entities.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
root = Path(sys.argv[1]).resolve()
repo = Path(__file__).resolve().parents[1]
block_entity_anims = (root / "crates/horizon-client/src/game/block_entity_anims.rs").read_text(encoding="utf-8")
render_tick = (root / "crates/horizon-client/src/game/render_tick.rs").read_text(encoding="utf-8")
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
    "let scene = horizon_client::block_entity_render::Scene {",
    "let view = self.view_frustum;",
    "let off_screen = |state: u32|",
    '"minecraft:beacon"',
    '"minecraft:end_gateway"',
    '"minecraft:structure_block"',
    '"minecraft:test_instance_block"',
    "let visible =",
    "self.res.block_entity_render().renders(*state)",
    "self.mark_block_entity(start, block.1);",
    "self.cull_entity_vertices(&mut out, start);",
    "self.res\n                        .block_entity_render()\n                        .render(&scene, std::iter::once(block), &mut out);",
    "self.res\n                    .block_entity_render()\n                    .render(&scene, visible, &mut out);",
    "let mods =",
    "!self.res.block_entity_render().renders(*state)",
    "self.mod_block_entity_geometry(mods, camera, alpha as f32, &mut out);",
    'self.mark_stage(out.len(), "DESTROY");',
    "for &(pos, stage) in &cracks {",
    "render_breaking(&scene, pos, state.0, stage, &mut out)",
    "std::iter::once(block)",
    "self.res.block_entity_render()",
    "visible, &mut out",
    "self.mod_block_entity_geometry(mods, camera, alpha as f32, &mut out);",
    "render_breaking(&scene, pos, state.0, stage, &mut out)",
):
    if marker not in method:
        raise SystemExit("Block-entity extraction lost existing vanilla/mod behavior: " + marker)
if not any(
    marker in method
    for marker in (
        "v.intersects(o - glam::Vec3::ONE, o + glam::Vec3::splat(2.0))",
        "v.intersects((o - glam::Vec3::ONE).to_array(), (o + glam::Vec3::splat(2.0)).to_array())",
    )
):
    raise SystemExit("Block-entity extraction lost its CPU frustum intersection")
scene_pos = method.find("let scene = horizon_client::block_entity_render::Scene {")
view_pos = method.find("let view = self.view_frustum;")
visible_pos = method.find("let visible =")
mods_pos = method.find("let mods =")
destroy_positions = []
destroy_marker = 'self.mark_stage(out.len(), "DESTROY");'
cursor = 0
while (position := method.find(destroy_marker, cursor)) >= 0:
    destroy_positions.append(position)
    cursor = position + len(destroy_marker)
crack_positions = []
crack_marker = "for &(pos, stage) in &cracks {"
cursor = 0
while (position := method.find(crack_marker, cursor)) >= 0:
    crack_positions.append(position)
    cursor = position + len(crack_marker)
block_break_pos = method.find("render_breaking(&scene, pos, state.0, stage, &mut out)")
experience_pos = method.find("// Experience orbs (ExperienceOrbRenderer):")
particles_pos = method.find('self.mark_stage(out.len(), "PARTICLES");')
if (
    min(scene_pos, view_pos, visible_pos, mods_pos, block_break_pos, experience_pos, particles_pos) < 0
    or scene_pos > view_pos
    or view_pos > visible_pos
    or visible_pos > mods_pos
    or len(destroy_positions) != 2
    or len(crack_positions) != 2
    or not (mods_pos < destroy_positions[0] < crack_positions[0] < block_break_pos < experience_pos)
    or not (experience_pos < particles_pos < destroy_positions[1] < crack_positions[1])
):
    raise SystemExit(
        "Block-entity breaking overlays must precede experience orbs, while world DESTROY overlays "
        "must remain after PARTICLES in the original frame order"
    )
if "let pack_shadows =\n            self.dim == Dim::Overworld && self.game_backend()" not in method:
    raise SystemExit("Entity-shadow capability must remain Overworld-only")

active_owner = "Self::game_backend_from(&self.renderer, &self.native_backend)"
if f"let Some(r) = {active_owner} else {{" not in block_entity_anims:
    raise SystemExit("Animated block-entity ticks must use the active backend, not the WGPU sidecar")
if "let Some(r) = &self.renderer else {" in block_entity_anims:
    raise SystemExit("Animated block-entity ticks still depend on the concrete WGPU sidecar")
if "self.tick_gateway_servers();" not in block_entity_anims or "return;" not in block_entity_anims:
    raise SystemExit("Server-side gateway tick fallback must remain when no render backend exists")
if f"if let Some(r) = {active_owner} {{" not in render_tick:
    raise SystemExit("Campfire particle extraction must use the active backend, including GLES2")
if "if let Some(r) = &self.renderer {" in render_tick:
    raise SystemExit("Campfire particles still disappear when Android has only the native backend")

backend_template = Path(__file__).resolve().parents[1] / "patches/horizon-078/game/gles2_game_backend.rs"
backend = backend_template.read_text(encoding="utf-8")
for marker in (
    "fn visible_block_entities(",
    "self.runtime.visible_block_entities(fade_seconds)",
    "fn block_entity_revision(&self) -> u64",
    "self.runtime.block_entity_revision()",
    "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32))",
    "self.runtime.visit_block_entities(visitor)",
):
    if marker not in backend:
        raise SystemExit("GLES2 Game backend lost resident block-entity forwarding: " + marker)

workflow = (repo / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")
for test_command in (
    "cargo test -p horizon-client-render --lib block_entity_render::tests",
    "cargo test -p horizon-client-render --lib gfx::entity_batch::tests",
):
    if workflow.count(test_command) != 1:
        raise SystemExit("The Android API-22 workflow must execute the vanilla block-entity/material regression: " + test_command)

print("Game entity shadow and vanilla/mod block-entity active-backend dispatch: PASS")
