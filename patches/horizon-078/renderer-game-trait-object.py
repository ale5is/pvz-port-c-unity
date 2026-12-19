#!/usr/bin/env python3
"""Patch backend capabilities while keeping Game WGPU-concrete and native handoff fail-closed."""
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
control_path = root / "crates/horizon-client/src/game/control.rs"
if any(not path.is_file() for path in (game_path, template_path, renderer_for_template_path, backend_path, backend_template_path, control_path)):
    raise SystemExit("Missing Game source, GLES2 backend source, or backend handoff templates")

source = game_path.read_text(encoding="utf-8")
original_source = source
template = template_path.read_text(encoding="utf-8").rstrip("\n")
renderer_for_template = renderer_for_template_path.read_text(encoding="utf-8").rstrip("\n")
backend_source = backend_path.read_text(encoding="utf-8")
backend_template = backend_template_path.read_text(encoding="utf-8")
control_source = control_path.read_text(encoding="utf-8")

game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
loading_start = source.find("struct Loading {", game_start)
if game_start < 0 or game_end < 0 or loading_start < 0:
    raise SystemExit("Could not isolate Game and Loading renderer ownership")
game_fields = source[game_start:game_end]
concrete_field = "renderer: Option<Renderer>,"
boxed_field = "renderer: Option<Box<dyn GameRendererBackend>> ,".replace("> ,", ">,")
if boxed_field in game_fields:
    if game_fields.count(boxed_field) != 1:
        raise SystemExit("Game renderer object owner is ambiguous")
    game_fields = game_fields.replace(boxed_field, concrete_field, 1)
    source = source[:game_start] + game_fields + source[game_end:]
elif game_fields.count(concrete_field) != 1:
    raise SystemExit("Game must retain exactly one concrete WGPU renderer until legacy consumers are migrated")
if source[game_start:source.find("\n}", game_start)].count(concrete_field) != 1:
    raise SystemExit("Game renderer owner must remain concrete WGPU during the staged backend migration")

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
if "let renderer = build_wgpu_renderer!();" not in existing_renderer:
    finish = finish[:renderer_start] + template + "\n" + finish[renderer_end:]
else:
    # Idempotence: retain a concrete WGPU owner until every legacy consumer is migrated.
    for marker in ("let renderer = build_wgpu_renderer!();",):
        if marker not in existing_renderer:
            raise SystemExit("Existing concrete WGPU handoff is incomplete: " + marker)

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
    # The trait grew; every subsequent slice must use offsets from the updated
    # source, not the pre-insertion byte positions.
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    if trait_start < 0 or trait_end < 0:
        raise SystemExit("Could not re-isolate GameRendererBackend after adding recreation")
    trait = source[trait_start:trait_end]

# WGPU-only A/B controls are explicit, fallible backend capabilities. Native
# GLES2 rejects them rather than reporting fabricated state or fake success.
debug_control_methods = """    fn set_flat_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;
    fn set_indirect_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;
    fn set_late_sky(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn set_settled_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn set_static_cutout(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn set_opaque_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn set_section_cull(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;
    fn set_section_sides(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
    fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;
"""
debug_control_names = (
    "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
    "set_late_sky", "set_settled_terrain", "set_static_cutout",
    "set_opaque_terrain", "set_section_cull", "section_cull",
    "set_section_sides", "section_sides",
)
trait_has_debug_controls = [f"fn {name}(" in trait for name in debug_control_names]
if not any(trait_has_debug_controls):
    anchor = "    fn display_changed(&mut self) -> bool;\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate GameRendererBackend debug-control insertion point")
    trait = trait.replace(anchor, debug_control_methods + anchor, 1)
    source = source[:trait_start] + trait + source[trait_end:]
elif not all(trait_has_debug_controls):
    raise SystemExit("GameRendererBackend has a partial WGPU debug-control capability set")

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

wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_debug_controls = """    fn set_flat_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_flat_draws(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Ok(Renderer::flat_draws(self))
    }
    fn set_indirect_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_indirect_draws(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Ok(self.multi_draw)
    }
    fn set_late_sky(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_late_sky(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn set_settled_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_settled_terrain(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn set_static_cutout(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_static_cutout(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn set_opaque_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_opaque_terrain(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn set_section_cull(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_section_cull(self, on)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }
    fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Ok(Renderer::section_cull(self))
    }
    fn set_section_sides(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::set_section_sides(self, on);
        Ok(())
    }
    fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Ok(Renderer::section_sides(self))
    }

"""
wgpu_has_debug_controls = [f"fn {name}(" in wgpu_impl for name in debug_control_names]
if not any(wgpu_has_debug_controls):
    anchor = "    fn display_changed(&mut self) -> bool {\n"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU debug-control forwarding insertion point")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_debug_controls + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif not all(wgpu_has_debug_controls):
    raise SystemExit("WGPU GameRendererBackend has a partial debug-control forwarding set")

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
    native_debug_controls = """    fn set_flat_draws(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-draws"))
    }
    fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-draws state"))
    }
    fn set_indirect_draws(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-indirect"))
    }
    fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-indirect state"))
    }
    fn set_late_sky(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support sky-order"))
    }
    fn set_settled_terrain(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support settled-terrain"))
    }
    fn set_static_cutout(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support static-cutout"))
    }
    fn set_opaque_terrain(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support terrain-passes"))
    }
    fn set_section_cull(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-cull"))
    }
    fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-cull state"))
    }
    fn set_section_sides(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-sides"))
    }
    fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-sides state"))
    }

"""
    native_has_debug_controls = [f"fn {name}(" in impl_text for name in debug_control_names]
    if not any(native_has_debug_controls):
        anchor = "    fn display_changed(&mut self) -> bool {\n"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate " + label + " debug-control rejection insertion point")
        impl_text = impl_text.replace(anchor, native_debug_controls + anchor, 1)
    elif not all(native_has_debug_controls):
        raise SystemExit(label + " has a partial debug-control rejection set")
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

