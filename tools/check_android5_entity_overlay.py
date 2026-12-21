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
shader = (repo / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
vanilla = (root / "crates/horizon-client-render/src/overlay.rs").read_text(encoding="utf-8")
native_build = (repo / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
beacon = (root / "crates/horizon-client-render/src/block_entity_render.rs").read_text(encoding="utf-8")
entity_wgsl = (root / "crates/horizon-client-render/src/entity.wgsl").read_text(encoding="utf-8")
generated_shader_path = root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
if not generated_shader_path.is_file() or generated_shader_path.read_text(encoding="utf-8") != shader:
    raise SystemExit("Android native build must compile the exact checked GLES2 terrain/entity shader source")

guard = "!matches!(overlay, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0"
filter_list = "&[0, 1, 5, 6, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36]"
if runtime.count(guard) != 1 or runtime.count(filter_list) != 1:
    raise SystemExit("GLES2 Runtime must admit the exact vanilla overlay set and route hurt/TNT/creeper/beacon overlays through the default entity pass")
if "overlay != 1 && overlay != 5" in runtime or "&[0, 7, 8, 9, 10, 36]" in runtime:
    raise SystemExit("GLES2 Runtime still rejects or drops vanilla OverlayTexture material groups")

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
if actual_alpha != alpha_values:
    raise SystemExit(f"GLES2 white overlay alpha table differs from pinned OverlayTexture: {actual_alpha}")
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

# Independent numeric oracle for Horizon Vertex::normal.w's packed material markers.
normal_values = ((0, False, False), (1, True, False), (127, False, True), (-127, False, True))
for packed_w, expect_cull, expect_light in normal_values:
    normal_w = packed_w / 127.0
    actual_cull = normal_w > 0.0 and normal_w < 0.5
    actual_light = abs(normal_w) >= 0.5
    if (actual_cull, actual_light) != (expect_cull, expect_light):
        raise SystemExit(f"Entity normal.w policy mismatch for packed value {packed_w}")
native = (root / "crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
for marker in (
    "vertex.normal[0] as f32 / 127.0",
    "vertex.normal[1] as f32 / 127.0",
    "vertex.normal[2] as f32 / 127.0",
    "vertex.normal[3] as f32 / 127.0",
):
    if marker not in native:
        raise SystemExit("GLES2 entity adapter must preserve packed face normals: " + marker)
if "out.cull = select(0u, 1u, normal.w > 0.0 && normal.w < 0.5);" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed the normal.w back-face cull policy")
if "if abs(normal.w) >= 0.5 {" not in entity_wgsl or "entity_light(-normal.xyz, globals.time.y != 0.0)" not in entity_wgsl:
    raise SystemExit("Pinned WGPU entity shader changed directional/two-sided normal lighting")
translucent_start = shader.find("const char* kTranslucentFragmentShader")
translucent_end = shader.find(")GLSL", translucent_start)
shadow_start = shader.find("const char* kEntityShadowFragmentShader")
shadow_end = shader.find(")GLSL", shadow_start)
if min(translucent_start, translucent_end, shadow_start, shadow_end) < 0:
    raise SystemExit("Could not isolate embedded GLES2 entity shaders")
translucent_shader = shader[translucent_start:translucent_end]
shadow_shader = shader[shadow_start:shadow_end]
if "float normal_w = v_atlas_scale.y;" in shadow_shader or "gl_FrontFacing" in shadow_shader:
    raise SystemExit("Entity face-normal material policy must not leak into the separate shadow-only shader")
normal_start = translucent_shader.find("float normal_w = v_atlas_scale.y;")
normal_cull = translucent_shader.find("!gl_FrontFacing) discard;", normal_start)
normal_light = translucent_shader.find("entity_vertex_color *= entity_directional_light(entity_normal);", normal_start)
color_start = translucent_shader.find("vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);", normal_start)
normal_helper = translucent_shader.find("float entity_directional_light(vec3 normal)")
normal_helper_end = translucent_shader.find("\n}", normal_helper)
if min(normal_start, normal_cull, normal_light, color_start, normal_helper) < 0 or not (normal_start < normal_cull < normal_light < color_start):
    raise SystemExit("GLES2 entity normal culling and directional lighting must be in kTranslucentFragmentShader and applied before texture/overlay/lightmap")
helper = translucent_shader[normal_helper:normal_helper_end]
for marker in (
    "normalize(vec3(0.2, 1.0, -0.7))",
    "normalize(vec3(-0.2, u_nether_lighting > 0.5 ? -1.0 : 1.0, 0.7))",
    "* 0.6 + 0.4",
):
    if marker not in helper:
        raise SystemExit("GLES2 entity directional lighting differs from minecraft_mix_light: " + marker)
if "if (normal_w < 0.0 && !gl_FrontFacing) entity_normal = -entity_normal;" not in translucent_shader:
    raise SystemExit("GLES2 two-sided entity materials must use the opposite normal on back faces")
if "entity_vertex_color *= entity_directional_light(entity_normal);" not in translucent_shader:
    raise SystemExit("GLES2 entity vertex colour must receive directional lighting before OverlayTexture mixing")
print("GLES2 hurt/TNT/creeper/beacon overlay parity, packed beacon preflight/UV conversion, numeric fract-wrap oracle, unlit state and pre-lightmap ordering: PASS")
print("GLES2 entity normal/cull/two-sided lighting parity and packed-byte truth table: PASS")
