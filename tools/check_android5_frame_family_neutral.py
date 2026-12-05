#!/usr/bin/env python3
"""Ensure the frame family is owned by the CPU contract, not the WGPU module."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
frame = root / "crates/horizon-client-render/src/frame.rs"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
for path in (frame, gfx):
    if not path.is_file():
        raise SystemExit("Missing frame-family source: " + str(path))
f, g = frame.read_text(encoding="utf-8"), gfx.read_text(encoding="utf-8")
for marker in (
    "pub struct HorizonFrameFamily;",
    "impl horizon_render_api::FrameFamily for HorizonFrameFamily",
    "type Frame<'frame> = Frame<'frame>;",
    "pub struct Frame<'a> {",
):
    if marker not in f:
        raise SystemExit("CPU frame family contract is missing: " + marker)
if f.count("pub struct HorizonFrameFamily;") != 1 or f.count("impl horizon_render_api::FrameFamily for HorizonFrameFamily") != 1:
    raise SystemExit("CPU frame family declaration is duplicated")
if "pub use crate::frame::HorizonFrameFamily;" not in g:
    raise SystemExit("WGPU adapter does not re-export the shared CPU frame family")
if "pub fn as_game_backend_handle<'a>(" not in g:
    raise SystemExit("WGPU Game backend coercion helper is missing")
if "pub struct HorizonFrameFamily;" in g or "impl horizon_render_api::FrameFamily for HorizonFrameFamily" in g:
    raise SystemExit("WGPU module still owns a duplicate frame-family identity")
if any(token in f for token in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint")):
    raise SystemExit("CPU frame-family module depends on a renderer/platform implementation")
print("PASS: Horizon's lifetime-indexed FrameFamily is backend-neutral and shared by WGPU/GLES2.")