# Route all eight control-socket commands through the fallible backend API.
control_start = control_source.find('            "section-draws" => {')
control_end = control_source.find('            "sculk" =>', control_start)
if control_start < 0 or control_end < 0:
    raise SystemExit("Could not isolate renderer debug-control command arms")
new_control_arms = """            "section-draws" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("flat") => super::GameRendererBackend::set_flat_draws(r, true)?,
                    Some("indirect") => super::GameRendererBackend::set_flat_draws(r, false)?,
                    Some(other) => return Err(format!("unknown section draw mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "flat": super::GameRendererBackend::flat_draws(r)? })))
            }
            "section-indirect" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    Some("on") => super::GameRendererBackend::set_indirect_draws(r, true)?,
                    Some("off") => super::GameRendererBackend::set_indirect_draws(r, false)?,
                    _ => return Err("section-indirect on|off".into()),
                }
                Ok(Some(json!({ "ok": true, "indirect": super::GameRendererBackend::indirect_draws(r)? })))
            }
            "sky-order" => {
                let on = match arg(1)? {
                    "early" => false,
                    "late" => true,
                    _ => return Err("sky-order early|late".into()),
                };
                super::GameRendererBackend::set_late_sky(
                    self.renderer.as_mut().ok_or("no renderer")?, on,
                )?;
                ok()
            }
            "settled-terrain" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("settled-terrain on|off".into()),
                };
                super::GameRendererBackend::set_settled_terrain(
                    self.renderer.as_mut().ok_or("no renderer")?, on,
                )?;
                ok()
            }
            "static-cutout" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("static-cutout on|off".into()),
                };
                super::GameRendererBackend::set_static_cutout(
                    self.renderer.as_mut().ok_or("no renderer")?, on,
                )?;
                ok()
            }
            "terrain-passes" => {
                let on = match arg(1)? {
                    "single" => false,
                    "split" => true,
                    _ => return Err("terrain-passes single|split".into()),
                };
                super::GameRendererBackend::set_opaque_terrain(
                    self.renderer.as_mut().ok_or("no renderer")?, on,
                )?;
                ok()
            }
            "section-cull" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => super::GameRendererBackend::set_section_cull(r, true)?,
                    Some("off") => super::GameRendererBackend::set_section_cull(r, false)?,
                    Some(other) => return Err(format!("unknown section cull mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "cull": super::GameRendererBackend::section_cull(r)? })))
            }
            "section-sides" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => super::GameRendererBackend::set_section_sides(r, true)?,
                    Some("off") => super::GameRendererBackend::set_section_sides(r, false)?,
                    Some(other) => return Err(format!("unknown section sides mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "sides": super::GameRendererBackend::section_sides(r)? })))
            }
"""
old_control_arms = control_source[control_start:control_end]
if old_control_arms != new_control_arms:
    if all(f"super::GameRendererBackend::{name}(" in old_control_arms for name in debug_control_names):
        pass
    elif any(f"super::GameRendererBackend::{name}(" in old_control_arms for name in debug_control_names):
        raise SystemExit("Control socket has a partial backend debug-control migration")
    else:
        control_source = control_source[:control_start] + new_control_arms + control_source[control_end:]
if control_source.count('            "section-draws" => {') != 1 or control_source.count('            "section-sides" => {') != 1:
    raise SystemExit("Control socket debug-control command arms are not unique")
for name in debug_control_names:
    if f"super::GameRendererBackend::{name}(" not in control_source:
        raise SystemExit("Control socket is missing backend debug-control dispatch: " + name)
if "r.multi_draw" in control_source or any(
    f"r.{name}(" in control_source for name in (
        "set_flat_draws", "flat_draws", "set_indirect_draws", "set_late_sky",
        "set_settled_terrain", "set_static_cutout", "set_opaque_terrain",
        "set_section_cull", "section_cull", "set_section_sides", "section_sides",
    )
):
    raise SystemExit("Control socket still accesses WGPU-only renderer debug state directly")

# Preserve the existing WGPU context-reuse behavior when Game has a previous
# renderer; otherwise select GLES2 only for the Android OpenGL API preference.
renderer_for_start = source.find("    /// The renderer for the window, with the current block sprites, GUI")
renderer_for_end = source.find("    fn apply_settings(&mut self) {", renderer_for_start)
if renderer_for_start < 0 or renderer_for_end < 0:
    raise SystemExit("Could not isolate Game renderer recreation methods")
renderer_for = source[renderer_for_start:renderer_for_end]
if "fn renderer_for(\n        &self," not in renderer_for or "Result<Renderer>" not in renderer_for:
    source = source[:renderer_for_start] + renderer_for_template + "\n" + source[renderer_for_end:]
else:
    for marker in (
        "fn new_renderer(&self, window: Arc<Window>) -> Result<Renderer>",
        "self.renderer.as_ref()",
        "build_renderer(",
    ):
        if marker not in renderer_for:
            raise SystemExit("Existing concrete WGPU renderer recreation is incomplete: " + marker)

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

for path, contents in (
    (backend_template_path, backend_template),
    (backend_path, backend_source),
    (control_path, control_source),
):
    if path.read_text(encoding="utf-8") != contents:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(contents)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

print("Game retains its concrete WGPU renderer; renderer debug controls dispatch through fallible backend capabilities and GLES2 rejects unsupported controls; Loading-to-Game remains fail-closed.")
