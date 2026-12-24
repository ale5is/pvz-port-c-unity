#!/usr/bin/env python3
"""Verify the bounded vanilla Frame v1 lightning and classic additive passes in GLES2."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("GLES2 lightning check failed: " + message)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream-root", type=Path, default=ROOT / "upstream/horizon-078")
    args = parser.parse_args()
    upstream = args.upstream_root.resolve()
    source = (upstream / "crates/horizon-client-render/src/gfx/lightning.rs").read_text(encoding="utf-8")
    frame = (upstream / "crates/horizon-client-render/src/frame.rs").read_text(encoding="utf-8")
    gfx = (upstream / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
    abi = (HERE / "renderer-frame-v1-abi.py").read_text(encoding="utf-8")
    native = (HERE / "gles2-native-build.py").read_text(encoding="utf-8")
    game_backend = (HERE / "game/gles2_game_backend.rs").read_text(encoding="utf-8")
    lightning_module = (HERE / "gles2_lightning.rs").read_text(encoding="utf-8")
    lightning_installer = (HERE / "gles2-lightning-module.py").read_text(encoding="utf-8")
    native_entity = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
    native_contract = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_lightning_batch_contract.h").read_text(encoding="utf-8")
    native_test = (ROOT / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_lightning_batch_test.cpp").read_text(encoding="utf-8")
    schema = json.loads((ROOT / "patches/horizon-078/android5-frame-v1-wire-schema.json").read_text(encoding="utf-8"))

    for marker in (
        "pub use crate::frame::{LightningBolt as Bolt, LightningInput as Input};",
        "pub(super) const QUADS: u32 = 4 * 14 * 4", "LegacyRandom::new(seed)",
        "for i in (0..8).rev()", "for layer in 0..4", "for branch in 0..3",
        "let spread = if trunk { 11 } else { 31 }", "0.1 + layer as f32 * 0.2",
        "layer: 2 | u32::from(crate::mesher::VERY_BRIGHT) << 16",
        "let color = (76u32 << 24) | (127 << 16) | (114 << 8) | 114",
        "light: 240 | 240 << 8", "fn offset(bolt: &Bolt, camera: DVec3)",
    ):
        require(marker in source, "upstream lightning geometry contract changed: " + marker)
    for marker in (
        "pub struct LightningBolt {", "pub at: [f64; 3]", "pub seed: i64",
        "pub struct LightningInput<'a> {", "pub bolts: &'a [LightningBolt]", "pub uv: [f32; 2]",
    ):
        require(marker in frame, "upstream CPU lightning input contract changed: " + marker)
    for marker in (
        "label: Some(\"Lightning\")", "entry_point: Some(\"vs_lightning\")",
        "entry_point: Some(\"fs_celestial\")", "depth_write_enabled: Some(false)",
        "depth_compare: Some(wgpu::CompareFunction::GreaterEqual)",
        "src_factor: wgpu::BlendFactor::SrcAlpha", "dst_factor: wgpu::BlendFactor::One",
        "if !frame.lightning.bolts.is_empty() && !oit_on", "self.lightning.draw(&mut pass, &frame.lightning)",
    ):
        require(marker in gfx, "upstream lightning pipeline/order contract changed: " + marker)
    records = {record["name"]: record for record in schema.get("record_layouts", [])}
    composite_records = schema.get("composite_record_layouts", {})
    require(composite_records.get("LightningInputV1", {}).get("bytes") == 16
            and records.get("LightningBoltV1", {}).get("size") == 32,
            "Frame v1 lightning wire records differ from the schema")
    for marker in (
        "pub fn decode_lightning(", "const MAX_LIGHTNING_BOLTS: usize = 32",
        "nested_bytes(bytes, offset, count, 32)", "lightning_decoder_reads_seeded_bolts",
        "lightning_decoder_rejects_bad_counts_uvs_and_unbounded_bolt_lists",
    ):
        require(marker in abi, "Frame v1 lightning decoder/test missing: " + marker)
    for marker in (
        "decode_frame_v1_lightning(", "build_lightning_triangles(",
        "color: [0x72, 0x72, 0x7f, 0x4c]", "light: [240, 240]",
        "entity_tier: 4.0", "lightning_scratch: Vec<super::gles2_native::Gles2EntityVertex>",
        "native_frame_fields.field(48)?, 48", "frame_lightning_bolts, frame_lightning_uv, frame_camera",
        "SRC_ALPHA/ONE with GEQUAL and does not write depth",
    ):
        require(marker in native, "native GLES2 lightning consumer missing: " + marker)
    for marker in (
        "use crate::gles2_frame_v1::LightningBoltV1", "LegacyRandom::new(bolt.seed)",
        "pub const MAX_LIGHTNING_BOLTS: usize = 32", "pub const QUADS_PER_BOLT: usize = 4 * 14 * 4",
        "for index in (0..8).rev()", "for layer in 0..4", "for branch in 0..3",
        "let spread = if trunk { 11 } else { 31 }", "glam::DVec3::from_array(bolt.at)",
        "camera-relative offset exceeds GLES2 float range",
        "camera_origin_is_subtracted_in_f64_and_seeded_output_is_deterministic",
        "empty_and_oversized_frames_are_bounded",
        "[-4.16, 112.0, -7.16]",
    ):
        require(marker in lightning_module, "shared CPU lightning module missing: " + marker)
    require("pub mod gles2_lightning;" in lightning_installer and "gles2_lightning.rs" in lightning_installer,
            "shared lightning module installer must add the host-testable crate module")
    require('Some("lightning bolt pass")' not in native,
            "Frame v1 lightning must be consumed rather than rejected by preflight")
    for marker in (
        "improved_transparency: bool", "hdr_enabled: bool",
        "self.improved_transparency = settings.improved_transparency",
        "self.hdr_enabled = settings.horizon.hdr",
        "Native GLES2 does not support Improved Transparency (OIT)",
        "Native GLES2 currently supports SDR only",
    ):
        require(marker in game_backend, "GLES2 must explicitly reject OIT/HDR before frame rendering: " + marker)
    entity_draw_start = native_entity.find("bool Gles2TerrainRenderer::draw_entity_batch")
    entity_draw_end = native_entity.find("bool Gles2TerrainRenderer::clear_depth_for_hand()", entity_draw_start)
    require(min(entity_draw_start, entity_draw_end) >= 0,
            "native entity draw function must remain available for lightning/additive parity checks")
    entity_draw = native_entity[entity_draw_start:entity_draw_end]
    for marker in (
        "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
        "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
        "const float celestial_mode = celestial ? 1.0f : (additive ? 2.0f : 0.0f);",
        "if (!valid_lightning || celestial)", "if (u_celestial > 1.5)",
        "gl_FragColor = texel * v_color * vec4(light, 1.0);",
        "float celestial_mode", "glUniform1f(uniforms.celestial, celestial_mode)",
        "int atlas_height_override, float celestial_mode",
        "gles2_has_vanilla_lightning_tag(vertices, count)",
        "gles2_is_vanilla_lightning_batch(vertices, count)",
    ):
        require(marker in entity_draw or marker in native_entity, "native lightning/additive shader/draw no longer matches fs_celestial alpha and depth semantics: " + marker)
    require("if (additive)" in entity_draw
            and "glBlendFunc(GL_SRC_ALPHA, GL_ONE);" in entity_draw
            and "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA," in entity_draw
            and "GL_ONE, GL_ONE_MINUS_SRC_ALPHA);" in entity_draw,
            "native additive must use SRC_ALPHA/ONE while ordinary entities match WGPU's separate RGB/alpha factors")
    oit_gate = game_backend.find("if self.improved_transparency")
    hdr_gate = game_backend.find("if self.hdr_enabled", oit_gate)
    runtime_dispatch = game_backend.find("self.runtime\n            .render_game_frame(", hdr_gate)
    require(min(oit_gate, hdr_gate, runtime_dispatch) >= 0
            and oit_gate < hdr_gate < runtime_dispatch
            and "self.animated_textures," in game_backend[runtime_dispatch:],
            "OIT/HDR settings must fail closed before Runtime can upload animated sprites or clear")

    draw = native.find("if !self.lightning_scratch.is_empty()")
    swirl = native.find("// EnergySwirlLayer is a separate unlit ONE/ONE pass.", draw)
    additive = native.find("// Ordinary additive entities follow the vanilla energy-swirl pass.", swirl)
    outline = native.find("if !frame_outline_after_terrain && !outline_primary.is_empty()", additive)
    terrain = native.find("self.draw_sections(", outline)
    require(min(draw, swirl, additive, outline, terrain) >= 0
            and draw < swirl < additive < outline < terrain,
            "lightning must precede EnergySwirlLayer and ordinary additive entities, then outline/terrain continuation")
    wgsl_lightning = gfx.find("if !frame.lightning.bolts.is_empty() && !oit_on")
    wgsl_swirl = gfx.find("if swirl_quads > 0 && !oit_on", wgsl_lightning)
    wgsl_additive = gfx.find("if additive_quads > 0 && !oit_on", wgsl_swirl)
    require(min(wgsl_lightning, wgsl_swirl, wgsl_additive) >= 0
            and wgsl_lightning < wgsl_swirl < wgsl_additive,
            "native lightning/swirl/additive order must match the pinned WGPU pass order")
    lightning_shader = native_entity.find("if (u_celestial > 1.5)")
    celestial_shader = native_entity.find("if (u_celestial > 0.5)", lightning_shader)
    fog_shader = native_entity.find("float environmental_span", celestial_shader)
    require(min(lightning_shader, celestial_shader, fog_shader) >= 0
            and lightning_shader < celestial_shader < fog_shader,
            "lightning shader mode must return alpha-preserving colour before celestial HDR marking and fog")
    for marker in (
        "gles2_has_vanilla_lightning_tag", "gles2_is_vanilla_lightning_batch",
        "vertex.opaque_layer == 2.0f", "vertex.entity_tier == 4.0f",
        "vertex.color[0] == 0x72", "vertex.color[1] == 0x72",
        "vertex.color[2] == 0x7f", "vertex.color[3] == 0x4c",
        "vertex.material_flags == 2", "vertex.emission == 0",
        "vertex.light[0] == 240", "vertex.light[1] == 240",
        "vertex.atlas_origin[0] == 0.0f", "vertex.atlas_origin[1] == 0.0f",
        "vertex.atlas_scale[0] == 0.0f", "vertex.atlas_scale[1] == 0.0f",
        "vertex.glint_uv[0] == 0.0f", "vertex.glint_uv[1] == 0.0f",
    ):
        require(marker in native_contract, "host-testable native lightning vertex contract missing: " + marker)
    for marker in (
        "rejects_single_vertex_mutation", "v.color[0] ^= 1", "v.color[3] ^= 1",
        "v.light[0] = 239", "v.atlas_origin[1] = 1.0f", "v.glint_uv[1] = 1.0f",
        "gles2_is_vanilla_lightning_batch(valid.data(), valid.size() - 1)",
    ):
        require(marker in native_test, "native lightning classifier regression test missing: " + marker)

    print("PASS: bounded Frame v1 lightning geometry, dragon/additive fs_celestial mode, decoder, blend/depth and Game pass order.")


if __name__ == "__main__":
    main()
