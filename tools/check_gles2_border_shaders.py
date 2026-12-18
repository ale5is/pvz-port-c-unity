#!/usr/bin/env python3
"""Compile and verify the dedicated Android 5 world-border GLSL ES 1.00 shaders."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


if len(sys.argv) != 3:
    raise SystemExit("usage: check_gles2_border_shaders.py <gles2_border_renderer.cpp> <glslangValidator>")

source_path = Path(sys.argv[1]).resolve()
validator = sys.argv[2]
source = source_path.read_text(encoding="utf-8")
pattern = re.compile(r'const char\* (kBorder\w+Shader) = R"GLSL\((.*?)\)GLSL";', re.DOTALL)
shaders = dict(pattern.findall(source))
expected = {"kBorderVertexShader": "vert", "kBorderFragmentShader": "frag"}
missing = sorted(set(expected) - set(shaders))
if missing:
    raise SystemExit(f"Missing embedded border shaders: {missing}")

vertex = shaders["kBorderVertexShader"]
fragment = shaders["kBorderFragmentShader"]
for marker in (
    "#version 100",
    "precision highp float;",
    "varying highp vec2 v_uv;",
    "clip.z = 2.0 * clip.z - clip.w;",
    "vec4(a_position + u_model_offset, 1.0)",
    "v_uv = a_uv + vec2(u_texture_offset);",
):
    if marker not in vertex:
        raise SystemExit("Border vertex shader is missing " + marker)
for marker in (
    "#version 100",
    "precision highp float;",
    "varying highp vec2 v_uv;",
    "if (texel.a == 0.0) discard;",
    "gl_FragColor = texel * u_color;",
):
    if marker not in fragment:
        raise SystemExit("Border fragment shader is missing " + marker)

with tempfile.TemporaryDirectory(prefix="pavo-gles2-border-shaders-") as directory:
    root = Path(directory)
    for name, stage in expected.items():
        path = root / f"{name}.{stage}"
        path.write_text(shaders[name], encoding="utf-8")
        subprocess.run([validator, "-S", stage, str(path)], check=True)
        print(f"PASS: {name} compiles as GLSL ES 1.00")

print("PASS: border shaders use matching highp varyings and WebGPU-to-GL depth remap")
