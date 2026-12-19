#!/usr/bin/env python3
"""Keep Game WGPU-concrete while preparing a fail-closed native backend handoff."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-trait-object.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
game_path = root / "crates/horizon-client/src/game.rs"
template_path = Path(__file__).resolve().parent / "game/loading_finish_backend.rs"
renderer_for_template_path = Path(__file__).resolve().parent / "game/renderer_for_backend.rs"
backend_path = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
backend_template_path = Path(__file__).resolve().parent / "game/gles2_game_backend.rs"
render_api_path = root / "crates/horizon-render-api/src/lib.rs"
native_box_template_path = Path(__file__).resolve().parent / "game/boxed_native_api_forwarding.rs"
game_box_template_path = Path(__file__).resolve().parent / "game/boxed_game_backend_forwarding.rs"
if any(not path.is_file() for path in (game_path, template_path, renderer_for_template_path, backend_path, backend_template_path, render_api_path, native_box_template_path, game_box_template_path)):
    raise SystemExit("Missing Game source, GLES2 backend source, or backend handoff templates")

source = game_path.read_text(encoding="utf-8")
original_source = source
template = template_path.read_text(encoding="utf-8").rstrip("\n")
renderer_for_template = renderer_for_template_path.read_text(encoding="utf-8").rstrip("\n")
backend_source = backend_path.read_text(encoding="utf-8")
backend_template = backend_template_path.read_text(encoding="utf-8")
render_api_source = render_api_path.read_text(encoding="utf-8")
native_box_template = native_box_template_path.read_text(encoding="utf-8").rstrip("\n")
game_box_template = game_box_template_path.read_text(encoding="utf-8").rstrip("\n")

# Box does not automatically implement a trait object’s supertraits. Forward
# the complete native backend contracts so Box<dyn GameRendererBackend> can be
# passed to generic Game helpers without unboxing at every call site.
native_box_marker = "impl<Frame, T> RenderBackend<Frame> for Box<T>"
if native_box_marker not in render_api_source:
    api_anchor = "#[cfg(test)]\nmod tests {"
    if render_api_source.count(api_anchor) != 1:
        raise SystemExit("Could not locate horizon-render-api test module for Box forwarding")
    render_api_source = render_api_source.replace(
        api_anchor, native_box_template + "\n\n" + api_anchor, 1,
    )
else:
    for marker in (
        "impl<Mesh, T> NativeTerrainStreamBackend<Mesh> for Box<T>",
        "impl<Mesh, T> NativeLodStreamBackend<Mesh> for Box<T>",
        "fn upload_queued_native_lods(&mut self, generation: WindowGeneration, budget: std::time::Duration)",
    ):
        if marker not in render_api_source:
            raise SystemExit("Existing horizon-render-api Box forwarding is incomplete: " + marker)

game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
loading_start = source.find("struct Loading {", game_start)
if game_start < 0 or game_end < 0 or loading_start < 0:
    raise SystemExit("Could not isolate Game and Loading renderer ownership")
game_fields = source[game_start:game_end]
concrete_field = "renderer: Option<Renderer>,"
boxed_field = "renderer: Option<Box<dyn GameRendererBackend>> ,".replace("> ,", ">,")
if boxed_field not in game_fields:
    if game_fields.count(concrete_field) != 1:
        raise SystemExit("Game renderer field is neither concrete WGPU nor the object-safe backend")
    game_fields = game_fields.replace(concrete_field, boxed_field, 1)
    source = source[:game_start] + game_fields + source[game_end:]

loading_start = source.find("struct Loading {")
loading_impl = source.find("impl Loading {", loading_start)
if loading_start < 0 or loading_impl < 0:
    raise SystemExit("Could not isolate Loading renderer ownership")
loading_fields = source[loading_start:loading_impl]
if "renderer: Option<Renderer>," not in loading_fields or "gles2: Option<super::gles2_egl::Runtime>," not in loading_fields:
    raise SystemExit("Loading must retain its WGPU fallback and Android EGL loading owner")

finish_start = source.find("    fn finish(&mut self, loaded: Loaded)", loading_impl)
if finish_start < 0:
    raise SystemExit("Could not locate Loading::finish")
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_end < 0:
    raise SystemExit("Could not isolate the end of Loading::finish")
finish = source[finish_start:finish_end]

# Keep native EGL owned by Loading until every required Frame and launcher
# consumer has been implemented and verified. This guard must precede take().
handoff_guard = """        // Keep Loading recoverable until the complete native Frame pass graph
        // and every Game/launcher consumer are implemented and verified.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
