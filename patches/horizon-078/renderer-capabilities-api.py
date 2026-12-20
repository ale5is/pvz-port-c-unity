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
    pub is_vulkan: bool,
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
            is_vulkan: false,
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

if "fn lod_distance_capped(&self, distance: u32) -> u32 {" not in g:
    marker = "    fn backend_info(&self) -> horizon_render_api::BackendInfo {"
    if g.count(marker) != 1:
        raise SystemExit("Could not uniquely locate WGPU backend info method for LOD capability")
    g = g.replace(
        marker,
        "    fn lod_distance_capped(&self, distance: u32) -> u32 {\n        crate::graphics::lod_distance_capped(distance, &self.info)\n    }\n\n" + marker,
        1,
    )

impl_marker="impl<'frame> horizon_render_api::RenderBackend<Frame<'frame>> for Renderer {"
backend_method="""impl Renderer {
    /// Backend-neutral adapter identity and coarse capabilities for diagnostics.
    pub fn backend_info(&self) -> horizon_render_api::BackendInfo {
        horizon_render_api::BackendInfo {
            kind: horizon_render_api::BackendKind::Wgpu,
            name: self.info.name.clone(),
            backend_name: format!("{:?}", self.info.backend),
            integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu
                && !self.info.name.starts_with("Apple"),
            is_gles: self.info.backend == wgpu::Backend::Gl,
            is_vulkan: self.info.backend == wgpu::Backend::Vulkan,
            suspended: self.suspended,
        }
    }
}

"""
inherent_helpers = """    /// Queue a screenshot without exposing the WGPU request slot to Game.
    pub fn request_screenshot(&mut self, request: ScreenshotRequest) -> bool {
        if self.screenshot.is_some() { return false; }
        self.screenshot = Some(request);
        true
    }

    pub fn take_screenshot_result(&mut self) -> Option<std::result::Result<[u32; 2], String>> {
        self.screenshot_result.take()
    }

    pub fn take_latest_gpu_time(&mut self) -> Option<f32> { self.gpu_times.pop() }
    pub fn take_gpu_times(&mut self) -> Vec<f32> { std::mem::take(&mut self.gpu_times) }
    pub fn lod_distance_capped(&self, distance: u32) -> u32 {
        crate::graphics::lod_distance_capped(distance, &self.info)
    }
    pub fn adapter_name(&self) -> &str { &self.info.name }
    pub fn backend_name(&self) -> String { format!("{:?}", self.info.backend) }
    pub fn is_gl_backend(&self) -> bool { self.info.backend == wgpu::Backend::Gl }
    pub fn is_vulkan_backend(&self) -> bool { self.info.backend == wgpu::Backend::Vulkan }
    pub fn is_suspended(&self) -> bool { self.suspended }
    pub fn wait_idle(&self) { let _ = self.device.poll(wgpu::PollType::wait_indefinitely()); }
    pub fn restore_after_renderer_handoff(&mut self) { self.suspended = false; }

"""
helper_names = (
    "request_screenshot", "take_screenshot_result", "take_latest_gpu_time",
    "take_gpu_times", "lod_distance_capped", "adapter_name", "backend_name",
    "is_gl_backend", "is_vulkan_backend", "is_suspended", "wait_idle",
    "restore_after_renderer_handoff",
)
helper_presence = {
    name: bool(re.search(r"\bpub(?:\s*\([^)]*\))?\s+fn\s+" + re.escape(name) + r"\s*\(", g))
    for name in helper_names
}
if not all(helper_presence.values()):
    if any(helper_presence.values()):
        missing_helpers = []
        for name, found in helper_presence.items():
            if found:
                continue
            method_start = re.search(r"(?m)^    pub fn " + re.escape(name) + r"\s*\(", inherent_helpers)
            if not method_start:
                raise SystemExit("Could not isolate missing Renderer helper: " + name)
            next_method = re.search(r"(?m)^    pub fn \w+\s*\(", inherent_helpers[method_start.end():])
            method_end = method_start.end() + next_method.start() if next_method else len(inherent_helpers)
            missing_helpers.append(inherent_helpers[method_start.start():method_end].rstrip())

        anchor_name = next(name for name, found in helper_presence.items() if found)
        anchor = re.search(r"(?m)^    pub fn " + re.escape(anchor_name) + r"\s*\(", g)
        impl_start = g.rfind("impl Renderer {", 0, anchor.start()) if anchor else -1
        impl_end = g.find("\n}", impl_start) if impl_start >= 0 else -1
        if impl_start < 0 or impl_end < 0:
            raise SystemExit("Could not isolate existing Renderer impl for missing capability helpers")
        g = g[:impl_end] + "\n" + "\n\n".join(missing_helpers) + g[impl_end:]
    else:
        marker = "    /// Backend-neutral adapter identity and coarse capabilities for diagnostics."
        if g.count(marker) == 1:
            g = g.replace(marker, inherent_helpers + marker, 1)
        else:
            # The focused patcher fixture intentionally omits the production doc
            # comment. Insert into the inherent impl that owns adapter_name rather
            # than depending on unrelated formatting or a particular comment.
            adapter_marker = "    pub fn adapter_name(&self) -> &str"
            adapter_at = g.find(adapter_marker)
            impl_start = g.rfind("impl Renderer {", 0, adapter_at)
            impl_end = g.find("\n}", impl_start)
            if adapter_at < 0 or impl_start < 0 or impl_end < 0:
                raise SystemExit("Could not isolate Renderer inherent capability insertion point")
            g = g[:adapter_at] + inherent_helpers + g[adapter_at:]

