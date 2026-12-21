#!/usr/bin/env python3
"""Extract and compile the exact GLSL ES shaders embedded in the native GLES2 renderer."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_glsl_contract import prepare_fragment_shader, prepare_precision_shader

if len(sys.argv) != 3:
    raise SystemExit("usage: check_gles2_embedded_shaders.py <renderer.cpp> <glslangValidator>")

source_path = Path(sys.argv[1]).resolve()
validator = sys.argv[2]
source = source_path.read_text(encoding="utf-8")
pattern = re.compile(r'const char\* (k\w+) = R"GLSL\((.*?)\)GLSL";', re.DOTALL)
shaders = dict(pattern.findall(source))
expected = {
    "kVertexShader": "vert",
    "kSolidFragmentShader": "frag",
    "kTranslucentFragmentShader": "frag",
    "kWaterMaskFragmentShader": "frag",
    "kEntityShadowFragmentShader": "frag",
    "kEnergySwirlFragmentShader": "frag",
}
missing = sorted(set(expected) - set(shaders))
if missing:
    raise SystemExit(f"Missing embedded GLES2 shaders: {missing}")
if "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_glint_uv;\n#else\nvarying mediump vec2 v_glint_uv;\n#endif" not in shaders["kVertexShader"]:
    raise SystemExit("Entity vertex shader must preserve atlas-origin precision for energy-swirl sampling")
entity_varying_block = """#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_atlas_origin;
varying highp vec2 v_atlas_scale;
varying highp vec4 v_color;
#else
varying mediump vec2 v_atlas_origin;
varying mediump vec2 v_atlas_scale;
varying mediump vec4 v_color;
#endif"""
for name in ("kVertexShader", "kSolidFragmentShader", "kTranslucentFragmentShader", "kEntityShadowFragmentShader"):
    if entity_varying_block not in shaders[name]:
        raise SystemExit(name + " must match highp/mediump entity varying precision")
entity_color_block = """#if PAVO_FRAGMENT_HIGHP
varying highp vec4 v_color;
#else
varying mediump vec4 v_color;
#endif"""
if entity_color_block not in shaders["kEnergySwirlFragmentShader"]:
    raise SystemExit("Energy-swirl fragment must match vertex colour varying precision")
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
):
    if marker not in shaders["kVertexShader"]:
        raise SystemExit("Entity vertex normal material shader is missing " + marker)
if "uniform float u_direct_uv;" not in shaders["kVertexShader"] or "clip.xy * 0.5 + vec2(clip.w * 0.5), clip.w" not in shaders["kVertexShader"]:
    raise SystemExit("Entity vertex shader must expose the clip-projected varying for End portal textureProj")
if "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec3 v_local;" not in shaders["kVertexShader"]:
    raise SystemExit("Entity projected varying must use the shared highp/mediump precision contract")

