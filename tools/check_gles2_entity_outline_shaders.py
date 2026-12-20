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
    paths: dict[str, Path] = {}
    for name, stage in stages.items():
        path = root / f"{name}.{stage}"
        path.write_text(shaders[name], encoding="utf-8")
        paths[name] = path
        subprocess.run([validator, "-S", stage, str(path)], check=True)
        print(f"PASS: {name} compiles as GLSL ES 1.00 {stage}")

    programs = (
        ("kSilhouetteVertexShader", "kSilhouetteFragmentShader"),
        ("kFullscreenVertexShader", "kSobelFragmentShader"),
        ("kFullscreenVertexShader", "kBlurXFragmentShader"),
        ("kFullscreenVertexShader", "kBlurYFragmentShader"),
        ("kFullscreenVertexShader", "kBlitFragmentShader"),
    )
    for vertex_name, fragment_name in programs:
        subprocess.run(
            [validator, "-l", str(paths[vertex_name]), str(paths[fragment_name])],
            check=True,
        )
        print(f"PASS: {vertex_name} + {fragment_name} varying link")