duplicate_trait_helpers = """    fn adapter_name(&self) -> &str { &self.info.name }

    fn backend_name(&self) -> String { format!("{:?}", self.info.backend) }

    fn is_gl_backend(&self) -> bool { self.info.backend == wgpu::Backend::Gl }

    fn is_vulkan_backend(&self) -> bool { self.info.backend == wgpu::Backend::Vulkan }

    fn is_suspended(&self) -> bool { self.suspended }

"""
g = g.replace(duplicate_trait_helpers, "")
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
screenshot_dispatched = """        horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );"""
if screenshot_old in m:
    m = m.replace(screenshot_old, screenshot_new, 1)
elif screenshot_hud_boundary_old in m:
    m = m.replace(screenshot_hud_boundary_old, screenshot_new, 1)
elif screenshot_dispatched in m:
    pass
elif screenshot_new not in m:
    raise SystemExit("Could not migrate world-icon screenshot request to RenderBackend")

# Game's remaining diagnostics, frame statistics and world-selection decisions
# must consume the neutral API. The previous patcher revision expected these
# call sites to have been migrated elsewhere, but that ordering left the
# concrete WGPU fields in Game and made the workflow non-runnable.
for old, new in (
    ("previous.is_gl_backend()",
     "horizon_render_api::RenderBackend::backend_info(previous).is_gles"),
    ("previous.is_vulkan_backend()",
     "horizon_render_api::RenderBackend::backend_info(previous).is_vulkan"),
    ("r.is_gl_backend()", "horizon_render_api::RenderBackend::backend_info(r).is_gles"),
    ("r.is_vulkan_backend()", "horizon_render_api::RenderBackend::backend_info(r).is_vulkan"),
    ("renderer.lod_distance_capped(distance)",
     "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)"),
    ("renderer.lod_distance_capped(far_distance)",
     "horizon_render_api::RenderBackend::lod_distance_capped(renderer, far_distance)"),
    ("horizon_client::graphics::lod_distance_capped(distance, &renderer.info)",
     "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)"),
    ("horizon_client::graphics::lod_distance_capped(far_distance, &renderer.info)",
     "horizon_render_api::RenderBackend::lod_distance_capped(renderer, far_distance)"),
    ("previous.info.backend == wgpu::Backend::Gl",
     "horizon_render_api::RenderBackend::backend_info(previous).is_gles"),
    ("previous.info.backend != wgpu::Backend::Vulkan",
     "!horizon_render_api::RenderBackend::backend_info(previous).is_vulkan"),
    ("r.info.backend == wgpu::Backend::Gl",
     "horizon_render_api::RenderBackend::backend_info(r).is_gles"),
    ("&r.info.name", "horizon_render_api::RenderBackend::backend_info(r).name"),
    ("format!(\"{:?}\",r.info.backend)",
     "horizon_render_api::RenderBackend::backend_info(r).backend_name"),
    ("previous.device.poll(wgpu::PollType::wait_indefinitely())",
     "horizon_render_api::RenderBackend::wait_idle(previous)"),
    ("r.device.poll(wgpu::PollType::wait_indefinitely())",
     "horizon_render_api::RenderBackend::wait_idle(r)"),
    ("previous.wait_idle()", "horizon_render_api::RenderBackend::wait_idle(previous)"),
    ("r.wait_idle()", "horizon_render_api::RenderBackend::wait_idle(r)"),
    ("previous.suspended = false;",
     "horizon_render_api::RenderBackend::restore_after_renderer_handoff(previous);"),
    ("previous.restore_after_renderer_handoff()",
     "horizon_render_api::RenderBackend::restore_after_renderer_handoff(previous)"),
    ("r.is_suspended()", "horizon_render_api::RenderBackend::is_suspended(r)"),
    ("renderer.metrics()", "horizon_render_api::RenderBackend::metrics(renderer)"),
    ("r.metrics()", "horizon_render_api::RenderBackend::metrics(r)"),
    ("renderer.screen_size()", "horizon_render_api::RenderBackend::metrics(renderer).width_height()"),
    ("renderer.screenshot_result.take()",
     "horizon_render_api::RenderBackend::take_screenshot_result(renderer)"),
    ("r.take_screenshot_result()",
     "horizon_render_api::RenderBackend::take_screenshot_result(r)"),
    (".and_then(|r| r.screenshot_result.take())",
     ".and_then(|r| horizon_render_api::RenderBackend::take_screenshot_result(r))"),
):
    m = m.replace(old, new)

