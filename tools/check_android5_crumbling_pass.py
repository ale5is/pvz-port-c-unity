#!/usr/bin/env python3
"""Verify the GLES2 destroy-stage material pass against pinned Horizon."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "upstream/horizon-078"
NATIVE = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
BUILD = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
HUD_PATCHER = (ROOT / "patches/horizon-078/gles2-frame-v1-hud-check.py").read_text(encoding="utf-8")
CPP = (NATIVE / "gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
HEADER = (NATIVE / "gles2_terrain_renderer.h").read_text(encoding="utf-8")
BRIDGE = (NATIVE / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
BRIDGE_HEADER = (NATIVE / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
FRAME_HEADER = (NATIVE / "horizon_gles2_frame_v1.h").read_text(encoding="utf-8")
WGSL = (UPSTREAM / "crates/horizon-client-render/src/entity.wgsl").read_text(encoding="utf-8")
BREAKING = (UPSTREAM / "crates/horizon-client-render/src/breaking.rs").read_text(encoding="utf-8")
GFX = (UPSTREAM / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")

def require(source: str, marker: str, label: str) -> None:
    if marker not in source:
        raise SystemExit(f"FAIL: {label} is missing {marker!r}")

def ordered(source: str, markers: tuple[str, ...], label: str) -> None:
    positions = [source.find(marker) for marker in markers]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise SystemExit(f"FAIL: {label} is missing or out of order: {markers!r}")

def shader(name: str) -> str:
    match = re.search(rf'const char\* {re.escape(name)} = R"GLSL\((.*?)\)GLSL";', CPP, re.DOTALL)
    if not match:
        raise SystemExit(f"FAIL: embedded shader {name} is missing")
    return match.group(1)

# Pin the source contract: q(u) occupies low 16 bits, q(v) high 16 bits.
require(BREAKING, "(x.clamp(0.0, 1.0) * 65535.0).round() as u32", "stage_light quantization")
require(BREAKING, "q(u0) | (q(v0) << 16)", "stage_light component packing")
require(WGSL, "round(packed_origin * size)", "vanilla quantized stage-origin reconstruction")
require(WGSL, "round(sprite_size * size)", "vanilla destroy-stage extent")
require(WGSL, "floor(fract(uv) * extent)", "vanilla projected crack UV")
require(GFX, "src_factor: wgpu::BlendFactor::Dst", "vanilla crumbling RGB source blend")
require(GFX, "dst_factor: wgpu::BlendFactor::Src", "vanilla crumbling RGB destination blend")
require(GFX, "alpha: wgpu::BlendComponent::REPLACE", "vanilla crumbling alpha replacement")
require(GFX, "constant: 10,", "vanilla crumbling constant depth bias")
require(GFX, "slope_scale: 1.0,", "vanilla crumbling slope depth bias")

# Frame v1 field 62 and entity field 39 remain the only inputs; no ABI extension.
require(BUILD, "decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)", "Frame field 62 decode")
require(BUILD, "NativeFrameEntityPassV1::CrumblingOpaque", "opaque crumbling native material pass")
require(BUILD, "NativeFrameEntityPassV1::CrumblingTranslucent", "translucent crumbling native material pass")
require(BUILD, "pub(crate) fn crumbling_sprite_supported", "field 62 sprite rectangle validation")
require(BUILD, "pub(crate) fn crumbling_layers_supported", "per-quad stage-origin validation")
require(FRAME_HEADER, "const bool crumbling = overlay == 11u || overlay == 12u;", "native destroy-stage overlay classification")
require(FRAME_HEADER, "const bool packed_uv_metadata = beacon || end_portal || crumbling || energy_swirl;", "shared packed UV metadata classification for destroy stages, End Portal, energy swirls and beacon")
require(FRAME_HEADER, "native.atlas_origin[0] = packed_uv_metadata ? 0.0f", "discard unused block-entity normals for unlit native materials")
require(FRAME_HEADER, "native.glint_uv[0] = static_cast<float>(packed_light & 0xffffu) / 65535.0f;", "low-word stage origin transport")
require(FRAME_HEADER, "native.glint_uv[1] = static_cast<float>(packed_light >> 16u) / 65535.0f;", "high-word stage origin transport")
require(BUILD, "source[2].normal[0] = 1;", "block-entity breaking source-normal fixture")
require(BUILD, "assert_eq!(vertex.atlas_origin, [0.0; 2]);", "block-entity normal discard test")
require(FRAME_HEADER, "native.atlas_scale[0] = packed_uv_metadata ? 0.0f", "discard unused block-entity normals for unlit cracks, energy swirls and beacon")
require(BUILD, "Crumbling overlays require their dedicated ordered material pass", "generic entity pass fail-closed guard")
require(BUILD, "draw_frame_entity_pass_v1", "Rust/C ABI native Frame v1 crumbling draw")

# The CPU resolves the 16-bit stage origin against the real atlas dimensions,
# copies that rectangle into a small stage texture, and leaves only local UVs
# for GLES2 mediump fragment arithmetic (Mali-450/Utgard has no fragment highp).
require(CPP, "varying mediump vec2 v_glint_uv;", "GLES2-mediump-safe entity varying")
require(CPP, "uniform float u_crumbling;", "crumbling material selector")
require(CPP, "uniform vec2 u_crumbling_sprite;", "destroy-stage extent uniform")
require(CPP, "floor(fract(v_uv) * extent)", "per-fragment projected crack UV")
require(CPP, "origin_u * entity_atlas_width + 0.5f", "CPU pixel-origin reconstruction")
require(CPP, "origin_v * entity_atlas_height + 0.5f", "CPU pixel-origin reconstruction")
require(CPP, "glCopyTexSubImage2D(GL_TEXTURE_2D, 0, destination_x, destination_y,\n                                crumbling_stage_origin_x_[stage], crumbling_stage_origin_y_[stage]", "framebuffer atlas sprite copy into packed stage grid")
require(CPP, "glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, crumbling_stage_texture_width_", "packed stage texture allocation")
require(CPP, "crumbling_stage_texture_ready_", "packed stage texture allocation lifecycle")
require(CPP, "destination_x = static_cast<GLint>((stage % 4) * 64)", "packed 4-column stage atlas layout")
require(CPP, "destination_y = static_cast<GLint>((stage / 4) * 64)", "packed 3-row stage atlas layout")
require(CPP, "sprite_width > 64 || sprite_height > 64", "mediump-safe sprite extent cap")
require(CPP, "glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));", "framebuffer state restoration")
require(CPP, "glGetIntegerv(GL_FRAMEBUFFER_BINDING, &previous_framebuffer);", "framebuffer state capture")
require(CPP, "GL_FRAMEBUFFER_COMPLETE", "shared atlas framebuffer validation")
require(CPP, "GL_NEAREST", "pixel-exact stage texture filtering")
prepare_start = CPP.find("bool Gles2TerrainRenderer::prepare_crumbling_atlas(")
prepare_end = CPP.find("bool Gles2TerrainRenderer::upload_buffer(", prepare_start)
draw_start = CPP.find("bool Gles2TerrainRenderer::draw_entity_batch(")
copy_at = CPP.find("glCopyTexSubImage2D(", prepare_start)
if min(prepare_start, prepare_end, draw_start, copy_at) < 0 or not prepare_start < copy_at < prepare_end < draw_start:
    raise SystemExit("FAIL: shared-atlas sprite copies must complete in pre-clear preparation, never in the draw pass")
prepare_body = CPP[prepare_start:prepare_end]
for marker in (
    "glGetIntegerv(GL_FRAMEBUFFER_BINDING, &previous_framebuffer);",
    "glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));",
    "const GLenum copy_restore_error = glGetError();",
    "status != GL_FRAMEBUFFER_COMPLETE",
    "glCopyTexSubImage2D(GL_TEXTURE_2D, 0, destination_x, destination_y,",
):
    require(prepare_body, marker, "prepare-only framebuffer state/copy contract")
if prepare_body.count("glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));") < 3:
    raise SystemExit("FAIL: crumbling preparation must restore the previous framebuffer on validation, copy-error and success paths")
entity_draw_start = CPP.find("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_draw_end = CPP.find("void Gles2TerrainRenderer::draw(", entity_draw_start)
entity_draw = CPP[entity_draw_start:entity_draw_end]
ordered(entity_draw, (
    "local.glint_uv[0] = static_cast<float>(stage_index);",
    "crumbling_vertices.push_back(local);",
    "upload_vertices = crumbling_vertices.data();",
    "glBufferData(GL_ARRAY_BUFFER, required_bytes, upload_vertices, GL_STREAM_DRAW);",
    "draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0,",
    "crumbling_stage_texture_, crumbling_stage_texture_width_,",
), "single ordered draw through the packed destroy-stage texture")
if "CrumblingStageRange" in entity_draw or "crumbling_ranges" in entity_draw:
    raise SystemExit("FAIL: packed stage atlas must preserve source quad order without stage-range regrouping")
require(CPP, "glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO)", "separate crumbling RGB/alpha blend")
require(CPP, "crumbling_atlas_texture_ != entity_atlas_texture", "draw pass must use the atlas validated before frame clear")
require(CPP, "crumbling_stage_origin_x_[stage] == origin_x", "prepared stage-origin lookup")
require(CPP, "stage_index = stage;", "per-vertex lookup of the pre-copied stage slot")
require(CPP, "local.glint_uv[0] = static_cast<float>(stage_index);", "stage-origin to packed-grid slot mapping")
require(CPP, "Crumbling stage origin was not prepared before frame clear", "draw pass fail-closed stage mapping")
require(CPP, "vertices[i].color[0] != 255 || vertices[i].color[1] != 255", "vanilla white crack tint validation")
require(CPP, "std::fabs(item.uv[0]) > 2.0f || std::fabs(item.uv[1]) > 2.0f", "mediump-safe vanilla projected UV bounds")
require(CPP, "std::fabs(vertices[i].uv[0]) > 2.0f || std::fabs(vertices[i].uv[1]) > 2.0f", "draw-time mediump-safe projected UV validation")
require(CPP, "GLES2 crumbling quad has mixed destroy-stage atlas origins", "native per-quad stage-origin validation")
require(CPP, "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);", "reversed-Z crumbling depth test")
require(CPP, "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);", "crumbling and energy-swirl no-depth-write state")
require(CPP, "if (see_through || polygon_offset || entity_shadow || crumbling)", "crumbling back-face cull state")
require(CPP, "if (polygon_offset || entity_shadow || crumbling)", "crumbling polygon-offset state")
entity_draw_start = CPP.find("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_draw_end = CPP.find("void Gles2TerrainRenderer::draw(", entity_draw_start)
entity_draw = CPP[entity_draw_start:entity_draw_end]
draw_guard = entity_draw.find("TerrainDrawBindings draw_bindings;")
blend_state = entity_draw.find("glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO)")
if draw_guard < 0 or blend_state < 0 or draw_guard > blend_state:
    raise SystemExit("FAIL: crumbling blend/depth/cull/polygon-offset state must be scoped and restored")
for marker in ("glBlendFuncSeparate", "GL_DEPTH_FUNC", "GL_DEPTH_WRITEMASK", "GL_CULL_FACE", "GL_POLYGON_OFFSET_FILL", "GL_POLYGON_OFFSET_FACTOR", "GL_POLYGON_OFFSET_UNITS"):
    require(CPP, marker, "TerrainDrawBindings crumbling state restoration")
require(HEADER, "bool crumbling = false, bool translucent_crumbling = false", "native draw API material flags")
require(HEADER, "bool prepare_crumbling_atlas(GLuint entity_atlas_texture", "pre-clear stage texture preparation API")
require(BRIDGE_HEADER, "pavo_gles2_draw_frame_entity_pass_v1", "C ABI native Frame v1 material draw declaration")
require(BRIDGE_HEADER, "pavo_gles2_prepare_frame_crumbling_atlas_v1", "pre-clear Frame v1 atlas FFI declaration")
require(BRIDGE, "pavo_gles2_draw_frame_entity_pass_v1", "C ABI native Frame v1 material draw implementation")
require(BRIDGE, "pavo_gles2_prepare_frame_crumbling_atlas_v1", "pre-clear Frame v1 atlas FFI implementation")
require(BRIDGE, "Destroy-stage textures larger than 64x64 are unsupported", "mediump resource-pack fail-closed policy")

vertex_shader = shader("kVertexShader")
translucent_shader = shader("kTranslucentFragmentShader")
shadow_shader = shader("kEntityShadowFragmentShader")
require(translucent_shader, "float overlay = mix(floor(v_material.y * 255.0 + 0.5)", "entity overlay declaration")
require(translucent_shader, "bool is_crumbling = u_crumbling > 0.5 && (overlay == 11.0 || overlay == 12.0);", "crumbling branch selector")
require(translucent_shader, "vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));", "packed 4x3 destroy-stage slot selection")
require(translucent_shader, "vec2 origin = slot * 64.0;", "packed stage slot pixel origin")
require(translucent_shader, "CRUMBLING_UV_BEGIN", "crumbling atlas UV branch in entity shader")
require(translucent_shader, "varying mediump vec2 v_glint_uv;", "mediump local entity UV input")
require(vertex_shader, "if (abs(normal_w) >= 0.5)", "zero-normal crumbling bypasses per-vertex directional lighting")
require(vertex_shader, "front_color *= entity_directional_light(normal);", "per-vertex entity directional lighting")
require(translucent_shader, "if (u_direct_uv > 0.5 && !gl_FrontFacing)", "fragment selects the precomputed back-face colour")
if "entity_directional_light(" in translucent_shader or "normal_mode" in translucent_shader:
    raise SystemExit("FAIL: destroy-stage fragment path must not reinterpret or relight zero normals")
if "CRUMBLING_UV_BEGIN" in shadow_shader or "u_crumbling" in shadow_shader or "is_crumbling" in shadow_shader:
    raise SystemExit("FAIL: crumbling shader code must not leak into the shadow-only fragment program")
ordered(translucent_shader, (
    "float overlay = mix(",
    "bool is_crumbling =",
    "if (is_crumbling)",
    "float stage = floor(v_glint_uv.x + 0.5);",
    "vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));",
    "vec2 origin = slot * 64.0;",
    "vec2 local = min(floor(fract(v_uv) * extent), extent - vec2(1.0));",
    "atlas_uv = (origin + local + vec2(0.5)) / u_atlas_size;",
    "vec4 texel = texture2D(u_terrain_atlas, atlas_uv);",
), "entity overlay decode, crumbling UV, shared atlas sample and fog")
crumbling_atlas_sample = translucent_shader.find("vec4 texel = texture2D(u_terrain_atlas, atlas_uv);")
crumbling_fog = translucent_shader.find("float environmental_span =", crumbling_atlas_sample)
if crumbling_atlas_sample < 0 or crumbling_fog < crumbling_atlas_sample:
    raise SystemExit("FAIL: ordinary entity fog must remain after the crumbling/shared-atlas sample; ignore the earlier End portal fog branch")
require(BUILD, "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;", "native Frame v1 pre-clear stage-atlas preparation")
require(FRAME_HEADER, "if (crumbling && color != 0xffffffffu)", "native vanilla white crack tint validation")
require(BRIDGE, "const auto& entity_field = fields[38u];", "pre-clear borrowed field 39 scan")
require(BRIDGE, "const auto& sprite_field = fields[61u];", "pre-clear borrowed field 62 scan")
require(BRIDGE, "unique_stage_count >= unique_origins.size()", "native ten-unique-stage cap")
require(HUD_PATCHER, "self.renderer.upload_hud_patches(&frame_hud)?;", "shared-atlas patches uploaded before stage sprite copies")
ordered(HUD_PATCHER, (
    "self.renderer.ensure_hud_initialized(&frame_hud)?;",
    "self.renderer.upload_hud_patches(&frame_hud)?;",
    "frame_hud.patches.clear();",
), "HUD initialization, patch upload and patch ownership transfer")
ordered(BUILD, (
    "self.renderer.ensure_hud_initialized(&frame_hud)?;",
    "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
    "self.renderer.prepare_weather(&self.weather_scratch)?;",
    "let framebuffer_size = self.begin_frame(generation, frame_clear)?;",
), "HUD atlas initialization, crumbling sprite pre-copy and frame clear")

# Vanilla ordering is intentionally split across the opaque and translucent phases.
ordered(BUILD, (
    "NativeFrameEntityPassV1::Default",
    "NativeFrameEntityPassV1::Text",
    "NativeFrameEntityPassV1::TranslucentItem",
    "NativeFrameEntityPassV1::CrumblingOpaque",
    "NativeFrameEntityPassV1::Shadow",
    "NativeFrameEntityPassV1::WaterMask",
), "opaque crumbling before shadow and water-mask batches")
ordered(BUILD, (
    "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;",
    "NativeFrameEntityPassV1::TranslucentParticle",
    "if frame_outline_after_terrain && !outline_primary.is_empty()",
    "NativeFrameEntityPassV1::CrumblingTranslucent",
    "if let Some((uniform, white_uv)) = cloud_draw",
    "if !self.weather_scratch.is_empty()",
), "translucent crumbling after translucent terrain/outlines and before weather")

if "matches!(vertex.layer & 0xffff, 9..=12)" in BUILD:
    raise SystemExit("FAIL: preflight still rejects the newly implemented crumbling overlays")
print("PASS: GLES2 crumbling overlays 11/12 match pinned stage packing, UV, blend/depth state, FFI and vanilla pass order")
