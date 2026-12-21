#!/usr/bin/env python3
"""Route Android Loading HUD frames through the event-thread GLES2 runtime."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
main = root / "crates/horizon-client/src/android_main.rs"
source = game.read_text(encoding="utf-8")
source_original = source
main_source = main.read_text(encoding="utf-8")

def once(text, old, new, label):
    if text.count(new) == 1:
        return text
    # The Android-only Loading policy patcher intentionally wraps this
    # desktop fallback in cfg(not(android)) after this patcher has installed
    # the initial EGL dispatch. Treat that downstream form as an installed
    # state when the combined migration test replays this patcher.
    if (label == "Loading initial EGL"
            and "let use_gles2 = !offscreen" in text
            and '#[cfg(not(target_os = "android"))]\n        if !use_gles2 {\n            match loading_renderer(' in text):
        return text
    count = text.count(old)
    if count == 1:
        return text.replace(old, new, 1)
    raise SystemExit(f"{label}: expected one pristine or installed anchor, found {count}")

def once_in_loading_resumed(text, old, new, label):
    impl_start = text.find("impl Loading")
    signature = "    fn resumed(&mut self, event_loop: &ActiveEventLoop)"
    start = text.find(signature, impl_start)
    if impl_start < 0 or start < 0:
        raise SystemExit(f"{label}: could not isolate Loading::resumed")
    next_method = re.search(r"\n    (?:pub(?:\(super\))? )?fn [A-Za-z_][A-Za-z0-9_]*\(", text[start + len(signature):])
    end = start + len(signature) + next_method.start() + 1 if next_method else len(text)
    method = once(text[start:end], old, new, label)
    return text[:start] + method + text[end:]

def patch_loading_resume_latch(text):
    impl_start = text.find("impl Loading")
    signature = "    fn resumed(&mut self, event_loop: &ActiveEventLoop)"
    start = text.find(signature, impl_start)
    if impl_start < 0 or start < 0:
        raise SystemExit("Loading::resumed callback missing")
    next_method = re.search(r"\n    (?:pub(?:\(super\))? )?fn [A-Za-z_][A-Za-z0-9_]*\(", text[start + len(signature):])
    end = start + len(signature) + next_method.start() + 1 if next_method else len(text)
    method = text[start:end]
    open_marker = signature + " {\n"
    if not method.startswith(open_marker):
        raise SystemExit("Loading::resumed opening anchor changed")
    method = method.replace(open_marker + "        self.surface_lost = false;\n", open_marker, 1)
    branch_marker = "        #[cfg(target_os = \"android\")]\n        if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window) {"
    while branch_marker in method:
        branch_start = method.find(branch_marker)
        body_start = method.find("{", branch_start + len(branch_marker) - 1)
        if body_start < 0:
            raise SystemExit("Loading GLES2 resume branch has no body")
        depth = 0
        branch_end = -1
        for index in range(body_start, len(method)):
            if method[index] == "{":
                depth += 1
            elif method[index] == "}":
                depth -= 1
                if depth == 0:
                    branch_end = index + 1
                    break
        if branch_end < 0:
            raise SystemExit("Loading GLES2 resume branch has unbalanced braces")
        if branch_end < len(method) and method[branch_end] == "\n":
            branch_end += 1
        method = method[:branch_start] + method[branch_end:]
    branch_new = """        #[cfg(target_os = "android")]
        if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window) {
            let generation = renderer.window_generation();
            if let Err(error) = renderer.resume(generation, window) {
                self.error = Some(std::io::Error::other(error).into());
                crate::game::exit_app(event_loop);
                return;
            }
            self.surface_lost = false;
            return;
        }
