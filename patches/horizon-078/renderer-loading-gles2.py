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
    if text.count(new) == 1:
        return text
    count = text.count(old)
    if count == 1:
        return text.replace(old, new, 1)
    raise SystemExit(f"{label}: expected one pristine or installed anchor, found {count}")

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
if len(matched_sizes) == 1:
    draw_section = once(
        draw_section,
        matched_sizes[0],
        size_replacement,
        "Loading framebuffer size",
    )
elif not (len(matched_sizes) == 0 and draw_section.count(size_replacement) == 1):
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
                    }
                }
                if !loading.renderer_job_gl""",
    "Loading EGL suspend")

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
    "Game still lacks the complete native Frame pass graph and event-thread backend handoff",
):
    if marker not in source:
        raise SystemExit(f"Postcondition missing: {marker}")

# Game owns a backend-neutral object, not a concrete WGPU renderer. The
# WGPU implementation remains the fallback; the event-thread GLES2 Runtime
# will implement this same surface once the complete native frame graph lands.
game_backend = """/// A failed native LOD queue operation retains every operation not yet accepted.
struct GameLodQueueFailure {
    error: horizon_render_api::RenderBackendError,
    meshes: Vec<(horizon_render_types::LodTileKey, horizon_client::mesher::SectionMesh)>,
    removed: Vec<horizon_render_types::LodTileKey>,
    cutout: Option<Vec<(i32, i32)>>,
}

impl std::fmt::Display for GameLodQueueFailure {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{}", self.error)
    }
}

