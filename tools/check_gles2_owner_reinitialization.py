#!/usr/bin/env python3
"""Fail closed if GLES2 release/reinitialize breaks EGL thread ownership."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_gles2_owner_reinitialization.py <cpp-source-root>")

source = (Path(sys.argv[1]).resolve() / "gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)

def body(signature, next_signature):
    start = code.find(signature)
    end = code.find(next_signature, start)
    if start < 0 or end < 0:
        raise SystemExit("BLOCKED: cannot isolate " + signature)
    return code[start:end]

initialize = body(
    "bool Gles2TerrainRenderer::initialize(",
    "\nbool Gles2TerrainRenderer::update_atlas_layer(",
)
release = body(
    "void Gles2TerrainRenderer::release()",
    "\n}  // namespace pavo",
)
abandon = body(
    "void Gles2TerrainRenderer::abandon_context()",
    "\nvoid Gles2TerrainRenderer::release()",
)

if not re.search(r'bind_or_check_owner_thread\("initialize"\)', initialize):
    raise SystemExit("BLOCKED: initialize() must bind/check the EGL owner before GL work")
release_call = re.search(r"(?m)^\s*release\(\);\s*$", initialize)
first_gl = re.search(r"create_programs\(\)|upload_texture\(", initialize)
if not release_call or not first_gl or release_call.start() > first_gl.start():
    raise SystemExit("BLOCKED: initialize() must release old resources before recreating GL resources")
if "owner_thread_set_ = false;" in release:
    raise SystemExit("BLOCKED: release() must preserve owner identity for same-context reinitialization")
if "owner_thread_set_ = false;" not in abandon:
    raise SystemExit("BLOCKED: abandon_context() must invalidate owner identity after EGL context loss")
if not re.search(r"if \(!check_owner_thread\(\"release\"\)\) return;", release):
    raise SystemExit("BLOCKED: release() must enforce EGL owner-thread affinity")
if not re.search(r"if \(!bind_or_check_owner_thread\(\"initialize\"\)\) return false;", initialize):
    raise SystemExit("BLOCKED: initialize() must reject a different EGL owner thread")

print("PASS: release preserves same-context owner; abandon_context invalidates it; initialize enforces thread affinity.")
