#!/usr/bin/env python3
"""Expose stable backend capabilities while reusing the existing Game-side boundary."""
import argparse
import re
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument("source",type=Path)
root=parser.parse_args().source.resolve()
api=root/"crates/horizon-render-api/src/lib.rs"
gfx=root/"crates/horizon-client-render/src/gfx.rs"
game=root/"crates/horizon-client/src/game.rs"
for p in (api,gfx,game):
    if not p.is_file():
        raise SystemExit(f"Missing source: {p}")
a=api.read_text(encoding="utf-8")
g=gfx.read_text(encoding="utf-8")
m=game.read_text(encoding="utf-8")

if "fn sprite_layout_matches(&self, layers: u32) -> bool;" not in a:
    anchor = "    fn backend_info(&self) -> BackendInfo;"
    if a.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate RenderBackend backend_info declaration")
    a = a.replace(anchor, "    fn sprite_layout_matches(&self, layers: u32) -> bool;\n" + anchor, 1)

metrics_start = a.find("pub struct RendererMetrics {")
metrics_end = a.find("\n}", metrics_start)
if metrics_start < 0 or metrics_end < 0:
    raise SystemExit("Could not isolate RendererMetrics API struct")
metrics_api = a[metrics_start:metrics_end]
if "pub integrated_gpu: bool" not in metrics_api:
    anchor = "    pub pending_gpu_time_samples: usize,"
    if metrics_api.count(anchor) != 1:
        raise SystemExit("RendererMetrics API shape changed")
    metrics_api = metrics_api.replace(anchor, anchor + "\n    pub integrated_gpu: bool,", 1)
    a = a[:metrics_start] + metrics_api + a[metrics_end:]
    metrics_end = a.find("\n}", metrics_start)
    metrics_api = a[metrics_start:metrics_end]
if "pub last_encode_ns: u64" not in metrics_api:
    anchor = "    pub integrated_gpu: bool,"
    if metrics_api.count(anchor) != 1:
        raise SystemExit("RendererMetrics integrated_gpu field is not unique")
    metrics_api = metrics_api.replace(anchor, anchor + "\n    pub last_encode_ns: u64,", 1)
    a = a[:metrics_start] + metrics_api + a[metrics_end:]

if "pub backend_name: String" not in a:
    old="""pub struct BackendInfo {
    pub kind: BackendKind,
    pub name: String,
    pub suspended: bool,
}"""
    new="""pub struct BackendInfo {
    pub kind: BackendKind,
    pub name: String,
    pub backend_name: String,
    pub integrated_gpu: bool,
    pub is_gles: bool,
    pub suspended: bool,
}"""
    if a.count(old)!=1:
        raise SystemExit("BackendInfo API shape changed")
    a=a.replace(old,new,1)

test_old="""            name: "OpenGL ES 2.0".to_owned(),
            suspended: false,"""
test_new="""            name: "OpenGL ES 2.0".to_owned(),
            backend_name: "EGL/GLES2".to_owned(),
            integrated_gpu: true,
            is_gles: true,
            suspended: false,"""
if 'backend_name: "EGL/GLES2"' not in a:
    if a.count(test_old)!=1:
        raise SystemExit("BackendInfo test fixture changed")
    a=a.replace(test_old,test_new,1)

if "integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu" not in g:
    pattern=r"(pending_gpu_time_samples:\s*self\.gpu_times\.len\(\),\s*)}"
    def add_integrated_gpu(match):
        return match.group(1)+"""integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu
                && !self.info.name.starts_with("Apple"),
        }"""
    g,count=re.subn(pattern,add_integrated_gpu,g,count=1)
    if count!=1:
        raise SystemExit("Could not add integrated-GPU capability to RendererMetrics implementation")
if "last_encode_ns: self.last_encode.as_nanos()" not in g:
    anchor = """            integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu
                && !self.info.name.starts_with("Apple"),
"""
    if g.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate integrated-GPU metrics initializer for encode timing")
    g = g.replace(
        anchor,
        anchor + "            last_encode_ns: self.last_encode.as_nanos().min(u128::from(u64::MAX)) as u64,\n",
        1,
    )

if "fn sprite_layout_matches(&self, layers: u32) -> bool {" not in g:
    marker = "    fn backend_info(&self) -> horizon_render_api::BackendInfo {"
    if g.count(marker) != 1:
        raise SystemExit("Could not uniquely locate wgpu RenderBackend backend_info method")
    g = g.replace(
        marker,
        "    fn sprite_layout_matches(&self, layers: u32) -> bool {\n        Renderer::matches_sprite_layout(self, layers)\n    }\n\n" + marker,
        1,
    )

impl_marker="impl<'frame> horizon_render_api::RenderBackend<Frame<'frame>> for Renderer {"
backend_method="""impl Renderer {
    /// Backend-neutral adapter identity and coarse capabilities for diagnostics.
    pub fn backend_info(&self) -> horizon_render_api::BackendInfo {
        horizon_render_api::BackendInfo {
            kind: horizon_render_api::BackendKind::Wgpu,
            name: self.adapter_name().to_owned(),
            backend_name: self.backend_name(),
            integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu
                && !self.info.name.starts_with("Apple"),
            is_gles: self.is_gl_backend(),
            suspended: self.is_suspended(),
        }
    }
}

"""
if "pub fn backend_info(&self)" not in g:
    if g.count(impl_marker)!=1:
        raise SystemExit("Could not locate renderer backend trait implementation")
    g=g.replace(impl_marker,backend_method+impl_marker,1)