# The neutral metrics snapshot carries dimensions as separate scalar fields;
# use the existing GameRendererBackend helper for a single [width, height].
m = m.replace(
    "horizon_render_api::RenderBackend::metrics(renderer).width_height()",
    "GameRendererBackend::screen_size(renderer)",
)
m = m.replace(
    "HudBatch::new([horizon_render_api::RenderBackend::metrics(renderer).width, horizon_render_api::RenderBackend::metrics(renderer).height])",
    "HudBatch::new(GameRendererBackend::screen_size(renderer))",
)
m, loading_hud_metrics = re.subn(
    r"HudBatch::new\(\[horizon_render_api::RenderBackend::metrics\(renderer\)\.width,\s*"
    r"horizon_render_api::RenderBackend::metrics\(renderer\)\.height\]\)",
    "HudBatch::new(GameRendererBackend::screen_size(renderer))",
    m,
)
m = m.replace(
    "renderehorizon_render_api::RenderBackend::metrics(r)",
    "horizon_render_api::RenderBackend::metrics(renderer)",
)
m = re.sub(r"(?<!horizon_render_api::)RenderBackend::metrics\(r\)",
           "horizon_render_api::RenderBackend::metrics(r)", m)
m = re.sub(r"(?<!horizon_render_api::)RenderBackend::metrics\(renderer\)",
           "horizon_render_api::RenderBackend::metrics(renderer)", m)

build_hud_old = """    renderer.hud.sprite_animations = atlas
        .sprite_animations
        .iter()
        .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
        .collect();
    renderer
        .hud
        .set_text_shader(&renderer.device, atlas.text_shader.as_deref());"""
loading_hud_old = """    if let Some(atlas) = atlas {
        renderer.hud.sprite_animations = atlas
            .sprite_animations
            .iter()
            .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
            .collect();
    }"""
finish_hud_old = """            renderer.hud.sprite_animations = gui
                .atlas
                .sprite_animations
                .iter()
                .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
                .collect();
            renderer
                .hud
                .set_text_shader(&renderer.device, gui.atlas.text_shader.as_deref());"""
for old, new, expected in (
    (build_hud_old, "    GameRendererBackend::configure_hud(&mut renderer, atlas);", 1),
    (loading_hud_old, "    if let Some(atlas) = atlas {\n        GameRendererBackend::configure_hud(&mut renderer, atlas);\n    }", 1),
    (finish_hud_old, "            GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);", 2),
):
    count = m.count(old)
    if count == expected:
        m = m.replace(old, new)
    elif count != 0 and count != expected:
        raise SystemExit(f"HUD backend migration expected {expected} pristine anchors, found {count}")

m = m.replace(
    "if horizon_render_api::RenderBackend::metrics(renderer).drawn_sections <= 10 {",
    "if !horizon_render_api::RenderBackend::metrics(renderer).drawn_sections.is_some_and(|drawn| drawn > 10) {",
)

# Drain timing samples into a local Vec before using them in the frame graph;
# this preserves the old consume-and-clear semantics without exposing the
# concrete Renderer::gpu_times allocation.
main_sample_anchor = """                    if let Some(r) = self.renderer.as_mut() {
                        let cpu = now.elapsed().saturating_sub(r.last_wait);"""
main_sample_new = """                    if let Some(r) = self.renderer.as_mut() {
                        let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(r);
                        let cpu = now.elapsed().saturating_sub(std::time::Duration::from_nanos(
                            horizon_render_api::RenderBackend::metrics(r).last_wait_ns,
                        ));"""
if main_sample_anchor in m:
    m = m.replace(main_sample_anchor, main_sample_new, 1)
