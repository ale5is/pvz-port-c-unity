from __future__ import annotations

import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_entity_overlay.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
repo = Path(__file__).resolve().parents[1]
runtime_path = root / "crates/horizon-client/src/android/gles2_egl.rs"
runtime = runtime_path.read_text(encoding="utf-8")
generated_shader_path = root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
if not generated_shader_path.is_file():
    raise SystemExit("Android native build did not install its production GLES2 terrain/entity shader source")
shader = generated_shader_path.read_text(encoding="utf-8")
build_rs = (root / "crates/horizon-android/build.rs").read_text(encoding="utf-8")
if build_rs.count('.file(native.join("gles2_terrain_renderer.cpp"))') != 1:
    raise SystemExit("Android native build must compile the generated production GLES2 terrain/entity shader source")
entity_draw_start = shader.find("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_draw_end = shader.find("bool Gles2TerrainRenderer::clear_depth_for_hand()", entity_draw_start)
if min(entity_draw_start, entity_draw_end) < 0:
    raise SystemExit("Generated production GLES2 shader is missing the entity material draw path")
entity_draw = shader[entity_draw_start:entity_draw_end]
if not re.search(
    r"if\s*\(additive\)\s*\{.*?glBlendFunc\(GL_SRC_ALPHA, GL_ONE\);.*?\}\s*else\s*\{.*?"
    r"glBlendFuncSeparate\(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,\s*GL_ONE, GL_ONE_MINUS_SRC_ALPHA\);",
    entity_draw,
    re.S,
):
    raise SystemExit("Generated production GLES2 entity shader must preserve additive blending and WGPU alpha-component blending")
vanilla = (root / "crates/horizon-client-render/src/overlay.rs").read_text(encoding="utf-8")
native_build = (repo / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
native_frame_header = (repo / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h").read_text(encoding="utf-8")
beacon = (root / "crates/horizon-client-render/src/block_entity_render.rs").read_text(encoding="utf-8")
entity_wgsl = (root / "crates/horizon-client-render/src/entity.wgsl").read_text(encoding="utf-8")
gfx = (root / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
backend = (root / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")
entity_batch = (root / "crates/horizon-client-render/src/gfx/entity_batch.rs").read_text(encoding="utf-8")

entity_guard = "frame.entities.iter().any(|vertex| !entity_overlay_supported(vertex.layer))"
additive_guard = "frame.additive.iter().any(|vertex| !additive_entity_overlay_supported(vertex.layer))"
material_error = "entity overlays outside supported vanilla materials, additive geometry outside the vanilla dragon-eye overlay, or see-through geometry outside the vanilla name-tag overlay"
if runtime.count(entity_guard) != 1 or runtime.count(additive_guard) != 1 or runtime.count(material_error) != 1:
    raise SystemExit("GLES2 Runtime must admit the exact vanilla entity/additive overlay set and preserve inert SDR HDR/OIT metadata")
metadata_guard = "if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)"
if runtime.find(metadata_guard) < 0 or runtime.find(metadata_guard) > runtime.find(entity_guard):
    raise SystemExit("GLES2 Runtime must reject reserved/mixed per-quad metadata before applying the SDR-inert tier/OIT overlay allowlist")
if "NativeFrameEntityPassV1::Additive" not in native_build:
    raise SystemExit("GLES2 Runtime must submit Frame.additive through the native additive entity material pass")
if "frame_entity_hand_overlay_supported" not in native_frame_header or "overlay == 0u || overlay == 1u || overlay == 7u || overlay == 8u" not in native_frame_header:
    raise SystemExit("Native GLES2 hand pass must admit the exact vanilla hand overlay set")
if "overlay != 1 && overlay != 5" in runtime or "&[0, 7, 8, 9, 10, 36]" in runtime:
    raise SystemExit("GLES2 Runtime still rejects or drops vanilla OverlayTexture material groups")
for marker in (
    "fn entity_overlay_supported(layer: u32) -> bool",
    "matches!(layer & 0xffff, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36)",
    "fn additive_entity_overlay_supported(layer: u32) -> bool",
    "(layer & 0xffff) == 2",
    "0xfe00_0000",
):
    if marker not in native_build:
        raise SystemExit("GLES2 native generator is missing inert HDR/OIT metadata or reserved-bit policy: " + marker)

backend_improved = backend.find("if self.improved_transparency {")
backend_hdr = backend.find("if self.hdr_enabled {")
backend_runtime = backend.find(".render_game_frame(")
if min(backend_improved, backend_hdr, backend_runtime) < 0 or not (backend_improved < backend_hdr < backend_runtime):
    raise SystemExit("Gles2GameBackend must reject Improved Transparency and HDR before passing Frame v1 to Runtime")
oit_start = gfx.find("let oit_on = self.improved_transparency")
oit_end = gfx.find(";", oit_start)
if min(oit_start, oit_end) < 0 or "self.native.is_none()" not in gfx[oit_start:oit_end]:
    raise SystemExit("WGPU must keep OIT disabled whenever the native GLES2 backend is active")
if "if oit && layer & OIT_ENTITY != 0" not in entity_batch or "if oit {" not in entity_batch or "self.combined.extend_from_slice(additive);" not in entity_batch:
    raise SystemExit("Pinned EntityBatch must interpret OIT tags only when OIT is enabled and otherwise retain the dragon additive batch")
additive_start = gfx.find("let additive_descriptor = wgpu::RenderPipelineDescriptor")
additive_end = gfx.find("let additive_pipeline = device.create_render_pipeline", additive_start)
if min(additive_start, additive_end) < 0 or 'entry_point: Some("fs_celestial")' not in gfx[additive_start:additive_end]:
    raise SystemExit("Pinned WGPU additive entities must use fs_celestial")
if "fn fs_celestial(in: Out)" not in entity_wgsl or "return textureSample(atlas, atlas_sampler, in.uv) * in.color * in.light_color;" not in entity_wgsl:
    raise SystemExit("Pinned WGPU fs_celestial texture/colour/light contract changed")
if "const float celestial_mode = celestial ? 1.0f : (additive ? 2.0f : 0.0f);" not in entity_draw:
    raise SystemExit("Generated GLES2 renderer must select fs_celestial-equivalent mode for every additive batch")
if not re.search(r"if\s*\(u_celestial\s*>\s*1\.5\)\s*\{.*?gl_FragColor\s*=\s*texel\s*\*\s*v_color\s*\*\s*vec4\(light,\s*1\.0\)", shader, re.S):
    raise SystemExit("Generated GLES2 additive mode must match fs_celestial before alpha cutoff/fog")

alpha_values = [242, 229, 216, 203, 191, 178, 165, 152, 140, 127, 114, 101, 89, 76, 63]
vanilla_table = re.search(r"let vanilla = \[\s*([0-9,\s]+)\s*\];", vanilla)
if vanilla_table is None:
    raise SystemExit("Pinned OverlayTexture regression oracle is missing its vanilla alpha table")
upstream_alpha = [int(value) for value in re.findall(r"\d+", vanilla_table.group(1))]
if upstream_alpha != [255, *alpha_values]:
    raise SystemExit(f"GLES2 white overlay alpha table differs from pinned OverlayTexture oracle: {upstream_alpha}")
shader_start = shader.find("float white_overlay_alpha(float column)")
shader_end = shader.find("vec4 entity_overlay_texel(float overlay)", shader_start)
overlay_end = shader.find("void main()", shader_end)
if min(shader_start, shader_end, overlay_end) < 0:
    raise SystemExit("GLES2 entity fragment shader is missing its OverlayTexture helpers")
white_shader = shader[shader_start:shader_end]
actual_alpha = [int(value) for value in re.findall(r"return\s+(\d+)\.0\s*/\s*255\.0", white_shader)]
if actual_alpha != [255, *alpha_values]:
    raise SystemExit(f"GLES2 white overlay alpha table differs from pinned OverlayTexture: {actual_alpha}")
actual_columns = [
    (float(threshold), int(value))
    for threshold, value in re.findall(
        r"if\s*\(column\s*<\s*([0-9.]+)\)\s*return\s*(\d+)\.0\s*/\s*255\.0",
        white_shader,
    )
]
expected_columns = [(index + 0.5, value) for index, value in enumerate([255, *alpha_values][:-1])]
if actual_columns != expected_columns or not re.search(r"return\s+63\.0\s*/\s*255\.0\s*;", white_shader):
    raise SystemExit(
        f"GLES2 white overlay column mapping is shifted or incomplete: {actual_columns}"
    )
overlay_shader = shader[shader_end:overlay_end]
for marker in (
    "overlay == 1.0 || overlay == 8.0",
    "178.0 / 255.0",
    "overlay == 5.0",
    "63.0 / 255.0",
    "overlay >= 16.0 && overlay < 32.0",
    "white_overlay_alpha(overlay - 16.0)",
):
    if marker not in overlay_shader:
        raise SystemExit("GLES2 entity OverlayTexture shader is missing " + marker)
if "HURT_TEXEL: [u8; 4] = [255, 0, 0, 0xB2]" not in vanilla or "pub fn white_alpha(u: u32)" not in vanilla:
    raise SystemExit("Pinned upstream OverlayTexture oracle changed; re-audit the native shader")
if shader.count("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);") != 1:
    raise SystemExit("Entity overlay must be mixed exactly once before lighting")
mix_at = shader.find("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);")
light_at = shader.find("color.rgb *= light;", mix_at)
glint_at = shader.find("if ((overlay == 7.0", light_at)
if not (0 <= mix_at < light_at < glint_at):
    raise SystemExit("OverlayTexture must be applied before lightmap and glint")
if "u_direct_uv > 0.5 ? entity_overlay_texel(overlay) : vec4(1.0)" not in shader:
    raise SystemExit("Terrain materials must not inherit entity OverlayTexture effects")
if "beacon_layers_supported" not in native_build or "vertex.light != quad[0].light" not in native_build:
    raise SystemExit("Beacon overlay 6 must validate uniform packed V-range metadata before framebuffer clear")
if "glint_uv: if packed_uv_metadata" not in native_build or "let beacon = overlay == 6" not in native_build:
    raise SystemExit("Beacon overlay 6 must preserve its packed V-range in the spare GLES2 glint-UV attribute")
if "v_glint_uv.x + fract(v_uv.y) * v_glint_uv.y" not in shader:
    raise SystemExit("Beacon overlay 6 must wrap the atlas V coordinate exactly like entity.wgsl")
beacon_branch = shader.find("} else if (overlay == 6.0) {")
direct_branch = shader.find("if (u_direct_uv > 0.5) {", shader.find("bool is_crumbling"))
sample_at = shader.find("texture2D(u_terrain_atlas, atlas_uv)", direct_branch)
if not (0 <= direct_branch < beacon_branch < sample_at):
    raise SystemExit("Beacon UV remapping must occur only in the direct-UV entity path and before atlas sampling")
if "overlay == 2.0 || overlay == 4.0 || overlay == 6.0" not in shader:
    raise SystemExit("Beacon beams must remain unlit like the pinned WGPU entity material")
if "float tint_alpha = v_color.a;\n    if (u_direct_uv > 0.5 && overlay != 6.0) tint_alpha = 1.0;" not in shader:
    raise SystemExit("Beacon overlay 6 must preserve the solid/glow vertex alpha while other direct-UV entity flags remain normalized")
if "if in.overlay == 6u { uv.y = in.wrap.x + fract(in.uv.y) * in.wrap.y; }" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed its Beacon overlay UV-wrap reference; re-audit GLES2 parity")
if "textureSample(atlas, atlas_sampler, uv) * select(in.back_color, in.color, front)" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed vertex-colour alpha multiplication; re-audit Beacon glow parity")
# Independent numeric oracle for the exact fract-based scrolling UV rule.
# 0x8000_4000 is the packed 0.25 origin / 0.5 sprite height used by the Rust fixture.
packed_wrap = 0x80004000
wrap_origin = (packed_wrap & 0xFFFF) / 65535.0
wrap_range = (packed_wrap >> 16) / 65535.0
for source_v, expected_v in ((-0.25, 0.625), (0.0, 0.25), (0.25, 0.375), (0.75, 0.625), (1.0, 0.25), (1.25, 0.375)):
    wrapped_v = wrap_origin + (source_v - int(source_v // 1)) * wrap_range
    if abs(wrapped_v - expected_v) > 0.00002:
        raise SystemExit(f"Beacon UV wrap numeric oracle failed for v={source_v}: {wrapped_v} != {expected_v}")
for marker in ("layer: 6,", "let wrap = q(s.v0) | q(s.v1 - s.v0) << 16;", "light: self.wrap"):
    if marker not in beacon:
        raise SystemExit("Pinned BeaconRenderer wrap contract is missing " + marker)
if "abgr(255)" not in beacon or "abgr(32)" not in beacon or "color: vertex.color.to_le_bytes()" not in native_build:
    raise SystemExit("BeaconRenderer solid/glow alpha must survive the Rust entity converter as RGBA8")

# Independent numeric oracle for Horizon's Snorm8x4 conversion and packed material markers.
def snorm8(packed):
    return max(-127, packed) / 127.0
normal_values = ((0, False, False), (1, True, False), (127, False, True), (-127, False, True), (-128, False, True), (-63, False, False))
def culls_back(packed_w):
    normal_w = snorm8(packed_w)
    return normal_w > 0.0 and normal_w < 0.5
def directional_light(packed_w):
    return abs(snorm8(packed_w)) >= 0.5
if snorm8(-128) != -1.0:
    raise SystemExit("WGPU Snorm8x4 minimum byte must clamp to -1.0")
for packed_w, expect_cull, expect_light in normal_values:
    if (culls_back(packed_w), directional_light(packed_w)) != (expect_cull, expect_light):
        raise SystemExit(f"Entity normal.w policy mismatch for packed value {packed_w}")
if culls_back(1) == culls_back(0) or culls_back(1) == culls_back(127):
    raise SystemExit("Packed CULL_BACK marker must remain distinct from unlit and directional-light normals")
# The WGPU cull flag is flat per quad. Reject only mixed cull classes; per-vertex
# directional-light normals remain legal when their cull class is the same.
if len({culls_back(value) for value in (0, -127, -128, 127, -63)}) != 1:
    raise SystemExit("Uniform non-culling entity quad fixture is invalid")
if len({culls_back(value) for value in (1, 1, 0, 1)}) == 1:
    raise SystemExit("Mixed flat cull modes must be rejected before upload")
native = (repo / "upstream/horizon-078/crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
for marker in (
    "snorm8(vertex.normal[0])",
    "snorm8(vertex.normal[1])",
    "snorm8(vertex.normal[2])",
    "snorm8(vertex.normal[3])",
    "fn snorm8(value: i8) -> f32",
    "fn entity_culls_back(normal_w: i8) -> bool",
    "let normal_w = snorm8(normal_w);",
    "entity_culls_back(vertex.normal[3]) == cull_back",
    "signed_normalized_byte_clamps_minus_128",
    "entity_quad_requires_uniform_flat_cull_mode",
    "entity_quad_allows_per_vertex_lighting_modes_when_cull_mode_matches",
):
    if marker not in native:
        raise SystemExit("GLES2 entity adapter is missing packed normal/cull validation: " + marker)
for marker in (
    "fn snorm8(value: i8) -> f32",
    "fn entity_culls_back(normal_w: i8) -> bool",
    "let normal_w = snorm8(normal_w);",
    "entity_culls_back(vertex.normal[3]) == cull_back",
    "signed_normalized_byte_clamps_minus_128",
):
    if marker not in native_build:
        raise SystemExit("GLES2 native generator is missing flat cull validation: " + marker)
if "out.cull = select(0u, 1u, normal.w > 0.0 && normal.w < 0.5);" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed the normal.w back-face cull policy")
if "if abs(normal.w) >= 0.5 {" not in entity_wgsl or "entity_light(-normal.xyz, globals.time.y != 0.0)" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed directional/two-sided normal lighting")
vertex_start = shader.find("const char* kVertexShader")
vertex_end = shader.find(")GLSL", vertex_start)
translucent_start = shader.find("const char* kTranslucentFragmentShader")
translucent_end = shader.find(")GLSL", translucent_start)
shadow_start = shader.find("const char* kEntityShadowFragmentShader")
shadow_end = shader.find(")GLSL", shadow_start)
if min(vertex_start, vertex_end, translucent_start, translucent_end, shadow_start, shadow_end) < 0:
    raise SystemExit("Could not isolate embedded GLES2 entity shaders")
vertex_shader = shader[vertex_start:vertex_end]
translucent_shader = shader[translucent_start:translucent_end]
shadow_shader = shader[shadow_start:shadow_end]
if "gl_FrontFacing" in shadow_shader:
    raise SystemExit("Entity face-normal material policy must not leak into the separate shadow-only shader")
if "float tint_alpha = v_color.a;" not in shadow_shader or "mix(v_color.a, 1.0" in shadow_shader:
    raise SystemExit("Overlay-14 entity shadow shader must preserve interpolated vertex alpha")
if "vec4 color = vec4(texel.rgb * v_color.rgb, texel.a * tint_alpha);" not in shadow_shader:
    raise SystemExit("Overlay-14 entity shadow shader must multiply texture alpha by vertex alpha")
if "textureSample(atlas, atlas_sampler, in.uv) * in.color" not in entity_wgsl or "color *= in.light_color;" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shadow must preserve in.color alpha and light colour")
for marker in (
    "uniform float u_nether_lighting;",
    "float entity_directional_light(vec3 normal)",
    "float normal_w = a_atlas_scale.y;",
    "float cull_back = (normal_w > 0.0 && normal_w < 0.5) ? 1.0 : 0.0;",
    "front_color *= entity_directional_light(normal);",
    "back_color *= entity_directional_light(-normal);",
    "v_atlas_origin = back_color.rg;",
    "v_atlas_scale = vec2(back_color.b, cull_back);",
    "v_color = vec4(front_color, a_color.a);",
    "u_direct_uv < 0.5 && u_emissive_layer_count > 0",
):
    if marker not in vertex_shader:
        raise SystemExit("GLES2 per-vertex entity material shader is missing " + marker)
helper_start = vertex_shader.find("float entity_directional_light(vec3 normal)")
helper_end = vertex_shader.find("\n}", helper_start)
helper = vertex_shader[helper_start:helper_end]
for marker in (
    "normalize(vec3(0.2, 1.0, -0.7))",
    "normalize(vec3(-0.2, u_nether_lighting > 0.5 ? -1.0 : 1.0, 0.7))",
    "* 0.6 + 0.4",
):
    if marker not in helper:
        raise SystemExit("GLES2 per-vertex directional lighting differs from minecraft_mix_light: " + marker)
for marker in (
    "vec3 entity_vertex_color = v_color.rgb;",
    "if (u_direct_uv > 0.5 && !gl_FrontFacing)",
    "entity_vertex_color = vec3(v_atlas_origin, v_atlas_scale.x);",
    "vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);",
    "if (color.a < alpha_cutoff) discard;",
    "if (u_direct_uv > 0.5 && v_atlas_scale.y > 0.5 && !gl_FrontFacing) discard;",
):
    if marker not in translucent_shader:
        raise SystemExit("GLES2 fragment entity front/back/cull selection is missing " + marker)
color_start = translucent_shader.find("vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);")
alpha_discard = translucent_shader.find("if (color.a < alpha_cutoff) discard;", color_start)
cull_discard = translucent_shader.find("if (u_direct_uv > 0.5 && v_atlas_scale.y > 0.5 && !gl_FrontFacing) discard;", alpha_discard)
overlay_mix = translucent_shader.find("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);", cull_discard)
lightmap = translucent_shader.find("color.rgb *= light;", overlay_mix)
if min(color_start, alpha_discard, cull_discard, overlay_mix, lightmap) < 0 or not color_start < alpha_discard < cull_discard < overlay_mix < lightmap:
    raise SystemExit("Entity texture/alpha/cull/OverlayTexture/lightmap order must match Horizon WGSL")
if "entity_directional_light(" in translucent_shader or "float normal_w" in translucent_shader or "normal_mode" in translucent_shader:
    raise SystemExit("Entity directional lighting and normal.w interpretation must happen per vertex, not per fragment")
print("GLES2 entity normal/cull/two-sided per-vertex lighting parity and flat-cull validation: PASS")

