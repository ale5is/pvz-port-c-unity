#!/usr/bin/env python3
"""Place Horizon's borrowed frame-family identity beside the CPU Frame type."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
frame_path = root / "crates/horizon-client-render/src/frame.rs"
gfx_path = root / "crates/horizon-client-render/src/gfx.rs"
for path in (frame_path, gfx_path):
    if not path.is_file():
        raise SystemExit("Missing CPU Frame or renderer module: " + str(path))
frame = frame_path.read_text(encoding="utf-8")
gfx = gfx_path.read_text(encoding="utf-8")
family = """/// The borrowed Horizon frame type, expressed independently of any renderer.
#[derive(Clone, Copy, Debug, Default)]
pub struct HorizonFrameFamily;

impl horizon_render_api::FrameFamily for HorizonFrameFamily {
    type Frame<'frame> = Frame<'frame>;
}

"""
old = """/// The borrowed Horizon frame type, expressed as a lifetime-indexed family.
pub struct HorizonFrameFamily;

impl horizon_render_api::FrameFamily for HorizonFrameFamily {
    type Frame<'frame> = Frame<'frame>;
}

"""
if "pub struct HorizonFrameFamily;" in frame:
    if frame.count("impl horizon_render_api::FrameFamily for HorizonFrameFamily") != 1:
        raise SystemExit("Frame family declaration exists in frame.rs with an unexpected implementation")
elif gfx.count(old) == 1:
    gfx = gfx.replace(old, "", 1)
    anchor = "pub struct Frame<'a> {"
    if frame.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate the CPU Frame definition")
    frame = frame.replace(anchor, family + anchor, 1)
elif "pub struct HorizonFrameFamily;" in gfx:
    raise SystemExit("Frame family declaration has an unexpected shape in gfx.rs")
else:
    raise SystemExit("Could not locate the existing HorizonFrameFamily declaration")

if "pub fn as_game_backend_handle<'a>(" not in gfx:
    raise SystemExit("WGPU coercion helper disappeared during frame-family migration")
if "pub use crate::frame::HorizonFrameFamily;" not in gfx:
    anchor = "use winit::window::Window;\n"
    if gfx.count(anchor) != 1:
        raise SystemExit("Could not locate gfx.rs imports for the CPU frame-family re-export")
    gfx = gfx.replace(anchor, anchor + "pub use crate::frame::HorizonFrameFamily;\n", 1)
if gfx.count("pub struct HorizonFrameFamily;") or gfx.count("impl horizon_render_api::FrameFamily for HorizonFrameFamily"):
    raise SystemExit("WGPU gfx module still owns a duplicate FrameFamily implementation")
if frame.count("pub struct HorizonFrameFamily;") != 1 or frame.count("impl horizon_render_api::FrameFamily for HorizonFrameFamily") != 1:
    raise SystemExit("CPU frame module does not own exactly one FrameFamily implementation")
if "wgpu::" in frame or "winit::" in frame or "EGL" in frame:
    raise SystemExit("Frame family extraction introduced a platform/renderer dependency")

frame_path.write_text(frame, encoding="utf-8")
gfx_path.write_text(gfx, encoding="utf-8")
print("Moved HorizonFrameFamily into frame.rs; both WGPU and native backends now share the CPU frame identity.")