"""
    method = method.replace(open_marker, open_marker + branch_new, 1)
    if method.count(branch_new) != 1:
        raise SystemExit("Loading::resumed must have exactly one fail-closed GLES2 Runtime resume branch")
    return text[:start] + method + text[end:]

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
    installed = (
        ("renderer: Option<Renderer>,\n    #[cfg(target_os = \"android\")]\n    gles2: Option<super::gles2_egl::Runtime>," in source)
        if anchor == anchors[0] else
        ("gles2: None," in source)
        if anchor == anchors[1] else
        ("if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window)" in source)
        if anchor == anchors[2] else
        ("let use_gles2 = !offscreen" in source)
        if anchor == anchors[3] else
        ("if let Some(renderer) = &mut self.gles2" in source)
        if anchor == anchors[4] else
        ("let renderer_at = Instant::now();" in source)
        if anchor == anchors[6] else
        ("if let Some(renderer) = &mut loading.gles2" in source)
        if anchor == anchors[7] else False
    )
    if count != 1 and not (count == 0 and installed):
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

source = patch_loading_resume_latch(source)

loading_start = source.find("struct Loading {")
resume_start = source.find("fn resumed(&mut self, event_loop: &ActiveEventLoop) {", loading_start)
resume_end = source.find("\n    fn ", resume_start + 1)
if loading_start < 0 or resume_start < 0 or resume_end < 0:
    raise SystemExit("Could not isolate Loading::resumed WGPU surface reattachment")
loading_resume = source[resume_start:resume_end]
concrete_old = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = renderer.recreate_surface() {
                self.error = Some(error);
                crate::game::exit_app(event_loop);
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                renderer.resize(size.width, size.height);
            }
            return;
        }"""
concrete_new = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = renderer.recreate_surface() {
                self.error = Some(error);
                crate::game::exit_app(event_loop);
                return;
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                renderer.resize(size.width, size.height);
                self.surface_lost = false;
            }
            return;
        }"""
trait_old = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
                self.error = Some(error);
                crate::game::exit_app(event_loop);
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);
            }
            return;
        }"""
trait_new = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
                self.error = Some(error);
                crate::game::exit_app(event_loop);
                return;
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);
                self.surface_lost = false;
            }
            return;
        }"""
trait_box_old = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
                self.error = Some(Box::new(error));
                crate::game::exit_app(event_loop);
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);
            }
            return;
        }"""
trait_box_new = """        if self.renderer_job_gl && self.renderer_job.is_some() {
            return;
        }
        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer) {
                self.error = Some(Box::new(error));
                crate::game::exit_app(event_loop);
                return;
            } else if let Some(window) = &self.window {
                let size = window.inner_size();
                horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);
                self.surface_lost = false;
            }
            return;
        }"""
if concrete_old in loading_resume or concrete_new in loading_resume:
    loading_resume = once(loading_resume, concrete_old, concrete_new, "Loading WGPU resume clears surface lost only after successful recreate and resize")
elif trait_box_old in loading_resume or trait_box_new in loading_resume:
    loading_resume = once(loading_resume, trait_box_old, trait_box_new, "Loading WGPU resume clears surface lost only after successful recreate and resize")
elif trait_old in loading_resume or trait_new in loading_resume:
    loading_resume = once(loading_resume, trait_old, trait_new, "Loading WGPU resume clears surface lost only after successful recreate and resize")
else:
    raise SystemExit("Loading WGPU resume has neither concrete nor backend-neutral surface recreation anchor")
resize_positions = [
    position for position in (
        loading_resume.find("renderer.resize(size.width, size.height);"),
        loading_resume.find("RenderBackend::resize(renderer, size.width, size.height);"),
    ) if position >= 0
]
resize_at = max(resize_positions) if resize_positions else -1
clear_at = loading_resume.find("self.surface_lost = false;", resize_at)
if resize_at < 0 or clear_at < resize_at:
    raise SystemExit("Loading WGPU resume clears surface_lost before resize")
