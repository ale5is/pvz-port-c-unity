#!/usr/bin/env python3
"""Verify Rust/C++ ownership of a GLES2 handle after EGL context loss."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 3:
    raise SystemExit(
        "usage: check_gles2_abandoned_handle_ownership.py <native-cpp-root> <native-build-script>"
    )

root = Path(sys.argv[1]).resolve()
bridge = (root / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
generator = Path(sys.argv[2]).read_text(encoding="utf-8")

def uncomment(source):
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)

bridge = uncomment(bridge)
generator = uncomment(generator)

def extract(source, start, end, label):
    a = source.find(start)
    b = source.find(end, a)
    if a < 0 or b < 0:
        raise SystemExit("BLOCKED: cannot isolate " + label)
    return source[a:b]

abandon = extract(
    bridge, 'extern "C" void pavo_gles2_abandon(',
    'extern "C" int pavo_gles2_initialize(', "native abandon function"
)
destroy = extract(
    bridge, 'extern "C" void pavo_gles2_destroy(',
    'extern "C" void pavo_gles2_abandon(', "native destroy function"
)
backend_abandon = extract(
    generator, "pub(crate) fn abandon(&mut self)",
    "fn check_owner(&self)", "Rust Backend::abandon"
)
backend_drop = extract(
    generator, "impl Drop for Backend",
    "/// Window.getAppropriateLineWidth", "Rust Backend::drop"
)

if "renderer.abandon_context();" not in abandon or "hud_renderer.abandon_context();" not in abandon:
    raise SystemExit("BLOCKED: context loss must invalidate terrain and HUD GL names")
if re.search(r"\bdelete\s+handle\s*;", abandon):
    raise SystemExit("BLOCKED: abandon must not free the opaque handle behind Rust ownership")
if "renderer.release();" not in destroy or "hud_renderer.release();" not in destroy or "delete handle;" not in destroy:
    raise SystemExit("BLOCKED: destroy must release native resources and free the opaque handle")
if "pavo_gles2_abandon(self.handle.as_ptr())" not in backend_abandon:
    raise SystemExit("BLOCKED: Rust abandon must invalidate native GL names")
if "pavo_gles2_destroy(self.handle.as_ptr())" not in backend_drop:
    raise SystemExit("BLOCKED: Rust Drop must free the opaque native handle")
if re.search(r"if\s+self\.abandoned\s*\{\s*return\s*;", backend_drop):
    raise SystemExit("BLOCKED: abandoned Backend must still free its native handle on Drop")
if "thread::current().id() != self.owner" not in backend_drop:
    raise SystemExit("BLOCKED: native handle destruction must remain on its owner thread")

print("PASS: context loss abandons GL names; Rust Drop frees the opaque native handle exactly once.")
