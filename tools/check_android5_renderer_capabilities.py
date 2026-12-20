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
metrics_api_start = api.find("pub struct RendererMetrics {")
metrics_api_end = api.find("\n}", metrics_api_start)
if metrics_api_start < 0 or metrics_api_end < 0:
    raise SystemExit("FAIL: could not isolate RendererMetrics API struct")
metrics_api = api[metrics_api_start:metrics_api_end]
if metrics_api.count("pub last_encode_ns: u64,") != 1:
    raise SystemExit("FAIL: RendererMetrics must declare last_encode_ns exactly once")
if metrics_api.count("pub integrated_gpu: bool,") != 1:
    raise SystemExit("FAIL: RendererMetrics must declare integrated_gpu exactly once")
for marker in ("pub fn metrics(&self)","fn backend_info(&self) -> horizon_render_api::BackendInfo","fn lod_distance_capped(&self, distance: u32)",
               "pub fn take_latest_gpu_time(&mut self)","pub fn take_gpu_times(&mut self)",
               "fn adapter_name(&self) -> &str", "fn backend_name(&self) -> String",
               "fn is_gl_backend(&self) -> bool", "fn is_vulkan_backend(&self) -> bool"):
    if marker not in gfx:
        raise SystemExit(f"FAIL: renderer adapter missing {marker}")
metrics_start = gfx.find("pub fn metrics(&self) -> horizon_render_api::RendererMetrics")
metrics_end = gfx.find("\n    }\n", metrics_start)
if metrics_start < 0 or metrics_end < 0:
    raise SystemExit("FAIL: could not isolate WGPU RendererMetrics accessor")
metrics_impl = gfx[metrics_start:metrics_end]
if metrics_impl.count("integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu") != 1:
    raise SystemExit("FAIL: WGPU RendererMetrics must initialize integrated_gpu exactly once")
if metrics_impl.count("last_encode_ns: self.last_encode.as_nanos()") != 1:
    raise SystemExit("FAIL: WGPU RendererMetrics must initialize last_encode_ns exactly once")
for marker in ("horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)",
               "horizon_render_api::RenderBackend::lod_distance_capped(renderer, far_distance)",
               "horizon_render_api::RenderBackend::backend_info(previous).is_gles",
               "horizon_render_api::RenderBackend::backend_info(previous).is_vulkan",
               "horizon_render_api::RenderBackend::take_gpu_times(r)",
               "horizon_render_api::RenderBackend::request_screenshot(",
               "RenderBackend::metrics(r).last_wait_ns","RenderBackend::metrics(r).last_encode_ns"):
    if marker not in game:
        raise SystemExit(f"FAIL: Game boundary missing {marker}")
if any(marker in game for marker in (
    "renderer.set_screenshot_request(",
    "renderer.request_screenshot(",
    "renderer.screenshot = Some(",
)):
    raise SystemExit("FAIL: Game still uses the concrete WGPU screenshot request slot")
loading_start = game.find("impl Loading {")
loading_draw_start = game.find("fn draw(&mut self)", loading_start)
loading_draw_end = game.find("\n    fn finish(", loading_draw_start)
gpu_sample = "let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);"
if loading_start < 0 or loading_draw_start < 0 or loading_draw_end < 0:
    raise SystemExit("FAIL: could not isolate Loading::draw")
loading_draw = game[loading_draw_start:loading_draw_end]
if loading_draw.count(gpu_sample) != 1:
    raise SystemExit("FAIL: Loading::draw must drain GPU samples exactly once before frame-graph recording")
frame_record = re.search(r"frame_graph\s*\.\s*record\s*\(", loading_draw)
if not frame_record or loading_draw.index(gpu_sample) > frame_record.start():
    raise SystemExit("FAIL: Loading::draw must drain GPU samples before frame-graph recording")
for marker in ("RenderBackend::metrics(renderer).drawn_sections",
               "RenderBackend::metrics(renderer).screenshot_pending",
               "RenderBackend::metrics(r).last_wait_ns",
               "RenderBackend::metrics(r).last_encode_ns"):
    if marker not in game:
        raise SystemExit(f"FAIL: Game does not use neutral renderer metrics: {marker}")
print("PASS: neutral renderer capability/metrics API and single-consumption Loading GPU timing are available.")
