#!/usr/bin/env python3
"""Fail closed if GLES2 initialize() loses thread ownership after release()."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_gles2_owner_reinitialization.py <cpp-source-root>")

root = Path(sys.argv[1]).resolve()
renderer = root / "gles2_terrain_renderer.cpp"
source = renderer.read_text(encoding="utf-8")

# Strip comments before checking so documentation cannot satisfy the contract.
code = re.sub(r"/\\*.*?\\*/|//[^\\n]*", "", source, flags=re.S)
start = code.find("bool Gles2TerrainRenderer::initialize(")
end = code.find("\nbool Gles2TerrainRenderer::update_atlas_layer(", start)
if start < 0 or end < 0:
    raise SystemExit("BLOCKED: cannot isolate GLES2 initialize()")
initialize = code[start:end]

release = re.search(r"(?m)^\\s*release\\(\\);\\s*$", initialize)
if not release:
    raise SystemExit("BLOCKED: initialize() no longer clears the previous renderer")
rebind = re.search(
    r'bind_or_check_owner_thread\\("initialize"\\)',
    initialize[release.end():],
)
if not rebind:
    raise SystemExit(
        "BLOCKED: release() clears owner_thread_set_; initialize() must rebind "
        "the current EGL thread before creating GL programs or textures"
    )
first_gl = re.search(r"create_programs\\(\\)|upload_texture\\(", initialize)
if not first_gl or release.end() > len(initialize) or release.end() + rebind.start() > first_gl.start():
    raise SystemExit("BLOCKED: EGL owner is not restored before GL resource creation")

cleanup = re.search(
    r"void Gles2TerrainRenderer::release\\(\\)(.*?)\\n}",
    code,
    re.S,
)
if not cleanup or "owner_thread_set_ = false;" not in cleanup.group(1):
    raise SystemExit("BLOCKED: release() ownership reset changed; re-audit lifecycle")

print("PASS: GLES2 reinitialization restores EGL owner-thread identity before GL allocations.")
