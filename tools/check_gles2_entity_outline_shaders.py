#!/usr/bin/env python3
"""Compile every embedded GLES2 entity-outline shader and link its programs."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path


if len(sys.argv) != 3:
    raise SystemExit(
        "usage: check_gles2_entity_outline_shaders.py "
        "<gles2_entity_outline_renderer.cpp> <glslangValidator>"
    )

source_path = Path(sys.argv[1])
validator = sys.argv[2]
source = source_path.read_text(encoding="utf-8")

stages = {
    "kSilhouetteVertexShader": "vert",
    "kSilhouetteFragmentShader": "frag",
    "kFullscreenVertexShader": "vert",
    "kSobelFragmentShader": "frag",
    "kBlurXFragmentShader": "frag",
    "kBlurYFragmentShader": "frag",
    "kBlitFragmentShader": "frag",
}
pattern = re.compile(
    r'const char\*\s+(k[A-Za-z0-9_]+Shader)\s*=\s*R"GLSL\((.*?)\)GLSL";',
    re.DOTALL,
)
shaders = {name: body for name, body in pattern.findall(source)}
if set(shaders) != set(stages):
    missing = sorted(set(stages) - set(shaders))
    extra = sorted(set(shaders) - set(stages))
    raise SystemExit(f"Entity-outline shader inventory mismatch; missing={missing}, extra={extra}")

for name, stage in stages.items():
    if "#version 100" not in shaders[name].splitlines()[0]:
        raise SystemExit(f"{name} is not explicitly GLSL ES 1.00")
    if stage == "frag":
        if "#ifdef GL_FRAGMENT_PRECISION_HIGH" not in shaders[name]:
            raise SystemExit(f"{name} is missing the GLES2 optional-highp branch")
        if "#else" not in shaders[name] or "precision mediump float;" not in shaders[name]:
            raise SystemExit(f"{name} is missing the GLES2 mediump fallback")

with tempfile.TemporaryDirectory(prefix="pavo-gles2-entity-outline-shaders-") as temp:
    root = Path(temp)
    vertex_paths: dict[str, Path] = {}
    fragment_paths: dict[tuple[str, str], Path] = {}
    for name, stage in stages.items():
        if stage == "vert":
            path = root / f"{name}.{stage}"
            path.write_text(shaders[name], encoding="utf-8")
            vertex_paths[name] = path
            subprocess.run([validator, "-S", stage, str(path)], check=True)
            print(f"PASS: {name} compiles as GLSL ES 1.00 {stage}")
            continue

        precision_directive = "#ifdef GL_FRAGMENT_PRECISION_HIGH"
        if shaders[name].count(precision_directive) != 1:
            raise SystemExit(f"{name} must have exactly one optional-highp branch")
        for precision, branch in (("highp", "#if 1"), ("mediump", "#if 0")):
            variant = shaders[name].replace(precision_directive, branch, 1)
            path = root / f"{name}_{precision}.frag"
            path.write_text(variant, encoding="utf-8")
            fragment_paths[(name, precision)] = path
            subprocess.run([validator, "-S", stage, str(path)], check=True)
            print(f"PASS: {name} compiles as GLSL ES 1.00 {precision}")

    programs = (
        ("kSilhouetteVertexShader", "kSilhouetteFragmentShader"),
        ("kFullscreenVertexShader", "kSobelFragmentShader"),
        ("kFullscreenVertexShader", "kBlurXFragmentShader"),
        ("kFullscreenVertexShader", "kBlurYFragmentShader"),
        ("kFullscreenVertexShader", "kBlitFragmentShader"),
    )
    for vertex_name, fragment_name in programs:
        for precision in ("highp", "mediump"):
            subprocess.run(
                [
                    validator,
                    "-l",
                    str(vertex_paths[vertex_name]),
                    str(fragment_paths[(fragment_name, precision)]),
                ],
                check=True,
            )
            print(f"PASS: {vertex_name} + {fragment_name} {precision} varying link")
