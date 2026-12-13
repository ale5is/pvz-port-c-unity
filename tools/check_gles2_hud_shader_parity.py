#!/usr/bin/env python3
"""Compile the exact HUD GLSL ES 1.00 shaders and compare their WGSL blend contracts."""
import ast
from pathlib import Path
import re
import subprocess
import sys
import tempfile


if len(sys.argv) not in (4, 5):
    raise SystemExit(
        "usage: check_gles2_hud_shader_parity.py <gles2_hud_renderer.cpp> "
        "<hud.wgsl> <hud.rs> [glslangValidator]"
    )

renderer_path = Path(sys.argv[1]).resolve()
wgsl_path = Path(sys.argv[2]).resolve()
hud_rs_path = Path(sys.argv[3]).resolve()
validator = sys.argv[4] if len(sys.argv) == 5 else None
renderer = renderer_path.read_text(encoding="utf-8")
wgsl = wgsl_path.read_text(encoding="utf-8")
hud_rs = hud_rs_path.read_text(encoding="utf-8")


def c_shader(name: str) -> str:
    match = re.search(
        rf"const char\* {re.escape(name)}\s*=\s*((?:\"(?:\\.|[^\"\\])*\"\s*)+);",
        renderer,
        re.DOTALL,
    )
    if not match:
        raise SystemExit(f"Missing embedded HUD shader {name}")
    literals = re.findall(r'"(?:\\.|[^"\\])*"', match.group(1))
    return "".join(ast.literal_eval(literal) for literal in literals)


vertex = c_shader("kVertexShader")
fragment = c_shader("kFragmentShader")
crosshair = c_shader("kCrosshairShader")
portal = c_shader("kPortalShader")

shader_contracts = {
    "HUD vertex": (
        "attribute vec2 a_position;", "attribute vec2 a_uv;", "attribute vec4 a_color;",
        "attribute float a_depth;", "attribute vec2 a_glint_uv;", "p=a_position*u_screen.z",
        "a_depth*2.0-1.0", "v_proj=vec4(clip.xy*0.5+0.5,clip.zw)",
    ),
    "HUD fragment": (
        "mask<0.1", "u_screen.w*texture2D(u_glint,v_glint_uv)",
        "g.rgb*g.rgb", "c.a<0.004",
    ),
    "HUD crosshair fragment": (
        "texture2D(u_atlas,v_uv)*v_color", "if(c.a==0.0) discard;", "gl_FragColor=c;",
    ),
    "HUD End portal fragment": (
        "fract(p.xy/p.w)", "17.0/n*v.w", "(u_portal[2].x*1.5)",
        "gl_FragColor=vec4(c,1.0);",
    ),
}
for label, source, markers in (
    ("HUD vertex", vertex, shader_contracts["HUD vertex"]),
    ("HUD fragment", fragment, shader_contracts["HUD fragment"]),
    ("HUD crosshair fragment", crosshair, shader_contracts["HUD crosshair fragment"]),
    ("HUD End portal fragment", portal, shader_contracts["HUD End portal fragment"]),
):
    for marker in markers:
        if marker not in source:
            raise SystemExit(f"{label} is missing {marker}")

for label, marker in (
    ("WGPU main HUD alpha cutoff", "if c.a < 0.004 { discard; }"),
    ("WGPU crosshair zero-alpha cutoff", "if c.a == 0.0 { discard; }"),
    ("WGPU End portal opaque output", "return vec4(c, 1.0);"),
):
    if marker not in wgsl:
        raise SystemExit(f"Pinned WGPU HUD shader is missing {label}")

if "if(c.a<0.004) discard;" not in fragment or "if(c.a==0.0) discard;" not in crosshair:
    raise SystemExit("GLES2 main and crosshair shaders must preserve their distinct WGPU alpha cutoffs")
if "if (run.blend == 1)" not in renderer or "glUseProgram(crosshair_program_)" not in renderer:
    raise SystemExit("Blend::Invert must dispatch through the dedicated fs_crosshair GLES2 program")
if "compile_shader(GL_FRAGMENT_SHADER, kCrosshairShader" not in renderer:
    raise SystemExit("The dedicated WGPU-equivalent crosshair fragment shader is not compiled")
if "glDeleteProgram(crosshair_program_)" not in renderer or "crosshair_program_ = portal_program_ = 0" not in renderer:
    raise SystemExit("The crosshair program must be released and abandoned with the EGL context")

wgsl_colors_match = re.search(
    r"const PORTAL_COLORS = array<vec3<f32>, 16>\((.*?)\);", wgsl, re.DOTALL
)
if not wgsl_colors_match:
    raise SystemExit("Pinned WGPU HUD shader is missing the 16-entry portal color table")
wgsl_colors = re.findall(
    r"vec3\(([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)\)", wgsl_colors_match.group(1)
)
gles_colors = re.findall(
    r"vec3\(([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)\)", portal
)
expected_gles_colors = [wgsl_colors[0], *wgsl_colors[:15]]
if len(wgsl_colors) != 16 or gles_colors != expected_gles_colors:
    raise SystemExit("GLES2 End portal colors/layer order differ from WGPU's end_sky + 15 portal layers")

blend_contracts = (
    ("Alpha", "GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA", "wgpu::BlendState::ALPHA_BLENDING"),
    ("Invert", "GL_ONE_MINUS_DST_COLOR, GL_ONE_MINUS_SRC_COLOR, GL_ONE, GL_ZERO", "wgpu::BlendFactor::OneMinusDst"),
    ("Additive", "GL_ONE, GL_ONE, GL_ONE, GL_ONE", "wgpu::BlendFactor::One"),
    ("Depth", "glDepthFunc(GL_LEQUAL); glDepthMask(GL_TRUE);", "wgpu::LoadOp::Clear(1.0)"),
    ("Vignette", "GL_ZERO, GL_ONE_MINUS_SRC_COLOR, GL_ZERO, GL_ONE", "wgpu::BlendFactor::OneMinusSrc"),
    ("EndPortal", "case 5: glDisable(GL_BLEND);", "wgpu::BlendState::REPLACE"),
)
for name, gl_marker, wgpu_marker in blend_contracts:
    if gl_marker not in renderer or wgpu_marker not in hud_rs:
        raise SystemExit(f"GLES2/WGPU HUD blend contract differs or is missing for {name}")

if validator:
    shaders = {
        "hud.vert": vertex,
        "hud-main.frag": fragment,
        "hud-crosshair.frag": crosshair,
        "hud-end-portal.frag": portal,
    }
    with tempfile.TemporaryDirectory(prefix="pavo-gles2-hud-shaders-") as directory:
        root = Path(directory)
        for filename, source in shaders.items():
            path = root / filename
            if not source.lstrip().startswith("#version"):
                source = "#version 100\n" + source
            path.write_text(source, encoding="utf-8")
            stage = "vert" if filename.endswith(".vert") else "frag"
            subprocess.run([validator, "-S", stage, str(path)], check=True)
            print(f"PASS: embedded {filename} compiles as GLSL ES 1.00")
else:
    print("SKIP: GLSL compilation requires the glslangValidator argument")

print("PASS: HUD vertex transform, main alpha/glint, crosshair cutoff and portal layers match pinned WGPU shader behavior")
print("PASS: all six GLES2 HUD blend/depth modes match the pinned WGPU pipeline definitions")