if handoff_guard not in finish:
    signature = "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {\n"
    if finish.count(signature) != 1:
        raise SystemExit("Could not install the fail-closed Loading-to-Game guard")
    finish = finish.replace(signature, signature + handoff_guard, 1)
if finish.find(handoff_guard) > finish.find("self.options.take()") or "self.options.take()" not in finish:
    raise SystemExit("Loading-to-Game guard must precede all Loading state consumption")

renderer_start = finish.find("        let renderer_at = Instant::now();")
renderer_end_marker = "        log::info!(\n            \"Horizon: world renderer ready after {} ms\","
renderer_end = finish.find(renderer_end_marker, renderer_start)
if renderer_start < 0 or renderer_end < 0:
    raise SystemExit("Could not isolate Loading::finish renderer construction")
existing_renderer = finish[renderer_start:renderer_end]
if "let renderer: Box<dyn GameRendererBackend> = Box::new(build_wgpu_renderer!());" not in existing_renderer:
    finish = finish[:renderer_start] + template + "\n" + finish[renderer_end:]
else:
    # Idempotence: require the WGPU staging backend; the guard was checked above.
    for marker in ("let renderer: Box<dyn GameRendererBackend> = Box::new(build_wgpu_renderer!());",):
        if marker not in existing_renderer:
            raise SystemExit("Existing trait-object handoff is incomplete: " + marker)

# The live Game must recreate whichever backend it already owns. WGPU keeps
# its background context; GLES2 creates a new EGL Runtime on the event thread.
trait_start = source.find("trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not isolate GameRendererBackend trait")
trait = source[trait_start:trait_end]
trait_method = """    /// Recreate the same backend after a window loss while preserving its
    /// backend-specific resource handoff and WGPU context reuse when present.
    fn recreate(
        &self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>>;
"""
if "fn recreate(\n        &self,\n        window: Arc<Window>," not in trait:
    anchor = "    fn screen_size(&self) -> [u32; 2];\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate backend framebuffer-size capability for recreation")
    trait = trait.replace(anchor, anchor + "\n" + trait_method, 1)
    source = source[:trait_start] + trait + source[trait_end:]

wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
if wgpu_start < 0 or wgpu_end < 0:
    raise SystemExit("Could not isolate WGPU GameRendererBackend adapter")
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_recreate = """    fn recreate(
        &self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>> {
        Ok(Box::new(build_renderer(
            window, offscreen, pack, gui, Some(self), None, api,
        )?))
    }

"""
if "fn recreate(\n        &self,\n        window: Arc<Window>," not in wgpu_impl:
    anchor = """    fn screen_size(&self) -> [u32; 2] {
        Renderer::screen_size(self)
    }
"""
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU screen-size adapter for renderer recreation")
    wgpu_impl = wgpu_impl.replace(anchor, anchor + "\n" + wgpu_recreate, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
if "Some(self)," not in source[wgpu_start:source.find("\n}\n", wgpu_start)]:
    raise SystemExit("WGPU recreation must preserve its previous background context")

game_box_marker = "impl<T: GameRendererBackend + ?Sized> GameRendererBackend for Box<T>"
if game_box_marker not in source:
    source = source[:wgpu_start] + game_box_template + "\n\n" + source[wgpu_start:]
else:
    for marker in (
        "fn render_game_frame(\n        &mut self,\n        frame: &horizon_client_render::frame::Frame<'_>,",
        "(**self).render_game_frame(frame, hud, atlas, gamma, fullbright, framebuffer_size)",
        "(**self).queue_lods(meshes, removed, cutout)",
    ):
        if marker not in source:
            raise SystemExit("Existing GameRendererBackend Box forwarding is incomplete: " + marker)

native_recreate = """    fn recreate(
        &self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        _api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>> {
        if offscreen {
            return Err(std::io::Error::other("native GLES2 cannot recreate an offscreen renderer").into());
        }
        let runtime = super::gles2_egl::Runtime::new(&window)
            .map_err(std::io::Error::other)?;
        let mut renderer = Gles2GameBackend::new(runtime, window);
        GameRendererBackend::set_world_assets(&mut renderer, pack, None)?;
        GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
        Ok(Box::new(renderer))
    }

"""
for label, path, current in (
    ("GLES2 backend template", backend_template_path, backend_template),
    ("GLES2 backend source", backend_path, backend_source),
):
    impl_start = current.find("impl GameRendererBackend for Gles2GameBackend {")
    impl_end = current.find("\n}\n", impl_start)
    if impl_start < 0 or impl_end < 0:
        raise SystemExit("Could not isolate " + label)
    impl_text = current[impl_start:impl_end]
    if "fn recreate(\n        &self,\n        window: Arc<Window>," not in impl_text:
        anchor = """    fn screen_size(&self) -> [u32; 2] {
        let size = self.window.inner_size();
        [size.width.max(1), size.height.max(1)]
    }
"""
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate GLES2 screen-size adapter in " + label)
        impl_text = impl_text.replace(anchor, anchor + "\n" + native_recreate, 1)
        current = current[:impl_start] + impl_text + current[impl_end:]
    if label == "GLES2 backend template":
        backend_template = current
    else:
        backend_source = current

# Preserve the existing WGPU context-reuse behavior when Game has a previous
# renderer; otherwise select GLES2 only for the Android OpenGL API preference.
renderer_for_start = source.find("    /// The renderer for the window, with the current block sprites, GUI")
renderer_for_end = source.find("    fn apply_settings(&mut self) {", renderer_for_start)
if renderer_for_start < 0 or renderer_for_end < 0:
    raise SystemExit("Could not isolate Game renderer recreation methods")
renderer_for = source[renderer_for_start:renderer_for_end]
if "fn renderer_for(\n        &self," not in renderer_for or "Result<Box<dyn GameRendererBackend>>" not in renderer_for:
    source = source[:renderer_for_start] + renderer_for_template + "\n" + source[renderer_for_end:]
else:
    for marker in (
        "GameRendererBackend::recreate(",
        "Gles2GameBackend::new(runtime, window.clone())",
        "Ok(Box::new(renderer))",
    ):
        if marker not in renderer_for:
            raise SystemExit("Existing Game renderer recreation is incomplete: " + marker)

updated_loading_start = source.find("struct Loading {")
updated_loading_impl = source.find("impl Loading {", updated_loading_start)
updated_finish_start = source.find(
    "    fn finish(&mut self, loaded: Loaded)", updated_loading_impl,
)
updated_finish_end = source.find(
    "\n    }\n}\n\n/// The application", updated_finish_start,
)
if updated_loading_impl < 0 or updated_finish_start < 0 or updated_finish_end < 0:
    raise SystemExit("Could not re-isolate Loading::finish after backend trait edits")
updated = source[:updated_finish_start] + finish + source[updated_finish_end:]
if updated != original_source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

for path, contents in ((backend_template_path, backend_template), (backend_path, backend_source)):
    if path.read_text(encoding="utf-8") != contents:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(contents)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

if render_api_path.read_text(encoding="utf-8") != render_api_source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=render_api_path.parent,
        prefix=render_api_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(render_api_source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, render_api_path)

print("Game owns the object-safe renderer backend; Loading keeps the native transfer fail-closed until the complete Frame graph is ready.")
