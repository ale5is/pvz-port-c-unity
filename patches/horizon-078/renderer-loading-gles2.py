#!/usr/bin/env python3
"""Route Android Loading HUD frames through the event-thread GLES2 runtime."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
main = root / "crates/horizon-client/src/android_main.rs"
source = game.read_text(encoding="utf-8")
main_source = main.read_text(encoding="utf-8")

def once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)

anchors = (
    "    renderer: Option<Renderer>,\n    /// The boot screen's atlas",
    "        window: None,\n        renderer: None,\n        boot:",
    "    fn resumed(&mut self, event_loop: &ActiveEventLoop) {\n        self.surface_lost = false;",
    "        match loading_renderer(\n            window.clone(),\n            offscreen,\n            Some(&self.boot),",
    "        if let Some(renderer) = &mut self.renderer {\n            if let Err(e) = renderer.set_loading_ui(&bundle.atlas, bundle.panorama.as_ref()) {",
    "        let Some(size) = self\n            .renderer\n            .as_ref()\n            .map(|r| [r.config.width, r.config.height])\n        else {\n            return;\n        };",
    "        let renderer_at = Instant::now();\n        let renderer = if let Some(mut renderer) = self.prepared_renderer.take() {",
    "            App::Loading(loading) => {\n                loading.surface_lost = true;\n                if !loading.renderer_job_gl",
)
for anchor in anchors:
    if anchor.startswith("        let Some(size) = self"):
        continue  # Checked in the scoped Loading::draw block below.
    count = source.count(anchor)
    if count != 1:
        raise SystemExit(f"Upstream anchor count {count}: {anchor[:90]}")
if main_source.count("pub(crate) mod gles2_egl;") != 1:
    raise SystemExit("Native GLES2 EGL module is not available")

source = once(source,
    "    renderer: Option<Renderer>,\n    /// The boot screen's atlas",
    "    renderer: Option<Renderer>,\n    #[cfg(target_os = \"android\")]\n    gles2: Option<super::gles2_egl::Runtime>,\n    /// The boot screen's atlas",
    "Loading owner")
source = once(source,
    "        window: None,\n        renderer: None,\n        boot:",
    "        window: None,\n        renderer: None,\n        #[cfg(target_os = \"android\")]\n        gles2: None,\n        boot:",
    "Loading constructor")

source = once(source,
    "    fn prepare_renderer(&mut self) -> Result<()> {",
    """    fn prepare_renderer(&mut self) -> Result<()> {
        // The native Runtime owns EGL on this event thread. Never start the
        // legacy WGPU replacement worker while that context is active.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Ok(());
        }""",
    "Loading GLES2 prevents WGPU replacement preparation")

source = once(source,
    "    fn resumed(&mut self, event_loop: &ActiveEventLoop) {\n        self.surface_lost = false;",
    """    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        self.surface_lost = false;
        #[cfg(target_os = "android")]
        if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window) {
            let generation = renderer.window_generation();
            let result = renderer.resume(generation, window);
            if let Err(error) = result {
                self.error = Some(std::io::Error::other(error).into());
                crate::game::exit_app(event_loop);
            }
            return;
        }""",
    "Loading resume")

old = """        match loading_renderer(
            window.clone(),
            offscreen,
            Some(&self.boot),
            None,
            None,
            rendering_api(&self.settings),
        ) {
            Ok(r) => self.renderer = Some(r),
            Err(e) => {
                #[cfg(target_os = "windows")]
                if let Some(stop) = &boot_paint_stop {
                    stop.store(true, std::sync::atomic::Ordering::Relaxed);
                }
                self.error = Some(e);
                crate::game::exit_app(event_loop);
                return;
            }
        }"""
new = """        #[cfg(target_os = "android")]
        let use_gles2 = !offscreen && matches!(
            rendering_api(&self.settings),
            horizon_client::graphics::GraphicsApi::OpenGl
        );
        #[cfg(not(target_os = "android"))]
        let use_gles2 = false;
        #[cfg(target_os = "android")]
        if use_gles2 {
            match super::gles2_egl::Runtime::new(&window) {
                Ok(renderer) => self.gles2 = Some(renderer),
                Err(error) => {
                    self.error = Some(std::io::Error::other(error).into());
                    crate::game::exit_app(event_loop);
                    return;
                }
            }
        }
        if !use_gles2 {
            match loading_renderer(
                window.clone(), offscreen, Some(&self.boot), None, None,
                rendering_api(&self.settings),
            ) {
                Ok(renderer) => self.renderer = Some(renderer),
                Err(error) => {
                    #[cfg(target_os = "windows")]
                    if let Some(stop) = &boot_paint_stop {
                        stop.store(true, std::sync::atomic::Ordering::Relaxed);
                    }
                    self.error = Some(error);
                    crate::game::exit_app(event_loop);
                    return;
                }
            }
        }"""
source = once(source, old, new, "Loading initial EGL")

source = once(source,
    "        if let Some(renderer) = &mut self.renderer {\n            if let Err(e) = renderer.set_loading_ui(&bundle.atlas, bundle.panorama.as_ref()) {",
    """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            horizon_client::hud::GUI_SCALE.store(self.settings.gui_scale, Ordering::Relaxed);
            return;
        }
        if let Some(renderer) = &mut self.renderer {
            if let Err(e) = renderer.set_loading_ui(&bundle.atlas, bundle.panorama.as_ref()) {""",
    "Loading UI atlas")

draw_start = source.find("fn draw(&mut self)", source.find("impl Loading"))
draw_end = source.find("fn finish(&mut self, loaded: Loaded)", draw_start)
if draw_start < 0 or draw_end < 0:
    raise SystemExit("Could not isolate Loading::draw before framebuffer migration")
draw_section = source[draw_start:draw_end]
size_anchors = (
    """        let Some(size) = self
            .renderer
            .as_ref()
            .map(|r| [r.metrics().width, r.metrics().height])
        else {
            return;
        };""",
    """        let Some(size) = self
            .renderer
            .as_ref()
            .map(|r| [r.config.width, r.config.height])
        else {
            return;
        };""",
    """        let Some(size) = self
            .renderer
            .as_ref()
            .map(|r| horizon_render_api::RenderBackend::surface_size(r))
        else {
            return;
        };""",
)
matched_sizes = [anchor for anchor in size_anchors if draw_section.count(anchor) == 1]
if len(matched_sizes) != 1:
    raise SystemExit(f"Loading framebuffer anchor is ambiguous or missing: {[draw_section.count(anchor) for anchor in size_anchors]}")
draw_section = once(
    draw_section,
    matched_sizes[0],
    """        let size = self.renderer.as_ref()
            .map(|renderer| horizon_render_api::RenderBackend::surface_size(renderer))
            .or_else(|| self.window.as_ref().map(|window| {
                let size = window.inner_size();
                [size.width.max(1), size.height.max(1)]
            }));
        let Some(size) = size else { return; };""",
    "Loading framebuffer size",
)
source = source[:draw_start] + draw_section + source[draw_end:]
tail = """            if let Some(frame_ms) = frame_ms {
                let cpu = now
                    .elapsed()
                    .saturating_sub(std::time::Duration::from_nanos(renderer.metrics().last_wait_ns))
                    .as_secs_f32()
                    * 1000.0;
                self.menu
                    .frame_graph
                    .record(frame_ms, cpu, renderer.gpu_times.last().copied());
                renderer.gpu_times.clear();
            }
        }
        let _ = horizon_client::spans::take();"""
tail_new = """            if let Some(frame_ms) = frame_ms {
                let cpu = now
                    .elapsed()
                    .saturating_sub(std::time::Duration::from_nanos(renderer.metrics().last_wait_ns))
                    .as_secs_f32()
                    * 1000.0;
                self.menu
                    .frame_graph
                    .record(frame_ms, cpu, renderer.gpu_times.last().copied());
                renderer.gpu_times.clear();
            }
        }\n        #[cfg(target_os = \"android\")]\n        if let Some(renderer) = &mut self.gles2 {
            let generation = renderer.window_generation();
            let atlas = self.gui.as_ref().map(|gui| &gui.atlas).unwrap_or(&self.boot);
            if let Err(error) = renderer.draw_pages(generation, &batch, atlas, size)
                .and_then(|()| renderer.present(generation))
            {
                self.error = Some(Box::new(std::io::Error::other(
                    format!("Horizon GLES2 loading HUD frame failed: {error}"),
                )));
                return;
            }
        }
        let _ = horizon_client::spans::take();"""
source = once(source, tail, tail_new, "Loading GLES2 HUD submission")

source = once(source,
    "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {\n        let handoff_at = Instant::now();",
    """    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {
        // Do not consume options, GUI assets, or the prepared renderer until
        // Game has a real GLES2 frame backend. This keeps Loading recoverable
        // and prevents a failed handoff from falling through to WGPU.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
        let handoff_at = Instant::now();""",
    "Preflight native Game backend before consuming Loading state")
source = once(source,
    "        #[cfg(target_os = \"android\")]\n        if self.gles2.is_some() {\n            return Err(\"Android native GLES2 loading is active, but the complete Horizon Game frame backend is not integrated yet\".into());\n        }\n        let renderer_at = Instant::now();\n        let renderer = if let Some(mut renderer) = self.prepared_renderer.take() {",
    "        let renderer_at = Instant::now();\n        let renderer = if let Some(mut renderer) = self.prepared_renderer.take() {",
    "Remove late fail-closed guard after state mutation")

source = once(source,
    """            App::Loading(loading) => {
                loading.surface_lost = true;
                if !loading.renderer_job_gl""",
    """            App::Loading(loading) => {
                loading.surface_lost = true;
                if let Some(renderer) = &mut loading.gles2 {
                    let generation = renderer.window_generation();
                    if let Err(error) = renderer.suspend(generation) {
                        log::error!("Native GLES2 loading suspend failed: {error}");
                    }
                }
                if !loading.renderer_job_gl""",
    "Loading EGL suspend")

for marker in (
    "gles2: Option<super::gles2_egl::Runtime>",
    "super::gles2_egl::Runtime::new(&window)",
    "renderer.resume(generation, window)",
    "renderer.suspend(generation)",
    "renderer.draw_pages(generation, &batch, atlas, size)",
    "renderer.present(generation)",
    "Horizon GLES2 loading HUD frame failed",
    "self.error = Some(Box::new(std::io::Error::other(",
    "Loading GLES2 prevents WGPU replacement preparation",
    "self.gles2.is_some()",
    "complete Horizon Game frame backend is not integrated yet",
):
    if marker not in source:
        raise SystemExit(f"Postcondition missing: {marker}")

game.write_text(source, encoding="utf-8")
print("Connected Android Loading HUD and EGL lifecycle to GLES2; world handoff remains fail-closed.")