old_trait="""    fn backend_info(&self) -> horizon_render_api::BackendInfo {
        horizon_render_api::BackendInfo {
            kind: horizon_render_api::BackendKind::Wgpu,
            name: self.info.name.clone(),
            suspended: self.suspended,
        }
    }"""
new_trait="""    fn backend_info(&self) -> horizon_render_api::BackendInfo {
        Renderer::backend_info(self)
    }"""
if old_trait in g:
    g=g.replace(old_trait,new_trait,1)
elif "Renderer::backend_info(self)" not in g:
    raise SystemExit("Could not delegate RenderBackend::backend_info")

old_layout_call = "previous.matches_sprite_layout(loaded.pack.render.texture_layers)"
new_layout_call = "horizon_render_api::RenderBackend::sprite_layout_matches(previous, loaded.pack.render.texture_layers)"
if old_layout_call in m:
    m = m.replace(old_layout_call, new_layout_call, 1)
elif new_layout_call not in m:
    raise SystemExit("Could not locate the loading renderer sprite-layout compatibility query")

# Drain timing samples through the shared RenderBackend API rather than the
# concrete Renderer convenience methods installed by the HUD boundary patch.
for owner, method in (("renderer", "take_latest_gpu_time"), ("r", "take_gpu_times")):
    old = f"{owner}.{method}()"
    new = f"horizon_render_api::RenderBackend::{method}({owner})"
    if old in m:
        m = m.replace(old, new)

screenshot_old = """        renderer.set_screenshot_request(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
screenshot_hud_boundary_old = """        renderer.request_screenshot(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
screenshot_new = """        let _ = horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );"""
if screenshot_old in m:
    m = m.replace(screenshot_old, screenshot_new, 1)
elif screenshot_hud_boundary_old in m:
    m = m.replace(screenshot_hud_boundary_old, screenshot_new, 1)
elif screenshot_new not in m:
    raise SystemExit("Could not migrate world-icon screenshot request to RenderBackend")

required_game_calls=(
    "renderer.lod_distance_capped(distance)",
    "renderer.lod_distance_capped(far_distance)",
    "r.adapter_name()",
    "r.backend_name()",
    "previous.is_gl_backend()",
    "previous.is_vulkan_backend()",
    "horizon_render_api::RenderBackend::sprite_layout_matches(previous, loaded.pack.render.texture_layers)",
    "r.is_gl_backend()",
    "RenderBackend::metrics(r).last_wait_ns",
    "RenderBackend::metrics(r).last_encode_ns",
    "horizon_render_api::RenderBackend::take_latest_gpu_time(renderer)",
    "horizon_render_api::RenderBackend::take_gpu_times(r)",
    "horizon_render_api::RenderBackend::request_screenshot(\n            renderer,\n            path,\n            Some([64, 64]),\n            false,\n        )",
    "r.take_screenshot_result()",
    "r.wait_idle()",
    "r.is_suspended()",
    "previous.restore_after_renderer_handoff()",
)
for marker in required_game_calls:
    if marker not in m:
        raise SystemExit(f"Game did not inherit the established renderer boundary: {marker}")

if any(marker in m for marker in (
    "renderer.take_latest_gpu_time()", "r.take_latest_gpu_time()",
    "renderer.take_gpu_times()", "r.take_gpu_times()",
    "renderer.set_screenshot_request(", "renderer.request_screenshot(",
)):
    raise SystemExit("Game still calls concrete Renderer GPU sample drain methods")

metrics_start = g.find("pub fn metrics(&self) -> horizon_render_api::RendererMetrics")
metrics_end = g.find("\n    }\n", metrics_start)
if metrics_start < 0 or metrics_end < 0:
    raise SystemExit("Could not isolate the WGPU RendererMetrics accessor")
metrics_impl = g[metrics_start:metrics_end]
if metrics_impl.count("integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu") != 1:
    raise SystemExit("WGPU RendererMetrics must initialize integrated_gpu exactly once")
if metrics_impl.count("last_encode_ns: self.last_encode.as_nanos()") != 1:
    raise SystemExit("WGPU RendererMetrics must initialize last_encode_ns exactly once")
if metrics_api.count("pub integrated_gpu: bool,") != 1:
    raise SystemExit("RendererMetrics API must declare integrated_gpu exactly once")
if metrics_api.count("pub last_encode_ns: u64,") != 1:
    raise SystemExit("RendererMetrics API must declare last_encode_ns exactly once")

for pattern in (
    r"\b(?:renderer|previous|r)\.(?:device|queue|surface|spare_surface|instance|adapter|config|"
    r"screenshot_result|screenshot|drawn_sections|last_wait|last_encode|gpu_times|info|hud|suspended)\b",
):
    found=re.findall(pattern,m)
    if found:
        raise SystemExit(f"Game still reads wgpu renderer fields: {found[:8]}")

api.write_text(a,encoding="utf-8")
gfx.write_text(g,encoding="utf-8")
game.write_text(m,encoding="utf-8")
print("Added neutral adapter capability/identity fields; verified Game uses the pre-existing renderer boundary.")
