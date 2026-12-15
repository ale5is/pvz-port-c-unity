#!/usr/bin/env python3
import re
import sys
from pathlib import Path
if len(sys.argv)!=2:
    raise SystemExit("usage: check_android5_renderer_capabilities.py <horizon-source-root>")
root=Path(sys.argv[1]).resolve()
def read(path):
    p=root/path
    if not p.is_file():
        raise SystemExit(f"FAIL: missing {path}")
    return p.read_text(encoding="utf-8")
api=read("crates/horizon-render-api/src/lib.rs")
gfx=read("crates/horizon-client-render/src/gfx.rs")
game=read("crates/horizon-client/src/game.rs")
for marker in ("pub struct RendererMetrics","pub pending_gpu_time_samples: usize","pub last_encode_ns: u64",
               "pub enum BackendKind","NativeGles2","pub struct BackendInfo","pub name: String",
               "pub kind: BackendKind","pub suspended: bool"):
    if marker not in api:
        raise SystemExit(f"FAIL: neutral API missing {marker}")
for marker in ("pub fn metrics(&self)","fn backend_info(&self) -> horizon_render_api::BackendInfo","pub fn lod_distance_capped(&self",
               "pub fn take_latest_gpu_time(&mut self)","pub fn take_gpu_times(&mut self)",
               "pub fn last_wait_duration(&self)","pub fn last_encode_duration(&self)",
               "pub fn adapter_name(&self)","pub fn backend_name(&self)","pub fn is_gl_backend(&self)"):
    if marker not in gfx:
        raise SystemExit(f"FAIL: renderer adapter missing {marker}")
for marker in ("renderer.lod_distance_capped(distance)","renderer.lod_distance_capped(far_distance)",
               "r.adapter_name()","r.backend_name()","previous.is_gl_backend()",
               "previous.is_vulkan_backend()","r.is_gl_backend()","horizon_render_api::RenderBackend::take_latest_gpu_time(renderer)",
               "horizon_render_api::RenderBackend::take_gpu_times(r)","horizon_render_api::RenderBackend::request_screenshot(","RenderBackend::metrics(r).last_wait_ns","RenderBackend::metrics(r).last_encode_ns"):
    if marker not in game:
        raise SystemExit(f"FAIL: Game boundary missing {marker}")
if any(marker in game for marker in (
    "renderer.set_screenshot_request(",
    "renderer.request_screenshot(",
    "renderer.screenshot = Some(",
)):
    raise SystemExit("FAIL: Game still uses the concrete WGPU screenshot request slot")
for marker in ("RenderBackend::metrics(renderer).drawn_sections",
               "RenderBackend::metrics(renderer).screenshot_pending",
               "RenderBackend::metrics(r).last_wait_ns",
               "RenderBackend::metrics(r).last_encode_ns"):
    if marker not in game:
        raise SystemExit(f"FAIL: Game does not use neutral renderer metrics: {marker}")
owner = re.search(r"(?ms)^struct Game<'a> \{\n(.*?)^\}", game)
if not owner or "renderer: Option<Renderer>" not in owner.group(1):
    raise SystemExit("FAIL: Game WGPU owner changed before cross-module WGPU-only services were migrated")
print("PASS: neutral renderer capability/metrics API is available; Game retains its concrete WGPU owner until the remaining service consumers are migrated.")