with tempfile.TemporaryDirectory(prefix="pavo-gles2-shaders-") as directory:
    root = Path(directory)
    for name, stage in expected.items():
        variants = []
        if stage == "frag":
            shader_source = shaders[name]
            if name == "kSolidFragmentShader" and ("dFdx(v_local)" not in shader_source or "dFdy(v_local)" not in shader_source or "#ifdef PAVO_NO_STANDARD_DERIVATIVES" not in shader_source):
                raise SystemExit("Solid shader must retain derivative and GLES2 fallback shader paths")
            if name == "kTranslucentFragmentShader" and ("lod_faded" in shader_source or "u_lod_fade_code" in shader_source):
                raise SystemExit("Translucent terrain must not use solid-terrain LOD dithering")
            if name == "kTranslucentFragmentShader":
                for marker in (
                    "uniform sampler2D u_glint_item;",
                    "uniform float u_glint_alpha;",
                    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_glint_uv;\n#else\nvarying mediump vec2 v_glint_uv;\n#endif",
                    "overlay == 7.0 || overlay == 8.0 || overlay == 33.0",
                    "texture2D(u_glint_item, v_glint_uv)",
                    "color.rgb += glint.rgb * glint.rgb;",
                    "uniform sampler2D u_glint_armor;",
                    "uniform float u_glint_offset_u;",
                    "uniform float u_glint_offset_v;",
                    "overlay == 36.0",
                    "u_glint_offset_u",
                    "u_glint_offset_v",
                    "texture2D(u_glint_armor, armor_uv)",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Item-glint entity shader is missing " + marker)
            if name == "kTranslucentFragmentShader":
                item_glint = shader_source.find("if ((overlay == 7.0 || overlay == 8.0 || overlay == 33.0)")
                armor_glint = shader_source.find("else if (overlay == 36.0")
                fog = shader_source.find("float environmental_span =", armor_glint)
                if min(item_glint, armor_glint, fog) < 0 or not item_glint < armor_glint < fog:
                    raise SystemExit("Item and armor glint must be composited before entity fog, in upstream overlay order")
                for marker in (
                    "vec3 entity_vertex_color = v_color.rgb;",
                    "if (u_direct_uv > 0.5 && !gl_FrontFacing)",
                    "entity_vertex_color = vec3(v_atlas_origin, v_atlas_scale.x);",
                    "vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);",
                    "if (color.a < alpha_cutoff) discard;",
                    "if (u_direct_uv > 0.5 && v_atlas_scale.y > 0.5 && !gl_FrontFacing) discard;",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Entity fragment front/back/cull material shader is missing " + marker)
                color_start = shader_source.find("vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);")
                alpha_discard = shader_source.find("if (color.a < alpha_cutoff) discard;", color_start)
                cull_discard = shader_source.find("if (u_direct_uv > 0.5 && v_atlas_scale.y > 0.5 && !gl_FrontFacing) discard;", alpha_discard)
                overlay_mix = shader_source.find("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);", cull_discard)
                lightmap = shader_source.find("color.rgb *= light;", overlay_mix)
                if min(color_start, alpha_discard, cull_discard, overlay_mix, lightmap) < 0 or not color_start < alpha_discard < cull_discard < overlay_mix < lightmap:
                    raise SystemExit("Entity texture/alpha/cull/OverlayTexture/lightmap order changed from Horizon WGSL")
                if "entity_directional_light(" in shader_source or "float normal_w" in shader_source or "normal_mode" in shader_source:
                    raise SystemExit("Entity directional lighting and normal.w interpretation must happen in the vertex stage")
                for marker in (
                    "vec4 glint = u_glint_alpha * texture2D(u_glint_item, v_glint_uv);",
                    "vec4 glint = u_glint_alpha * texture2D(u_glint_armor, armor_uv);",
                    "color.rgb += glint.rgb * glint.rgb;",
                    "color.a = max(color.a, u_glint_alpha);",
                    "float alpha_cutoff = mix(0.01, 0.1, step(0.5, u_direct_uv));",
                    "if (color.a < alpha_cutoff) discard;",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Entity glint composition is missing " + marker)
                if "u_glint_ticks" in shader_source:
                    raise SystemExit("GLES2 fragment shader must receive normalized CPU scroll phases, not large millisecond ticks")
                portal_markers = (
                    "uniform vec4 u_end_portal_sprites[2];",
                    "uniform float u_shader_game_time;",
                    "vec3 portal_color(int index)",
                    "vec3 portal_sample(vec4 rect, vec4 projected)",
                    "vec2 st = fract(projected.xy / projected.w);",
                    "rect.xy + st * rect.zw",
                    "vec4 portal_layer(vec4 p, float layer)",
                    "radians(mod(layer * layer * 2.0 + layer * 18.0, 360.0))",
                    "float k = (4.5 - layer / 4.0) * 2.0;",
                    "17.0 / layer * v.w",
                    "(2.0 + layer / 1.5) * (u_shader_game_time * 1.5) * v.w",
                    "0.5 * v.x + 0.25 * v.w",
                    "0.5 * v.y + 0.25 * v.w",
                    "float layers = overlay == 9.0 ? 15.0 : 16.0;",
                    "for (int i = 0; i < 16; ++i)",
                    "portal_sample(u_end_portal_sprites[0], projected) * portal_color(0)",
                    "portal_sample(u_end_portal_sprites[1], portal_layer(projected, float(i + 1))) * portal_color(i)",
                    "if (v_local.z <= 0.0001) discard;",
                    "vec4 color = vec4(portal, 1.0);",
                    "color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);",
                    "gl_FragColor = color;",
                )
                for marker in portal_markers:
                    if marker not in shader_source:
                        raise SystemExit("Vanilla End portal shader is missing " + marker)
                if shader_source.count("if (index ==") != 16:
                    raise SystemExit("End portal shader must preserve all 16 vanilla layer colours")
                portal_branch = shader_source.find("if (u_direct_uv > 0.5 && (overlay == 9.0 || overlay == 10.0))")
                crack_uv = shader_source.find("if (is_crumbling)")
                if portal_branch < 0 or not portal_branch < crack_uv:
                    raise SystemExit("End portal projected sampling must run before ordinary entity UV/normal/light processing")
                for marker in (
                    "uniform float u_crumbling;",
                    "uniform vec2 u_crumbling_sprite;",
                    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_glint_uv;\n#else\nvarying mediump vec2 v_glint_uv;\n#endif",
                    "bool is_crumbling = u_crumbling > 0.5 && (overlay == 11.0 || overlay == 12.0);",
                    "float stage = floor(v_glint_uv.x + 0.5);",
                    "vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));",
                    "vec2 origin = slot * 64.0;",
                    "floor(fract(v_uv) * extent)",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Vanilla breaking-crack shader is missing " + marker)
                crack_uv = shader_source.find("if (is_crumbling)")
                atlas_sample = shader_source.find("vec4 texel = texture2D(u_terrain_atlas, atlas_uv);")
                shared_fog = shader_source.find("float environmental_span =", atlas_sample)
                if min(crack_uv, atlas_sample, shared_fog) < 0 or not crack_uv < atlas_sample < shared_fog:
                    raise SystemExit("Breaking-crack UV selection must precede the shared atlas sample and entity fog")
            if name == "kWaterMaskFragmentShader":
                if "gl_FragColor = vec4(0.0);" not in shader_source:
                    raise SystemExit("Water-mask fragment shader must write zero for a colour-masked depth-only pass")
                if "discard" in shader_source or "texture2D" in shader_source:
                    raise SystemExit("Water-mask fragment shader must not alpha-test or sample the atlas")
            if name == "kEntityShadowFragmentShader":
                if "discard;" in shader_source:
                    raise SystemExit("Entity-shadow fragment shader must not alpha-discard its shadow silhouette")
                for marker in (
                    "texture2D(u_terrain_atlas",
                    "texture2D(u_lightmap",
                    "u_fog_range",
                    "float tint_alpha = v_color.a;",
                    "vec4 color = vec4(texel.rgb * v_color.rgb, texel.a * tint_alpha);",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Entity-shadow fragment shader lost required atlas/light/fog/vertex-alpha input: " + marker)
                if "mix(v_color.a, 1.0" in shader_source:
                    raise SystemExit("Entity-shadow fragment shader must not force direct-UV vertex alpha to 1.0")
            if name == "kEnergySwirlFragmentShader":
                for marker in (
                    "vec2 sprite_size = (low + high * 256.0) / 257.0;",
                    "floor(v_glint_uv * u_atlas_size + vec2(0.5))",
                    "min(floor(fract(v_uv) * extent), extent - vec2(1.0))",
                    "if (texel.a < 0.1) discard;",
                    "texel.rgb * (128.0 / 255.0)",
                    "max(environmental_fog, distance_fog) * u_fog_color.a",
                ):
                    if marker not in shader_source:
                        raise SystemExit("Vanilla EnergySwirlLayer shader is missing " + marker)
            for highp in (True, False):
                precision = "highp" if highp else "mediump"
                for derivatives in (True, False):
                    derivative = "derivatives" if derivatives else "fallback"
                    variants.append((
                        precision + "-" + derivative,
                        prepare_fragment_shader(
                            shader_source, derivatives=derivatives, fragment_highp=highp
                        ),
                    ))
        else:
            for highp in (True, False):
                precision = "highp" if highp else "mediump"
                variants.append((
                    precision,
                    prepare_precision_shader(shaders[name], fragment_highp=highp),
                ))
        for variant, shader_source in variants:
            path = root / f"{name}-{variant}.{stage}"
            path.write_text(shader_source, encoding="utf-8")
            subprocess.run([validator, "-S", stage, str(path)], check=True)
            print(f"PASS: embedded {name} ({variant}) compiles as GLSL ES 1.00")

    # Standalone stage compilation cannot catch varying precision/type
    # mismatches. Link the shared vertex stage against both fragments that
    # consume v_local in highp and mediump configurations.
    for precision in ("highp", "mediump"):
        vertex = root / f"kVertexShader-{precision}.{expected['kVertexShader']}"
        for fragment_name in ("kSolidFragmentShader", "kTranslucentFragmentShader", "kEnergySwirlFragmentShader"):
            fragment = root / f"{fragment_name}-{precision}-derivatives.frag"
            subprocess.run([validator, "-l", str(vertex), str(fragment)], check=True)
            print(f"PASS: {precision} linked vertex/{fragment_name} GLSL ES 1.00 varying contract")

if source.count("#ifdef GL_FRAGMENT_PRECISION_HIGH") != 5:
    raise SystemExit("All five embedded fragment shaders must include the GLES2 precision fallback")
print("PASS: all five embedded fragment shaders include the optional-highp fallback")

renderer = source_path.read_text(encoding="utf-8")
translucent_match = re.search(r'const char\* kTranslucentFragmentShader = R"GLSL\((.*?)\)GLSL";', renderer, re.DOTALL)
if not translucent_match:
    raise SystemExit("Missing translucent fragment shader")
if "lod_faded" in translucent_match.group(1) or "u_lod_fade_code" in translucent_match.group(1):
    raise SystemExit("Translucent water/glass must stay whole during the solid LOD dither transition")
print("PASS: translucent terrain keeps Horizon's non-dithered fade path")
