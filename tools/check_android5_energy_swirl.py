#!/usr/bin/env python3
"""Verify the vanilla EnergySwirlLayer GLES2 path against pinned Horizon."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
CPP = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
HEADER = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_energy_swirl_contract.h").read_text(encoding="utf-8")
BRIDGE_H = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h").read_text(encoding="utf-8")
BRIDGE_CPP = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
FRAME_HEADER = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h").read_text(encoding="utf-8")
TEST = (ROOT / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_energy_swirl_contract_test.cpp").read_text(encoding="utf-8")
WGSL = (ROOT / "upstream/horizon-078/crates/horizon-client-render/src/entity.wgsl").read_text(encoding="utf-8")
GFX = (ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
MOBS = (ROOT / "upstream/horizon-078/crates/horizon-client/src/mobs/render.rs").read_text(encoding="utf-8")


def require(source: str, markers: tuple[str, ...], label: str) -> None:
    missing = [marker for marker in markers if marker not in source]
    if missing:
        raise SystemExit(f"FAIL: {label}: missing {missing}")


require(WGSL, (
    "fn energy_swirl_base(in: Out) -> vec4<f32>",
    "let bytes = round(in.color * 255.0);",
    "let size = vec2(bytes.x + bytes.y * 256.0, bytes.z + bytes.w * 256.0) / 65535.0;",
    "crumbling_uv(in.uv, in.wrap, size, textureDimensions(atlas))",
    "if color.a < 0.1 { discard; }",
    "return vec4(color.rgb * (128.0 / 255.0), color.a);",
    "fn energy_swirl_fog(in: Out) -> f32",
    "@fragment fn fs_energy_swirl(in: Out)",
), "pinned vanilla EnergySwirlLayer shader")

require(MOBS, (
    "// EnergySwirlLayer: the armour model, additive, scrolling over the sprite.",
    "crate::breaking::stage_light([u1 - u0, v1 - v0])",
    "crate::breaking::stage_light([u0, v0])",
    "crate::gfx::ENERGY_SWIRL_OVERLAY",
    "vertex.normal = [0; 4];",
), "pinned charged-creeper/wither EnergySwirlLayer producer")

require(GFX, (
    "RenderPipelines.ENERGY_SWIRL",
    "wgpu::BlendFactor::One",
    "wgpu::BlendOperation::Add",
    '"fs_energy_swirl"',
    "if swirl_quads > 0 && !oit_on",
    "if additive_quads > 0 && !oit_on",
), "pinned EnergySwirlLayer render pipeline")

require(HEADER + TEST, (
    "inline Vec2 unpack_u16_pair(std::uint32_t packed)",
    "inline bool valid_sprite_rect(Vec2 origin, std::uint32_t packed_size",
    "inline Vec2 sample_uv(Vec2 uv, Vec2 origin, std::uint32_t packed_size",
    "assert(valid_sprite_rect(origin, size, 1024, 512))",
    "assert(!valid_sprite_rect(0xfffffff0u, size, 1024, 512))",
    "std::numeric_limits<float>::quiet_NaN()",
), "native packed-origin/size atlas contract and host tests")

require(CPP, (
    "v_glint_uv = a_opaque;",
    "const char* kEnergySwirlFragmentShader",
    "vec2 sprite_size = (low + high * 256.0) / 257.0;",
    "vec2 origin = floor(v_glint_uv * u_atlas_size + vec2(0.5));",
    "min(floor(fract(v_uv) * extent), extent - vec2(1.0))",
    "if (texel.a < 0.1) discard;",
    "texel.rgb * (128.0 / 255.0)",
    "float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);",
    "float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);",
    "float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);",
    "float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);",
    "float fog = max(environmental_fog, distance_fog);",
    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_glint_uv;",
    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_fog_distance;",
    "bool Gles2TerrainRenderer::supports_energy_swirl(int atlas_width, int atlas_height) const",
    "fragment_highp_available_ || (atlas_width <= 512 && atlas_height <= 512)",
    "has_energy_swirl ? energy_swirl_program_ : translucent_program_",
    "glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ONE, GL_ONE)",
    "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
    "!has_energy_swirl);",
    "current.material_flags != 34",
    "current.emission != 0",
    "pavo::gles2_energy_swirl::valid_sprite_rect(",
), "GLES2 shader, precision gate, validation and additive/no-depth-write state")
if "v_glint_uv = a_material;" in CPP:
    raise SystemExit("FAIL: EnergySwirlLayer must read its packed atlas origin from direct-UV attribute 7, not material attribute 6")

require(PATCHER, (
    "pub(crate) fn energy_swirl_layers_supported(",
    "vertex.color != quad[0].color || vertex.light != quad[0].light",
    "NativeFrameEntityPassV1::EnergySwirl",
    "EnergySwirlLayer is a separate unlit ONE/ONE pass",
), "Frame v1 preflight, packed metadata conversion and dedicated pass")
require(FRAME_HEADER, (
    "const bool energy_swirl = overlay == 34u;",
    "const bool packed_uv_metadata = beacon || end_portal || crumbling || energy_swirl;",
    "frame_entity_energy_axis_fits(origin_u, size_u, atlas_width)",
    "frame_entity_energy_axis_fits(origin_v, size_v, atlas_height)",
), "native Frame v1 packed EnergySwirl metadata and atlas bounds")
require(BRIDGE_CPP, (
    "const bool energy_supported = atlas_ready &&",
    "handle->renderer.supports_energy_swirl(atlas_width, atlas_height)",
), "native pre-clear EnergySwirl highp/atlas capability gate")

render = PATCHER[PATCHER.find("pub(crate) fn render_terrain_and_hud("):]
preflight = render.find("energy_swirl_layers_supported(")
native_validation = render.find("self.renderer.validate_frame_v1(packet.descriptor(), generation)?;")
clear = render.find("self.begin_frame(generation, frame_clear)?")
if min(preflight, native_validation, clear) < 0 or not preflight < native_validation < clear:
    raise SystemExit("FAIL: energy-swirl metadata and precision must be rejected before GLES2 frame clear")

lightning = PATCHER.find("if !self.lightning_scratch.is_empty()")
swirl = PATCHER.find("// EnergySwirlLayer is a separate unlit ONE/ONE pass")
additive = PATCHER.find("// Ordinary additive entities follow the vanilla energy-swirl pass.")
if min(lightning, swirl, additive) < 0 or not lightning < swirl < additive:
    raise SystemExit("FAIL: native entity pass order must be lightning -> EnergySwirlLayer -> ordinary additive")

wgsl_lightning = GFX.find("if !frame.lightning.bolts.is_empty() && !oit_on")
wgsl_swirl = GFX.find("if swirl_quads > 0 && !oit_on")
wgsl_additive = GFX.find("if additive_quads > 0 && !oit_on")
if min(wgsl_lightning, wgsl_swirl, wgsl_additive) < 0 or not wgsl_lightning < wgsl_swirl < wgsl_additive:
    raise SystemExit("FAIL: native order no longer matches pinned WGPU lightning -> swirl -> additive ordering")

require(BRIDGE_H + BRIDGE_CPP, (
    "pavo_gles2_supports_energy_swirl(PavoGles2Handle* handle, int atlas_width, int atlas_height)",
    "handle->renderer.supports_energy_swirl(atlas_width, atlas_height) ? 1 : 0",
), "native highp/atlas-size capability bridge")

print("PASS: pinned vanilla EnergySwirlLayer CPU metadata, GLES2 shader, precision gate, bridge, blend/depth state and WGPU pass order")
