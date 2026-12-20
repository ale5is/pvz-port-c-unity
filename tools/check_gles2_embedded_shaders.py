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
}
missing = sorted(set(expected) - set(shaders))
if missing:
    raise SystemExit(f"Missing embedded GLES2 shaders: {missing}")
if "varying mediump vec2 v_glint_uv;" not in shaders["kVertexShader"]:
    raise SystemExit("Entity vertex shader must retain the GLES2-mediump-safe stage-local UV attribute")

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
                    "varying mediump vec2 v_glint_uv;",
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
                fog = shader_source.find("float environmental_span =")
                if min(item_glint, armor_glint, fog) < 0 or not item_glint < armor_glint < fog:
                    raise SystemExit("Item and armor glint must be composited before entity fog, in upstream overlay order")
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
                for marker in (
                    "uniform float u_crumbling;",
                    "uniform vec2 u_crumbling_sprite;",
                    "varying mediump vec2 v_glint_uv;",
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
                for marker in ("texture2D(u_terrain_atlas", "texture2D(u_lightmap", "u_fog_range", "float tint_alpha = mix(v_color.a, 1.0, step(0.5, u_direct_uv));"):
                    if marker not in shader_source:
                        raise SystemExit("Entity-shadow fragment shader lost required atlas/light/fog input: " + marker)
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

if source.count("#ifdef GL_FRAGMENT_PRECISION_HIGH") != 4:
    raise SystemExit("All four embedded fragment shaders must include the GLES2 precision fallback")
print("PASS: all four embedded fragment shaders include the optional-highp fallback")

renderer = source_path.read_text(encoding="utf-8")
translucent_match = re.search(r'const char\* kTranslucentFragmentShader = R"GLSL\((.*?)\)GLSL";', renderer, re.DOTALL)
if not translucent_match:
    raise SystemExit("Missing translucent fragment shader")
if "lod_faded" in translucent_match.group(1) or "u_lod_fade_code" in translucent_match.group(1):
    raise SystemExit("Translucent water/glass must stay whole during the solid LOD dither transition")
print("PASS: translucent terrain keeps Horizon's non-dithered fade path")