/// Renderer operations owned by the live Game event loop.
trait GameRendererBackend:
    horizon_render_api::NativeGameRenderBackend<
        horizon_client_render::gfx::HorizonFrameFamily,
        horizon_client::mesher::SectionMesh,
    >
{
    /// Upload or refresh CPU HUD state on the event-thread renderer.
    fn configure_hud(&mut self, atlas: &HudAtlas);

    /// Submit one complete live Game frame with its HUD resources. WGPU's
    /// implementation delegates to its normal frame graph; GLES2 overrides this
    /// method to render its supported passes, draw the HUD, and present once.
    fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        _hud: &HudBatch,
        _atlas: &HudAtlas,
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
        let generation = horizon_render_api::RenderBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::upload_native_section(
            self, generation, key, mesh, eye_in_section,
        )
    }

    fn evict_columns(
        &mut self,
        columns: &[(i32, i32)],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::RenderBackend::window_generation(self);
        horizon_render_api::NativeTerrainStreamBackend::evict_native_columns(
            self, generation, columns,
        )
    }

    fn update_occlusion(
        &mut self,
        camera: [f64; 3],
        distance: f32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = horizon_render_api::RenderBackend::window_generation(self);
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
        let generation = horizon_render_api::RenderBackend::window_generation(self);
        horizon_render_api::NativeLodStreamBackend::clear_native_lods(self, generation)
    }

    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_types::LodTileKey, horizon_client::mesher::SectionMesh)>,
        removed: Vec<horizon_render_types::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), GameLodQueueFailure> {
        let generation = horizon_render_api::RenderBackend::window_generation(self);
        if !horizon_render_api::NativeLodStreamBackend::supports_cutout_columns(self) {
            return Err(GameLodQueueFailure {
                error: horizon_render_api::RenderBackendError::new(
                    "Native LOD backend must preserve cutout-column residency",
                ),
                meshes,
                removed,
                cutout,
            });
        }
        if let Err(error) =
            horizon_render_api::NativeLodStreamBackend::set_native_cutout_columns(
                self, generation, cutout.clone(),
            )
        {
            return Err(GameLodQueueFailure { error, meshes, removed, cutout });
        }
        let revision =
            horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(self);
        let mut pending_meshes = meshes.into_iter();
        while let Some((tile, mesh)) = pending_meshes.next() {
            let key = (tile.x, tile.z, i32::from(tile.level));
            if let Err((error, rejected_mesh)) =
                horizon_render_api::NativeLodStreamBackend::queue_native_lod(
                    self, generation, revision, key, mesh,
                )
            {
                let mut remaining = vec![(tile, rejected_mesh)];
                remaining.extend(pending_meshes);
                return Err(GameLodQueueFailure {
                    error,
                    meshes: remaining,
                    removed,
                    cutout: None,
                });
            }
        }
        let mut pending_removals = removed.into_iter();
        while let Some(tile) = pending_removals.next() {
            if let Err(error) =
                horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(
                    self, generation, (tile.x, tile.z, i32::from(tile.level)),
                )
            {
                return Err(GameLodQueueFailure {
                    error,
                    meshes: Vec::new(),
                    removed: std::iter::once(tile).chain(pending_removals).collect(),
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
        let generation = horizon_render_api::RenderBackend::window_generation(self);
        horizon_render_api::NativeLodStreamBackend::upload_queued_native_lods(
            self, generation, budget,
        )
    }
}

impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }
}

"""
if "trait GameRendererBackend:" not in source:
    game_anchor = "struct Game<'a> {"
    source = once(source, game_anchor, game_backend + game_anchor, "Game backend trait")
elif "impl GameRendererBackend for Renderer" not in source:
    raise SystemExit("Game backend trait exists without its WGPU adapter")

game_field = "    renderer: Option<Renderer>,"
backend_field = (
    "    renderer: Option<Box<horizon_render_api::GameBackendHandle<"
    "'static, horizon_client_render::gfx::HorizonFrameFamily, horizon_client::mesher::SectionMesh>>>,"
)
boxed_field = "    renderer: Option<Box<dyn GameRendererBackend + 'a>>,"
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
    game_owner = game_owner.replace(boxed_field, game_field, 1)
else:
    raise SystemExit("Game renderer field is not the concrete WGPU fallback or a known backend wrapper")
source = source[:game_owner_start] + game_owner + source[game_owner_end:]
loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or game_field not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")

game_impl = source.find("impl ApplicationHandler for Game<'_>")
next_app_impl = source.find("\nimpl ApplicationHandler for ", game_impl + 1)
if game_impl < 0 or next_app_impl < 0 or game_impl > next_app_impl:
    raise SystemExit("Could not isolate Game ApplicationHandler renderer construction")
game_scope = source[game_impl:next_app_impl]
boxed_assignment = "self.renderer = Some(Box::new(r));"
plain_assignment = "self.renderer = Some(r);"
boxed_assignments = game_scope.count(boxed_assignment)
plain_assignments = game_scope.count(plain_assignment)
if boxed_assignments + plain_assignments != 2:
    raise SystemExit(
        "Pinned Horizon Game renderer construction inventory changed: "
        f"boxed={boxed_assignments}, plain={plain_assignments}"
    )
if boxed_assignments:
    game_scope = game_scope.replace(boxed_assignment, plain_assignment)
if game_scope.count(plain_assignment) != 2:
    raise SystemExit("Loading fallback must retain both concrete Game renderer construction assignments")
source = source[:game_impl] + game_scope + source[next_app_impl:]

boxed_handoff = "game.renderer = Some(Box::new(renderer));"
plain_handoff = "game.renderer = Some(renderer);"
if boxed_handoff in source:
    source = once(source, boxed_handoff, plain_handoff, "Game renderer handoff")
elif source.count(plain_handoff) != 1:
    raise SystemExit("Loading::finish Game renderer assignment is missing")

for marker in (
    "renderer: Option<Renderer>,",
    "impl GameRendererBackend for Renderer",
    "self.renderer = Some(r);",
    "game.renderer = Some(renderer);",
    "horizon_render_api::NativeGameRenderBackend<",
):
    if marker not in source:
        raise SystemExit("Concrete Game renderer boundary postcondition missing: " + marker)

game.write_text(source, encoding="utf-8")
print("Connected Android Loading HUD and EGL lifecycle to GLES2; world handoff remains fail-closed.")