m = m.replace("renderer.gpu_times.last().copied()", "gpu_times.last().copied()")
m = m.replace("renderer.gpu_times.clear();", "")
m = m.replace("r.gpu_times.last().copied()", "gpu_times.last().copied()")
m = m.replace("if let Some(&gpu) = r.gpu_times.last()", "if let Some(&gpu) = gpu_times.last()")
m = m.replace("let render = r.last_encode;", "let render = std::time::Duration::from_nanos(horizon_render_api::RenderBackend::metrics(r).last_encode_ns);")
m = m.replace("r.last_wait + render", "std::time::Duration::from_nanos(horizon_render_api::RenderBackend::metrics(r).last_wait_ns) + render")
m = m.replace("&r.gpu_times,", "&gpu_times,")
m = m.replace("self.frame_stats.record_gpu(&r.gpu_times);", "self.frame_stats.record_gpu(&gpu_times);")
m = m.replace("                        r.gpu_times.clear();\n", "")
m = m.replace(
    "now.elapsed().saturating_sub(r.last_wait).as_secs_f32()",
    "now.elapsed().saturating_sub(std::time::Duration::from_nanos(horizon_render_api::RenderBackend::metrics(r).last_wait_ns)).as_secs_f32()",
)
m = m.replace(
    ".saturating_sub(renderer.last_wait)",
    ".saturating_sub(std::time::Duration::from_nanos(horizon_render_api::RenderBackend::metrics(renderer).last_wait_ns))",
)

loading_start = m.find("impl Loading {")
loading_draw_start = m.find("fn draw(&mut self)", loading_start)
loading_draw_end = m.find("\n    fn finish(", loading_draw_start)
if loading_start < 0 or loading_draw_start < 0 or loading_draw_end < 0:
    raise SystemExit("Could not isolate Loading::draw GPU timing sample")
loading_draw = m[loading_draw_start:loading_draw_end]
gpu_sample = "            let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);"
draw_sample_count = loading_draw.count(gpu_sample)
if draw_sample_count > 1:
    duplicate_draw_samples = (gpu_sample + "\n") * draw_sample_count
    if loading_draw.count(duplicate_draw_samples) != 1:
        raise SystemExit("Loading::draw GPU sample drains are duplicated outside the known contiguous source block")
    loading_draw = loading_draw.replace(duplicate_draw_samples, gpu_sample + "\n", 1)
elif draw_sample_count == 0:
    frame_stats_anchor = "            if let Some(frame_ms) = frame_ms {\n"
    if loading_draw.count(frame_stats_anchor) != 1:
        raise SystemExit("Loading::draw must contain one frame-stats anchor for the GPU sample")
    if loading_draw.count("if let Some(renderer) = &mut self.renderer") != 1:
        raise SystemExit("Loading::draw must contain one WGPU renderer sample owner")
    loading_draw = loading_draw.replace(frame_stats_anchor, gpu_sample + "\n" + frame_stats_anchor, 1)
if loading_draw.count(gpu_sample) != 1:
    raise SystemExit("Loading::draw GPU sample drain must be present exactly once")
if loading_draw.index(gpu_sample) > loading_draw.index("if let Some(frame_ms) = frame_ms {"):
    raise SystemExit("Loading GPU samples must be drained before frame-graph recording")
m = m[:loading_draw_start] + loading_draw + m[loading_draw_end:]
m = m.replace("renderegpu_times.last().copied()", "gpu_times.last().copied()")
m = m.replace("                renderer.gpu_times.clear();\n", "")

# Loading::draw also records a GPU sample. The pinned source contains three
# consecutive drains at this callsite; only the first can return the samples.
loading_draw_start = m.find("fn draw(&mut self)", loading_start)
loading_draw_end = m.find("\n    fn finish(", loading_draw_start)
if loading_draw_start < 0 or loading_draw_end < 0:
    raise SystemExit("Could not isolate Loading::draw GPU sample owner")
loading_draw = m[loading_draw_start:loading_draw_end]
draw_sample_count = loading_draw.count(gpu_sample)
if draw_sample_count > 1:
    duplicate_draw_samples = (gpu_sample + "\n") * draw_sample_count
    if loading_draw.count(duplicate_draw_samples) != 1:
        raise SystemExit("Loading::draw GPU sample drains are duplicated outside the known contiguous source block")
    loading_draw = loading_draw.replace(duplicate_draw_samples, gpu_sample + "\n", 1)
elif draw_sample_count != 1:
    raise SystemExit("Loading::draw must drain GPU samples exactly once")
m = m[:loading_draw_start] + loading_draw + m[loading_draw_end:]

required_game_calls=(
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)",
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, far_distance)",
    "horizon_render_api::RenderBackend::backend_info(previous).is_gles",
    "horizon_render_api::RenderBackend::backend_info(previous).is_vulkan",
    "horizon_render_api::RenderBackend::sprite_layout_matches(previous, loaded.pack.render.texture_layers)",
    "horizon_render_api::RenderBackend::metrics(r).last_wait_ns",
    "horizon_render_api::RenderBackend::metrics(r).last_encode_ns",
    "horizon_render_api::RenderBackend::take_gpu_times(r)",
    "horizon_render_api::RenderBackend::take_screenshot_result(r)",
    "horizon_render_api::RenderBackend::wait_idle(previous)",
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