source = source[:resume_start] + loading_resume + source[resume_end:]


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
            if let Some(renderer) = &mut self.gles2 {
                let generation = renderer.window_generation();
                if let Err(error) = renderer.resume(generation, &window) {
                    self.error = Some(std::io::Error::other(error).into());
                    crate::game::exit_app(event_loop);
                    return;
                }
            } else {
                match super::gles2_egl::Runtime::new(&window) {
                    Ok(renderer) => self.gles2 = Some(renderer),
                    Err(error) => {
                        self.error = Some(std::io::Error::other(error).into());
                        crate::game::exit_app(event_loop);
                        return;
                    }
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

source = once_in_loading_resumed(
    source,
    "        self.window = Some(window);",
    "        self.surface_lost = false;\n        self.window = Some(window);",
    "Loading clears lost-surface latch only after new GLES2/WGPU renderer creation succeeds",
)

source = once(source,
    "        if let Some(renderer) = &mut self.renderer {\n            if let Err(e) = renderer.set_loading_ui(&bundle.atlas, bundle.panorama.as_ref()) {",
    """        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.gles2 {
            let generation = renderer.window_generation();
            if let Err(error) = renderer.invalidate_hud(generation) {
                self.error = Some(Box::new(std::io::Error::other(
                    format!("Could not replace the GLES2 loading HUD atlas: {error}"),
                )));
                return;
            }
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
            .map(|r| r.screen_size())
        else {
            return;
        };""",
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
size_replacement = """        let size = self.renderer.as_ref()
            .map(|renderer| renderer.screen_size())
            .or_else(|| self.window.as_ref().map(|window| {
                let size = window.inner_size();
                [size.width.max(1), size.height.max(1)]
            }));
        let Some(size) = size else { return; };"""
final_size_replacement = size_replacement.replace("renderer.screen_size()", "GameRendererBackend::screen_size(renderer)")
if len(matched_sizes) == 1:
    draw_section = once(
        draw_section,
        matched_sizes[0],
        size_replacement,
        "Loading framebuffer size",
    )
elif not (len(matched_sizes) == 0 and (draw_section.count(size_replacement) == 1 or draw_section.count(final_size_replacement) == 1)):
    raise SystemExit(f"Loading framebuffer anchor is ambiguous or missing: {[draw_section.count(anchor) for anchor in size_anchors]}")
source = source[:draw_start] + draw_section + source[draw_end:]
draw_start = source.find("fn draw(&mut self)", source.find("impl Loading"))
draw_end = source.find("fn finish(&mut self, loaded: Loaded)", draw_start)
if draw_start < 0 or draw_end < 0:
    raise SystemExit("Could not isolate Loading::draw for GLES2 HUD submission")
draw_section = source[draw_start:draw_end]
spans_anchor = "        let _ = horizon_client::spans::take();"
gles2_submit = """        #[cfg(target_os = "android")]
        if let Some(renderer) = &mut self.gles2 {
            let generation = renderer.window_generation();
            let atlas = self.gui.as_ref().map(|gui| &gui.atlas).unwrap_or(&self.boot);
            let animation_tick = (self.started.elapsed().as_millis() / 50) as u64;
            if let Err(error) = renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)
                .and_then(|()| renderer.present(generation))
            {
                self.error = Some(Box::new(std::io::Error::other(
                    format!("Horizon GLES2 loading HUD frame failed: {error}"),
                )));
                return;
            }
        }
"""
if draw_section.count(gles2_submit) == 1:
    pass
elif draw_section.count(spans_anchor) == 1:
    draw_section = once(
        draw_section,
        spans_anchor,
        gles2_submit + spans_anchor,
        "Loading GLES2 HUD submission",
    )
else:
    raise SystemExit("Loading HUD spans boundary is ambiguous or missing")
source = source[:draw_start] + draw_section + source[draw_end:]


finish_start = source.find("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate Loading::finish native handoff guard")
finish_scope = source[finish_start:finish_end]
guard_code = """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
android_finish_guard = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
installed_guards = [guard for guard in (guard_code, android_finish_guard) if guard in finish_scope]
if len(installed_guards) > 1:
    raise SystemExit("Loading::finish contains conflicting native Game handoff guards")
if not installed_guards:
    signature = "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {\n"
    if finish_scope.count(signature) != 1 or "self.options.take()" not in finish_scope:
        raise SystemExit("Preflight native Game backend before consuming Loading state: cannot safely isolate the method signature and state-consumption boundary")
    installed = """        // Keep Loading recoverable until the complete native Frame pass graph
        // and every Game/launcher consumer are implemented and verified.
""" + guard_code
    finish_scope = finish_scope.replace(signature, signature + installed, 1)
    source = source[:finish_start] + finish_scope + source[finish_end:]
    installed_guards = [guard_code]
if finish_scope.find(installed_guards[0]) < 0 or finish_scope.find(installed_guards[0]) > finish_scope.find("self.options.take()"):
    raise SystemExit("Native GLES2 guard must precede Loading state consumption")
late_guard = """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android native GLES2 loading is active, but the complete Horizon Game frame backend is not integrated yet".into());
        }
"""
if late_guard in source:
    source = source.replace(late_guard, "", 1)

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
                        loading.error = Some(std::io::Error::other(error).into());
                        crate::game::exit_app(event_loop);
                        return;
                    }
                }
                if !loading.renderer_job_gl""",
    "Loading EGL suspend")

source = once(source,
    """        if self.window.as_ref().is_none_or(|w| w.id() != id) {
            return;
        }
        follow_keymap(&mut event);""",
    """        if self.window.as_ref().is_none_or(|w| w.id() != id) {
            return;
        }
        #[cfg(target_os = "android")]
        if self.surface_lost && matches!(&event, WindowEvent::RedrawRequested) {
            return;
        }
        follow_keymap(&mut event);""",
    "Loading lost-surface queued redraw guard")

for marker in (
    "gles2: Option<super::gles2_egl::Runtime>",
    "super::gles2_egl::Runtime::new(&window)",
    "renderer.resume(generation, window)",
    "renderer.suspend(generation)",
    "renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)",
    "renderer.present(generation)",
    "Horizon GLES2 loading HUD frame failed",
    "self.error = Some(Box::new(std::io::Error::other(",
    "legacy WGPU replacement worker while that context is active",
    "self.gles2.is_some()",
    "loading.error = Some(std::io::Error::other(error).into())",
    "crate::game::exit_app(event_loop)",
    "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)",
    "Game still lacks the complete native Frame pass graph and event-thread backend handoff",
):
    if marker not in source:
        raise SystemExit(f"Postcondition missing: {marker}")

# Game frame/terrain operations use a backend-neutral contract. The concrete
# WGPU owner remains in Game while legacy services are migrated; the GLES2
# Runtime adapter is installed separately, and live world handoff stays guarded.
game_backend = """/// A failed native LOD queue operation retains every operation not yet accepted.
struct GameLodQueueFailure {
    error: horizon_render_api::RenderBackendError,
    meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,
    removed: Vec<horizon_render_api::LodTileKey>,
    cutout: Option<Vec<(i32, i32)>>,
}

impl std::fmt::Display for GameLodQueueFailure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{}", self.error)
    }
}

/// Renderer operations owned by the live Game event loop.
pub(crate) trait GameRendererBackend:
    horizon_render_api::NativeGameRenderBackend<
        horizon_client_render::gfx::HorizonFrameFamily,
        horizon_client::mesher::SectionMesh,
    >
{
    /// Upload or refresh CPU HUD state on the event-thread renderer.
    fn configure_hud(&mut self, atlas: &HudAtlas);

    /// Whether the backend can reuse its current atlas/pipeline layout for this pack.
    fn matches_sprite_layout(&self, layers: u32) -> bool;

    /// Install CPU-owned world assets without exposing WGPU device or texture handles.
    fn set_world_assets(
        &mut self,
        pack: &PackResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError>;

    /// Visible block entities retained by their owning section and fade timer.
    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_>;

    /// Physical framebuffer dimensions used to build HUD batches.
    fn screen_size(&self) -> [u32; 2];

    /// Shared CPU frustum used to cull entities before backend submission.
    fn camera_frustum(
        &self,
        fov_degrees: f32,
        yaw: f32,
        pitch: f32,
        bob: glam::Mat4,
        depth_far: f32,
    ) -> horizon_client_render::gfx::Frustum {
        let [width, height] = self.screen_size();
        horizon_client_render::gfx::camera_frustum_for_screen(
            fov_degrees,
            yaw,
            pitch,
            bob,
            depth_far,
            width as f32 / height.max(1) as f32,
        )
    }

    /// Detect a physical display-size change that requires UI layout refresh.
    fn display_changed(&mut self) -> bool;

    /// Whether the active backend can render the optional water reflection plane.
    fn wants_water_plane(&self) -> bool;

    /// Enable or disable optional per-pass timing collection.
    fn set_pass_timing(&mut self, on: bool);

    /// Apply user-facing renderer settings without exposing WGPU fields to Game.
    fn apply_ui_settings(
        &mut self,
        settings: &horizon_client::settings::Settings,
        hdr_marker: &std::path::Path,
    );

    /// Update an optional HDR calibration overlay. Backends without HDR ignore it.
    fn set_hdr_calibration(
        &mut self,
        _calibration: Option<(u32, f32, f32)>,
    ) {
    }

    /// Whether a native shader pack already supplies sun-shadow geometry.
    fn native_shadow(&self) -> bool;

    /// Invalidate an optional cached menu blur.
    fn invalidate_menu_blur(&mut self);

    /// Whether the backend has a reusable menu blur for this radius.
    fn has_cached_menu_blur(&self, radius: f32) -> bool;

    /// Enable or disable detailed GPU timing samples when supported.
    fn set_detailed_gpu_timing(&mut self, enabled: bool);

    /// Submit one complete live Game frame with its HUD resources. WGPU's
    /// implementation delegates to its normal frame graph; GLES2 overrides this
    /// method to render its supported passes, draw the HUD, and present once.
    fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        _hud: &HudBatch,
        _atlas: &HudAtlas,
        _gamma: f32,
        _fullbright: bool,
        _framebuffer_size: [u32; 2],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        horizon_render_api::RenderBackend::render_frame(self, frame)
    }

    fn upload_section(
        &mut self,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::upload_native_section(
            self, generation, key, mesh, eye_in_section,
        )
    }

    fn evict_columns(
        &mut self,
        columns: &[(i32, i32)],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::evict_native_columns(self, generation, columns)
    }

    fn update_occlusion(
        &mut self,
        camera: [f64; 3],
        distance: f32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::update_native_occlusion(
            self, generation, camera, distance,
        )
    }

    fn section_lod_revision(&self) -> u64 {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(self)
    }

    fn lod_detail_columns(&self) -> Vec<(i32, i32)> {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_columns(self)
    }

    fn clear_lods(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeLodStreamBackend::clear_native_lods(self, generation)
    }

    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,
        removed: Vec<horizon_render_api::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), GameLodQueueFailure> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        if let Err(error) = horizon_render_api::NativeLodStreamBackend::set_native_cutout_columns(
            self, generation, cutout.clone(),
        ) {
            return Err(GameLodQueueFailure { error, meshes, removed, cutout });
        }
        let expected_revision =
            horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(self);
        let mut remaining_meshes = meshes.into_iter();
        while let Some((key, mesh)) = remaining_meshes.next() {
            let native_key = (key.x, key.z, i32::from(key.level));
            if let Err((error, mesh)) = horizon_render_api::NativeLodStreamBackend::queue_native_lod(
                self, generation, expected_revision, native_key, mesh,
            ) {
                let mut pending_meshes = vec![(key, mesh)];
                pending_meshes.extend(remaining_meshes);
                return Err(GameLodQueueFailure {
                    error,
                    meshes: pending_meshes,
                    removed,
                    cutout: None,
                });
            }
        }
        let mut remaining_removed = removed.into_iter();
        while let Some(key) = remaining_removed.next() {
            let native_key = (key.x, key.z, i32::from(key.level));
            if let Err(error) = horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(
                self, generation, native_key,
            ) {
                let mut pending_removed = vec![key];
                pending_removed.extend(remaining_removed);
                return Err(GameLodQueueFailure {
                    error,
                    meshes: Vec::new(),
                    removed: pending_removed,
                    cutout: None,
                });
            }
        }
        Ok(())
    }

    fn upload_lods(
        &mut self,
        budget: std::time::Duration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::NativeTerrainStreamBackend::window_generation(self);
        horizon_render_api::NativeLodStreamBackend::upload_queued_native_lods(self, generation, budget)
    }
}

impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        self.hud.sprite_animations = atlas
            .sprite_animations
            .iter()
            .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
            .collect();
        self.hud.set_text_shader(&self.device, atlas.text_shader.as_deref());
    }

    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(Renderer::visible_block_entities(self, fade_seconds))
    }
}

"""
if "trait GameRendererBackend:" not in source:
    game_anchor = "struct Game<'a> {"
    source = once(source, game_anchor, game_backend + game_anchor, "Game backend trait")
else:
    trait_start = source.find("trait GameRendererBackend:")
    game_anchor_at = source.find("struct Game<'a> {", trait_start)
    backend_start = source.rfind(
        "/// A failed native LOD queue operation retains every operation not yet accepted.",
        0,
        trait_start,
    )
    if backend_start < 0:
        backend_start = trait_start
    contract = source[trait_start:game_anchor_at] if game_anchor_at > trait_start else ""
    complete_contract = (
        "horizon_render_api::NativeGameRenderBackend<" in contract
        and "fn matches_sprite_layout(&self, layers: u32) -> bool;" in contract
        and "fn set_world_assets(" in contract
        and "fn apply_ui_settings(" in contract
        and "fn set_hdr_calibration(" in contract
        and "fn render_game_frame(" in contract
        and "fn visible_block_entities(" in contract
        and "Renderer::visible_block_entities(self, fade_seconds)" in contract
        and "NativeTerrainStreamBackend::window_generation(self)" in contract
        and "NativeTerrainStreamBackend::upload_native_section(" in contract
        and "NativeLodStreamBackend::queue_native_lod(" in contract
        and "NativeLodStreamBackend::upload_queued_native_lods(" in contract
        and "impl GameRendererBackend for Renderer" in contract
    )
    if not complete_contract:
        if backend_start < 0 or game_anchor_at < 0:
            raise SystemExit("Could not isolate the incomplete GameRendererBackend contract for upgrade")
        source = source[:backend_start] + game_backend + source[game_anchor_at:]
    elif "impl GameRendererBackend for Renderer" not in contract:
        raise SystemExit("Game backend trait exists without its WGPU adapter")

game_field = "    renderer: Option<Renderer>,"
backend_field = (
    "    renderer: Option<Box<horizon_render_api::GameBackendHandle<"
    "'static, horizon_client_render::gfx::HorizonFrameFamily, horizon_client::mesher::SectionMesh>>>,"
)
boxed_field = "    renderer: Option<Box<dyn GameRendererBackend + 'a>>,"
object_field = "    renderer: Option<Box<dyn GameRendererBackend>>,"
game_owner_start = source.find("struct Game<'a> {")
game_owner_end = source.find("\n}", game_owner_start)
if game_owner_start < 0 or game_owner_end < 0:
    raise SystemExit("Could not isolate Game renderer field before GLES2 handoff")
game_owner = source[game_owner_start:game_owner_end]
if game_owner.count(game_field) == 1:
    pass
elif game_owner.count(backend_field) == 1:
    game_owner = game_owner.replace(backend_field, game_field, 1)
elif game_owner.count(boxed_field) == 1:
    game_owner = game_owner.replace(boxed_field, object_field, 1)
elif game_owner.count(object_field) == 1:
    pass
else:
    raise SystemExit("Game renderer field is not a recognized concrete or object-safe backend owner")
source = source[:game_owner_start] + game_owner + source[game_owner_end:]
loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or game_field not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")

game_impl = source.find("impl ApplicationHandler for Game<'_>")
next_app_impl = source.find("\nstruct Loading {", game_impl + 1)
if game_impl < 0 or next_app_impl < 0 or game_impl > next_app_impl:
    raise SystemExit("Could not isolate Game ApplicationHandler renderer construction")
game_scope = source[game_impl:next_app_impl]
boxed_assignment = "self.renderer = Some(Box::new(r));"
plain_assignment = "self.renderer = Some(r);"
boxed_assignments = game_scope.count(boxed_assignment)
plain_assignments = game_scope.count(plain_assignment)
if (boxed_assignments, plain_assignments) == (1, 0):
    game_scope = game_scope.replace(boxed_assignment, plain_assignment, 1)
elif (boxed_assignments, plain_assignments) != (0, 1):
    raise SystemExit(
        "Pinned Horizon Game renderer construction inventory changed; expected one concrete Game assignment: "
        f"boxed={boxed_assignments}, plain={plain_assignments}"
    )
source = source[:game_impl] + game_scope + source[next_app_impl:]

boxed_handoff = "game.renderer = Some(Box::new(renderer));"
plain_handoff = "game.renderer = Some(renderer);"
if source.count(boxed_handoff) == 1 and plain_handoff not in source:
    source = source.replace(boxed_handoff, plain_handoff, 1)
elif source.count(plain_handoff) != 1 or boxed_handoff in source:
    raise SystemExit("Loading::finish Game renderer assignment is missing")

for marker in (
    "renderer: Option<Renderer>,",
    "impl GameRendererBackend for Renderer",
    "horizon_render_api::NativeGameRenderBackend<",
    "fn matches_sprite_layout(&self, layers: u32) -> bool;",
    "fn set_world_assets(\n        &mut self,\n        pack: &PackResources,",
    "fn apply_ui_settings(\n        &mut self,\n        settings: &horizon_client::settings::Settings,",
    "        hdr_marker: &std::path::Path,\n    );",
    "fn set_hdr_calibration(\n        &mut self,\n        _calibration: Option<(u32, f32, f32)>,",
    "fn screen_size(&self) -> [u32; 2];",
    "fn camera_frustum(",
    "fn display_changed(&mut self) -> bool;",
    "fn wants_water_plane(&self) -> bool;",
    "fn set_pass_timing(&mut self, on: bool);",
    "fn native_shadow(&self) -> bool;",
    "fn invalidate_menu_blur(&mut self);",
    "fn has_cached_menu_blur(&self, radius: f32) -> bool;",
    "fn set_detailed_gpu_timing(&mut self, enabled: bool);",
    "_gamma: f32,",
    "_fullbright: bool,",
):
    if marker not in source:
        raise SystemExit("Concrete Game renderer boundary postcondition missing: " + marker)

game_owner_start = source.find("struct Game<'a> {")
game_owner_end = source.find("\n}", game_owner_start)
game_owner = source[game_owner_start:game_owner_end] if game_owner_start >= 0 and game_owner_end > game_owner_start else ""
if game_field not in game_owner and object_field not in game_owner:
    raise SystemExit("Game must retain one valid renderer owner while Loading keeps its WGPU fallback")
if game_scope.count(plain_assignment) != 1 or boxed_assignment in game_scope:
    raise SystemExit("Game must retain exactly one concrete WGPU renderer construction site")
loading_impl_start = source.find("impl Loading {")
loading_impl_end = source.find("\nimpl ApplicationHandler for App", loading_impl_start)
if loading_impl_start < 0 or loading_impl_end < 0:
    raise SystemExit("Could not isolate Loading's concrete renderer construction")
loading_impl = source[loading_impl_start:loading_impl_end]
if loading_impl.count(plain_assignment) != 1 or boxed_assignment in loading_impl:
    raise SystemExit("Loading must retain exactly one concrete WGPU renderer construction")
if source.count(plain_handoff) != 1 or boxed_handoff in source:
    raise SystemExit("Loading-to-Game backend handoff must assign the already-boxed renderer")

if source != source_original:
    game.write_text(source, encoding="utf-8")
print("Connected Android Loading HUD and EGL lifecycle to GLES2; world handoff remains fail-closed.")
