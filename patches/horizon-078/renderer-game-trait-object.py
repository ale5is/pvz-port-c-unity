#!/usr/bin/env python3
"""Patch object-safe Game renderer capabilities behind the native GLES2 startup guard."""
import os
import re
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
split_backend_template_path = Path(__file__).resolve().parent / "game/split_backend.rs"
split_backend_path = root / "crates/horizon-client/src/game/split_backend.rs"
control_path = root / "crates/horizon-client/src/game/control.rs"
shader_packs_path = root / "crates/horizon-client/src/game/shader_packs.rs"
native_shaders_path = root / "crates/horizon-client/src/game/native_shaders.rs"
split_path = root / "crates/horizon-client/src/game/split.rs"
split_windows_path = root / "crates/horizon-client/src/game/split/windows.rs"
split_players_path = root / "crates/horizon-client/src/game/split/players.rs"
packs_path = root / "crates/horizon-client/src/game/packs.rs"
if any(not path.is_file() for path in (game_path, template_path, renderer_for_template_path, backend_path, backend_template_path, split_backend_template_path, control_path, shader_packs_path, native_shaders_path, split_path, split_windows_path, split_players_path, packs_path)):
    raise SystemExit("Missing Game source, GLES2 backend source, or backend handoff templates")

source = game_path.read_text(encoding="utf-8")
original_source = source
template = template_path.read_text(encoding="utf-8").rstrip("\n")
renderer_for_template = renderer_for_template_path.read_text(encoding="utf-8").rstrip("\n")
backend_source = backend_path.read_text(encoding="utf-8")
backend_template = backend_template_path.read_text(encoding="utf-8")
control_source = control_path.read_text(encoding="utf-8")
shader_packs_source = shader_packs_path.read_text(encoding="utf-8")
native_shaders_source = native_shaders_path.read_text(encoding="utf-8")
split_source = split_path.read_text(encoding="utf-8")
split_windows_source = split_windows_path.read_text(encoding="utf-8")
split_players_source = split_players_path.read_text(encoding="utf-8")
packs_source = packs_path.read_text(encoding="utf-8")
split_backend_template = split_backend_template_path.read_text(encoding="utf-8")

if split_backend_path.exists():
    existing_split_backend = split_backend_path.read_text(encoding="utf-8")
    if existing_split_backend != split_backend_template and "pub(crate) trait GameSplitBackend" not in existing_split_backend:
        raise SystemExit("Refusing to overwrite an unknown GameSplitBackend module")
if not split_backend_path.exists() or split_backend_path.read_text(encoding="utf-8") != split_backend_template:
    split_backend_path.parent.mkdir(parents=True, exist_ok=True)
    split_backend_path.write_text(split_backend_template, encoding="utf-8")

def replace_region(text, start_marker, end_marker, replacement, label):
    start = text.find(start_marker)
    end = text.find(end_marker, start + len(start_marker)) if start >= 0 else -1
    if start < 0 or end < 0:
        if replacement.strip() in text:
            return text
        raise SystemExit("Could not isolate " + label)
    if text[start:end].rstrip() == replacement.rstrip():
        return text
    return text[:start] + replacement + text[end:]

diagnostics_struct = """/// Optional renderer diagnostics; unavailable WGPU-only values stay None on native backends.
#[derive(Default)]
pub(crate) struct GameRendererDiagnostics {
    gpu: Option<String>,
    vendor: Option<u32>,
    driver: Option<String>,
    device_type: Option<String>,
    backend: Option<String>,
    world_render_size: Option<[u32; 2]>,
    size: Option<[u32; 2]>,
    present_mode: Option<String>,
    drawn_sections: Option<usize>,
    section_draws: Option<usize>,
    section_draw_calls: Option<usize>,
    terrain_pass_draws: Option<[u32; 3]>,
    culled_sections: Option<([usize; 2], f32)>,
    uploaded_bytes: Option<u64>,
    resident_sections: Option<usize>,
    arena_bytes: Option<u64>,
    section_vertex_bytes: Option<u64>,
    gpu_allocated_bytes: Option<u64>,
    gpu_reserved_bytes: Option<u64>,
    lod_quads: Option<u64>,
    lod_levels: Option<Vec<[u64; 2]>>,
    suspended: Option<bool>,
}
"""
diagnostics_struct_marker = "pub(crate) struct GameRendererDiagnostics {"
if diagnostics_struct_marker not in source:
    trait_anchor = "/// Renderer operations owned by the live Game event loop.\n"
    if source.count(trait_anchor) != 1:
        raise SystemExit("Could not locate GameRendererBackend diagnostics insertion point")
    source = source.replace(trait_anchor, diagnostics_struct + "\n" + trait_anchor, 1)
elif source.count(diagnostics_struct_marker) != 1 or "lod_levels: Option<Vec<[u64; 2]>>" not in source:
    raise SystemExit("GameRendererDiagnostics is duplicated or incomplete")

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

# Keep Loading fail-closed until the complete native Frame graph and every
# Game/launcher consumer are implemented. The boxed backend and split adapter
# can be prepared independently, but they do not make the frame path complete.
handoff_guard = """        // Keep Loading recoverable until the complete native Frame pass graph
        // and every Game/launcher consumer are implemented and verified.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
loading_guard = """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
if handoff_guard in finish:
    if finish.count(handoff_guard) != 1:
        raise SystemExit("Loading::finish contains a duplicated native GLES2 startup guard")
elif loading_guard in finish:
    if finish.count(loading_guard) != 1:
        raise SystemExit("Loading::finish contains a duplicated native GLES2 startup guard")
else:
    raise SystemExit("Loading::finish must retain its fail-closed native GLES2 startup guard")

renderer_start = finish.find("        let renderer_at = Instant::now();")
renderer_end_marker = "        log::info!(\n            \"Horizon: world renderer ready after {} ms\","
renderer_end = finish.find(renderer_end_marker, renderer_start)
if renderer_start < 0 or renderer_end < 0:
    raise SystemExit("Could not isolate Loading::finish renderer construction")
existing_renderer = finish[renderer_start:renderer_end]
if "let renderer: Box<dyn GameRendererBackend>" not in existing_renderer or "self.gles2.take()" not in existing_renderer:
    finish = finish[:renderer_start] + template + "\n" + finish[renderer_end:]
else:
    # Idempotence: preserve the complete polymorphic WGPU/GLES2 handoff.
    for marker in ("let renderer: Box<dyn GameRendererBackend>", "self.gles2.take()"):
        if marker not in existing_renderer:
            raise SystemExit("Existing polymorphic WGPU/GLES2 handoff is incomplete: " + marker)

# The live Game must recreate whichever backend it already owns. WGPU keeps
# its background context; GLES2 creates a new EGL Runtime on the event thread.
trait_start = source.find("trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not isolate GameRendererBackend trait")
trait = source[trait_start:trait_end]
diagnostics_signature = "    fn diagnostics(&self) -> GameRendererDiagnostics;\n"
if diagnostics_signature not in trait:
    anchor = "    fn screen_size(&self) -> [u32; 2];\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate backend screen-size capability for diagnostics")
    trait = trait.replace(anchor, anchor + diagnostics_signature, 1)
    source = source[:trait_start] + trait + source[trait_end:]
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    trait = source[trait_start:trait_end]
elif trait.count(diagnostics_signature) != 1:
    raise SystemExit("GameRendererBackend diagnostics capability is duplicated")
shader_pack_signature = "    fn shader_packs_supported(&self) -> bool;\n"
if shader_pack_signature not in trait:
    anchor = diagnostics_signature
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate diagnostics capability for shader-pack support insertion")
    trait = trait.replace(anchor, anchor + shader_pack_signature, 1)
    source = source[:trait_start] + trait + source[trait_end:]
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    trait = source[trait_start:trait_end]
elif trait.count(shader_pack_signature) != 1:
    raise SystemExit("GameRendererBackend shader-pack capability is duplicated")
shader_pack_aliases = """pub(crate) type BuiltShaderPack = Box<dyn std::any::Any + Send>;
pub(crate) type ShaderPackBuilder = Box<
    dyn FnOnce(horizon_shaders::Post, Vec<i32>) -> BuiltShaderPack + Send,
>;
pub(crate) type NativeShaderPack = (
    horizon_shader_api::Report,
    Vec<(String, f64)>,
    Vec<(u32, u32)>,
    Vec<(u32, u32)>,
    horizon_client::gfx::block_light::LightTable,
);

"""
if "pub(crate) type ShaderPackBuilder =" not in source:
    trait_anchor = "/// Renderer operations owned by the live Game event loop.\n"
    if source.count(trait_anchor) != 1:
        raise SystemExit("Could not locate GameRendererBackend alias insertion point")
    source = source.replace(trait_anchor, shader_pack_aliases + trait_anchor, 1)
elif not all(marker in source for marker in (
    "pub(crate) type BuiltShaderPack = Box<dyn std::any::Any + Send>;",
    "pub(crate) type NativeShaderPack = (",
)):
    raise SystemExit("GameRendererBackend shader-pack aliases are incomplete")
elif any(source.count(marker) != 1 for marker in (
    "pub(crate) type BuiltShaderPack =",
    "pub(crate) type ShaderPackBuilder =",
    "pub(crate) type NativeShaderPack =",
)):
    raise SystemExit("GameRendererBackend shader-pack aliases are duplicated")
trait_start = source.find("trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
trait = source[trait_start:trait_end]
shader_pack_methods = """    /// CPU inputs allocated by a backend that supports Horizon shader packs.
    fn pack_inputs(&mut self) -> Option<horizon_shaders::GameInputs> { None }
    /// Device-specific macros available to the shader-pack compiler.
    fn define_pack_macros(&self, _macros: &mut horizon_shaders::Macros) {}
    /// Dimension whose folder shader pack is currently installed.
    fn shader_pack_dimension(&self) -> Option<i32> { None }
    /// Install or clear a translated `shaders/` pack on this backend.
    fn set_shader_pack(
        &mut self,
        _dimension: i32,
        _post: Option<horizon_shaders::Post>,
        _block_ids: &[i32],
    ) -> Option<(Vec<String>, Vec<String>)> { None }
    /// Build WGPU shader pipelines away from the Android event thread.
    fn shader_pack_builder(&self) -> Option<ShaderPackBuilder> { None }
    /// Install the type-erased result returned by `shader_pack_builder`.
    fn install_built_shader_pack(
        &mut self,
        _dimension: i32,
        _built: BuiltShaderPack,
    ) -> Option<(Vec<String>, Vec<String>)> { None }
    fn has_active_shader_pack(&self) -> bool { false }
    fn drop_shader_packs(&mut self) {}
    /// Install one of Horizon's own validated native shader packs.
    fn set_native_shader_pack(
        &mut self,
        _pack: Option<NativeShaderPack>,
    ) -> std::result::Result<Vec<String>, String> {
        Err("Native GLES2 does not support WGPU shader packs".to_owned())
    }
"""
trait_has_shader_methods = [
    f"fn {name}(" in trait for name in (
        "pack_inputs", "define_pack_macros", "shader_pack_dimension",
        "set_shader_pack", "shader_pack_builder", "install_built_shader_pack",
        "has_active_shader_pack", "drop_shader_packs", "set_native_shader_pack",
    )
]
if not any(trait_has_shader_methods):
    anchor = shader_pack_signature
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate shader-pack capability for backend operation insertion")
    trait = trait.replace(anchor, anchor + shader_pack_methods, 1)
    source = source[:trait_start] + trait + source[trait_end:]
elif not all(trait_has_shader_methods):
    raise SystemExit("GameRendererBackend has a partial shader-pack operation set")
else:
    if any(trait.count(f"fn {name}(") != 1 for name in (
        "pack_inputs", "define_pack_macros", "shader_pack_dimension",
        "set_shader_pack", "shader_pack_builder", "install_built_shader_pack",
        "has_active_shader_pack", "drop_shader_packs", "set_native_shader_pack",
    )):
        raise SystemExit("GameRendererBackend shader-pack operations are duplicated")
trait_method = """    fn recreate(
        &mut self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
        api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>>;
"""
trait_recreate_pattern = re.compile(
    r"    fn recreate\(\n"
    r"        &(?:mut )?self,\n"
    r"        window: Arc<Window>,\n"
    r"        offscreen: bool,\n"
    r"        pack: &PackResources,\n"
    r"        gui: &UiResources,\n"
    r"        (?:prepared: Option<[^,\n]+>,\n        )?"
    r"api: horizon_client::graphics::GraphicsApi,\n"
    r"    \) -> Result<Box<dyn GameRendererBackend>>;"
)
trait_recreate_matches = list(trait_recreate_pattern.finditer(trait))
if len(trait_recreate_matches) == 0:
    anchor = "    fn screen_size(&self) -> [u32; 2];\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate GameRendererBackend screen-size capability for recreation insertion")
    trait = trait.replace(anchor, anchor + "\n" + trait_method, 1)
elif len(trait_recreate_matches) == 1:
    trait = trait_recreate_pattern.sub(trait_method.rstrip(), trait, count=1)
else:
    raise SystemExit("GameRendererBackend declares multiple recreation methods")
if trait.count("fn recreate(") != 1:
    raise SystemExit("GameRendererBackend recreation must be installed exactly once")
source = source[:trait_start] + trait + source[trait_end:]
trait_start = source.find("trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not re-isolate GameRendererBackend after migrating recreation")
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
        &mut self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
        api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>> {
        #[cfg(target_os = "android")]
        if api == horizon_client::graphics::GraphicsApi::OpenGl {
            return Err("Android GLES2 Game recreation remains disabled until the complete native Frame graph is implemented".into());
        }
        Ok(Box::new(build_renderer(
            window, offscreen, pack, gui, Some(self), prepared, api,
        )?))
    }

"""
wgpu_recreate_pattern = re.compile(
    r"    fn recreate\(\n"
    r"        &(?:mut )?self,\n"
    r"        window: Arc<Window>,\n"
    r"        offscreen: bool,\n"
    r"        pack: &PackResources,\n"
    r"        gui: &UiResources,\n"
    r"        (?:prepared: Option<[^,\n]+>,\n        )?"
    r"api: horizon_client::graphics::GraphicsApi,\n"
    r"    \) -> Result<Box<dyn GameRendererBackend>> \{"
)
wgpu_recreate_matches = list(wgpu_recreate_pattern.finditer(wgpu_impl))
if len(wgpu_recreate_matches) > 1:
    raise SystemExit("WGPU renderer declares multiple recreation methods")
if len(wgpu_recreate_matches) == 1:
    old_recreate_start = wgpu_recreate_matches[0].start()
    brace_start = wgpu_recreate_matches[0].end() - 1
    depth = 0
    old_recreate_end = -1
    for index in range(brace_start, len(wgpu_impl)):
        if wgpu_impl[index] == "{":
            depth += 1
        elif wgpu_impl[index] == "}":
            depth -= 1
            if depth == 0:
                old_recreate_end = index + 1
                break
    if brace_start < 0 or old_recreate_end < 0:
        raise SystemExit("Could not find the end of the existing WGPU recreation method")
    wgpu_impl = wgpu_impl[:old_recreate_start] + wgpu_recreate.rstrip() + wgpu_impl[old_recreate_end:]
else:
    anchor = """    fn screen_size(&self) -> [u32; 2] {
        Renderer::screen_size(self)
    }
"""
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU screen-size capability for recreation insertion")
    wgpu_impl = wgpu_impl.replace(anchor, anchor + "\n" + wgpu_recreate, 1)
source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
wgpu_impl = source[wgpu_start:source.find("\n}\n", wgpu_start)]
if ("Some(self)," not in wgpu_impl
        or "prepared, api" not in wgpu_impl
        or "Android GLES2 Game recreation remains disabled until the complete native Frame graph is implemented" not in wgpu_impl
        or wgpu_impl.count("fn recreate(") != 1):
    raise SystemExit("WGPU recreation must preserve its previous background context and remain fail-closed for GLES2")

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

wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_diagnostics = """    fn diagnostics(&self) -> GameRendererDiagnostics {
        let [arena_bytes, section_vertex_bytes] = self.section_vertex_bytes();
        let memory = self.device.generate_allocator_report();
        GameRendererDiagnostics {
            gpu: Some(self.info.name.clone()),
            vendor: Some(self.info.vendor),
            driver: Some(format!("{} {}", self.info.driver, self.info.driver_info).trim().to_owned()),
            device_type: Some(match self.info.device_type {
                wgpu::DeviceType::IntegratedGpu => "integrated",
                wgpu::DeviceType::DiscreteGpu => "discrete",
                wgpu::DeviceType::VirtualGpu => "virtual",
                wgpu::DeviceType::Cpu => "cpu",
                wgpu::DeviceType::Other => "other",
            }.to_owned()),
            backend: Some(format!("{:?}", self.info.backend)),
            world_render_size: Some(self.world_render_size()),
            size: Some(Renderer::screen_size(self)),
            present_mode: Some(format!("{:?}", self.config.present_mode)),
            drawn_sections: Some(self.drawn_sections),
            section_draws: Some(self.section_draws),
            section_draw_calls: Some(self.section_draw_calls),
            terrain_pass_draws: self.terrain_pass_draws,
            culled_sections: self.culled_sections(),
            uploaded_bytes: Some(self.uploaded_bytes),
            resident_sections: Some(self.resident_sections()),
            arena_bytes: Some(arena_bytes),
            section_vertex_bytes: Some(section_vertex_bytes),
            gpu_allocated_bytes: memory.as_ref().map(|m| m.total_allocated_bytes),
            gpu_reserved_bytes: memory.as_ref().map(|m| m.total_reserved_bytes),
            lod_quads: Some(self.lod_quads()),
            lod_levels: Some(self.lod_levels()),
            suspended: Some(self.suspended),
        }
    }

"""
if "fn diagnostics(&self) -> GameRendererDiagnostics" not in wgpu_impl:
    anchor = "    fn recreate(\n        &mut self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for diagnostics insertion")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_diagnostics + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif wgpu_impl.count("fn diagnostics(&self) -> GameRendererDiagnostics") != 1:
    raise SystemExit("WGPU GameRendererBackend diagnostics method is duplicated")
wgpu_shader_pack_capability = """    fn shader_packs_supported(&self) -> bool {
        true
    }

"""
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
if "fn shader_packs_supported(&self) -> bool" not in wgpu_impl:
    anchor = "    fn recreate(\n        &mut self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for shader-pack capability")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_shader_pack_capability + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif wgpu_impl.count("fn shader_packs_supported(&self) -> bool") != 1:
    raise SystemExit("WGPU shader-pack capability is duplicated")
wgpu_shader_pack_methods = """    fn pack_inputs(&mut self) -> Option<horizon_shaders::GameInputs> {
        Some(Renderer::pack_inputs(self))
    }
    fn define_pack_macros(&self, macros: &mut horizon_shaders::Macros) {
        Renderer::define_pack_macros(self, macros);
    }
    fn shader_pack_dimension(&self) -> Option<i32> {
        Renderer::shader_pack_dimension(self)
    }
    fn set_shader_pack(
        &mut self,
        dimension: i32,
        post: Option<horizon_shaders::Post>,
        block_ids: &[i32],
    ) -> Option<(Vec<String>, Vec<String>)> {
        Renderer::set_shader_pack(self, dimension, post, block_ids)
    }
    fn shader_pack_builder(&self) -> Option<ShaderPackBuilder> {
        let context = Renderer::shader_pack_build_context(self);
        Some(Box::new(move |post, block_ids| {
            Box::new(context.build(post, &block_ids))
        }))
    }
    fn install_built_shader_pack(
        &mut self,
        dimension: i32,
        built: BuiltShaderPack,
    ) -> Option<(Vec<String>, Vec<String>)> {
        let built = built.downcast::<horizon_client::gfx::PackPost>().ok()?;
        Renderer::install_built_shader_pack(self, dimension, Some(*built))
    }
    fn has_active_shader_pack(&self) -> bool {
        Renderer::has_active_shader_pack(self)
    }
    fn drop_shader_packs(&mut self) {
        Renderer::drop_shader_packs(self);
    }
    fn set_native_shader_pack(
        &mut self,
        pack: Option<NativeShaderPack>,
    ) -> std::result::Result<Vec<String>, String> {
        Renderer::set_native_shader_pack(self, pack)
    }

"""
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_shader_method_names = (
    "pack_inputs", "define_pack_macros", "shader_pack_dimension", "set_shader_pack",
    "shader_pack_builder", "install_built_shader_pack", "has_active_shader_pack",
    "drop_shader_packs", "set_native_shader_pack",
)
wgpu_has_shader_methods = [f"fn {name}(" in wgpu_impl for name in wgpu_shader_method_names]
if not any(wgpu_has_shader_methods):
    anchor = wgpu_shader_pack_capability
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU shader-pack capability for forwarding insertion")
    wgpu_impl = wgpu_impl.replace(anchor, anchor + wgpu_shader_pack_methods, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif not all(wgpu_has_shader_methods):
    raise SystemExit("WGPU GameRendererBackend has a partial shader-pack forwarding set")
else:
    if any(wgpu_impl.count(f"fn {name}(") != 1 for name in wgpu_shader_method_names):
        raise SystemExit("WGPU GameRendererBackend shader-pack forwarding is duplicated")

native_recreate = """    fn recreate(
        &mut self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
        api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>> {
        let generation = self.runtime.window_generation();
        self.runtime.suspend(generation).map_err(std::io::Error::other)?;
        if !offscreen && api == horizon_client::graphics::GraphicsApi::OpenGl {
            let replacement = (|| {
                let runtime = super::gles2_egl::Runtime::new(&window)
                    .map_err(std::io::Error::other)?;
                let mut renderer = Gles2GameBackend::new(runtime, window.clone());
                GameRendererBackend::set_world_assets(&mut renderer, pack, None)?;
                GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
                Ok::<_, Box<dyn std::error::Error>>(Box::new(renderer) as Box<dyn GameRendererBackend>)
            })();
            return match replacement {
                Ok(renderer) => Ok(renderer),
                Err(error) => {
                    let restore = self.runtime.resume(generation, &self.window);
                    Err(match restore {
                        Ok(_) => {
                            GameRendererBackend::configure_hud(self, &gui.atlas);
                            error
                        }
                        Err(restore) => format!("{error}; previous GLES2 Runtime restoration failed: {restore}").into(),
                    })
                }
            };
        }
        match build_renderer(window, offscreen, pack, gui, None, prepared, api) {
            Ok(renderer) => Ok(Box::new(renderer)),
            Err(error) => {
                let restore = self.runtime.resume(generation, &self.window);
                Err(match restore {
                    Ok(_) => {
                        GameRendererBackend::configure_hud(self, &gui.atlas);
                        error
                    }
                    Err(restore) => format!("{error}; previous GLES2 Runtime restoration failed: {restore}").into(),
                })
            }
        }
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
    if "fn recreate(\n        &mut self,\n        window: Arc<Window>," not in impl_text:
        anchor = """    fn screen_size(&self) -> [u32; 2] {
        let size = self.window.inner_size();
        [size.width.max(1), size.height.max(1)]
    }
"""
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate GLES2 screen-size adapter in " + label)
        impl_text = impl_text.replace(anchor, anchor + "\n" + native_recreate, 1)
    native_diagnostics = """    fn diagnostics(&self) -> GameRendererDiagnostics {
        let info = horizon_render_api::RenderBackend::backend_info(self);
        let metrics = horizon_render_api::RenderBackend::metrics(self);
        GameRendererDiagnostics {
            gpu: Some(info.name),
            backend: Some(info.backend_name),
            size: Some([metrics.width, metrics.height]),
            drawn_sections: metrics.drawn_sections,
            suspended: Some(metrics.suspended),
            ..GameRendererDiagnostics::default()
        }
    }

"""
    if "fn diagnostics(&self) -> GameRendererDiagnostics" not in impl_text:
        anchor = "    fn recreate(\n        &mut self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate GLES2 recreation adapter for diagnostics insertion in " + label)
        impl_text = impl_text.replace(anchor, native_diagnostics + anchor, 1)
    elif impl_text.count("fn diagnostics(&self) -> GameRendererDiagnostics") != 1:
        raise SystemExit(label + " diagnostics method is duplicated")
    native_shader_pack_capability = """    fn shader_packs_supported(&self) -> bool {
        false
    }

"""
    if "fn shader_packs_supported(&self) -> bool" not in impl_text:
        anchor = "    fn recreate(\n        &mut self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate GLES2 recreation adapter for shader-pack capability in " + label)
        impl_text = impl_text.replace(anchor, native_shader_pack_capability + anchor, 1)
    elif impl_text.count("fn shader_packs_supported(&self) -> bool") != 1:
        raise SystemExit(label + " shader-pack capability is duplicated")
    current = current[:impl_start] + impl_text + current[impl_end:]
    if label == "GLES2 backend template":
        backend_template = current
    else:
        backend_source = current

# Shader packs remain a WGPU-only capability. Preflight before pack loading or
# GPU work, and clear stale CPU pack metadata if the active backend changes.
shader_inputs_start = shader_packs_source.find("pub(super) fn shader_pack_inputs(")
shader_inputs_end = shader_packs_source.find("\n    }", shader_inputs_start)
if shader_inputs_start < 0 or shader_inputs_end < 0:
    raise SystemExit("Could not isolate shader_pack_inputs for backend capability gating")
shader_inputs = shader_packs_source[shader_inputs_start:shader_inputs_end]
if "if !picked.is_empty()" not in shader_inputs:
    picked_start = shader_inputs.find("        static DEV_PACK: std::sync::OnceLock<Option<String>> = std::sync::OnceLock::new();")
    picked_end = shader_inputs.find("        if self.native_shaders.picked != picked {", picked_start)
    if picked_start < 0 or picked_end < 0:
        raise SystemExit("Could not isolate active shader-pack selection before the WGPU preflight")
    picked_block = shader_inputs[picked_start:picked_end]
    shader_inputs = shader_inputs[:picked_start] + shader_inputs[picked_end:]
    anchor = "        // A `shaders/` pack lights the faces itself unless `oldLighting=true`: sections mesh\n"
    if shader_inputs.count(anchor) != 1:
        raise SystemExit("Could not locate shader-pack lighting state after extracting the picked pack")
    shader_inputs = shader_inputs.replace(
        anchor,
        picked_block + "        if !picked.is_empty()\n            && !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer))\n        {\n            self.pack_ids = None;\n            clear_pending_shader_job();\n            if self.streaming.shader_pack_lighting {\n                self.streaming.shader_pack_lighting = false;\n                self.all_sections_changed();\n            }\n            return PackInputs::default();\n        }\n\n" + anchor,
        1,
    )
if "if !picked.is_empty()" not in shader_inputs or shader_inputs.index("if !picked.is_empty()") > shader_inputs.index("let pack_lighting"):
    raise SystemExit("Unsupported shader-pack preflight must precede all frame lighting/pick mutations")
unsupported_start = shader_inputs.index("if !picked.is_empty()")
unsupported_end = shader_inputs.index("return PackInputs::default();", unsupported_start)
unsupported_guard = shader_inputs[unsupported_start:unsupported_end]
if not all(marker in unsupported_guard for marker in (
    "self.pack_ids = None;", "clear_pending_shader_job();",
    "self.streaming.shader_pack_lighting = false;", "self.all_sections_changed();",
)):
    raise SystemExit("Unsupported shader-pack preflight must clear stale CPU pack metadata and lighting")
shader_inputs = shader_inputs.replace(
    "            if let Some(renderer) = &mut self.renderer {\n                renderer.drop_shader_packs();\n            }",
    "            if let Some(renderer) = &mut self.renderer {\n                if super::GameRendererBackend::shader_packs_supported(renderer) {\n                    renderer.drop_shader_packs();\n                }\n            }",
    1,
)
if not any(marker in shader_inputs for marker in (
    "if super::GameRendererBackend::shader_packs_supported(renderer) {\n                    renderer.drop_shader_packs();",
    "if super::GameRendererBackend::shader_packs_supported(renderer) {\n                    super::GameRendererBackend::drop_shader_packs(renderer);",
)):
    raise SystemExit("Picked-pack changes must clear WGPU state only when the backend supports shader packs")
shader_packs_source = shader_packs_source[:shader_inputs_start] + shader_inputs + shader_packs_source[shader_inputs_end:]

prepared_start = shader_packs_source.find("    fn apply_prepared_shader_pack(")
prepared_end = shader_packs_source.find("\n    }", prepared_start)
if prepared_start < 0 or prepared_end < 0:
    raise SystemExit("Could not isolate prepared shader-pack installation")
prepared = shader_packs_source[prepared_start:prepared_end]
prepared_guard = """        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            self.pack_ids = None;
            return;
        }
"""
if "shader_packs_supported" not in prepared:
    open_brace = prepared.find(") {\n")
    if open_brace < 0:
        raise SystemExit("Could not locate prepared shader-pack function body")
    prepared = prepared[:open_brace + len(") {\n")] + prepared_guard + prepared[open_brace + len(") {\n"):]
elif prepared.count("shader_packs_supported") not in (1, 2) or prepared.index("shader_packs_supported") > prepared.index("block_id_table("):
    raise SystemExit("Prepared shader-pack capability guard is duplicated or occurs after WGPU preparation")
shader_packs_source = shader_packs_source[:prepared_start] + prepared + shader_packs_source[prepared_end:]

# The ordinary shader-options UI may still read/write user preferences, but it
# must not ask GLES2 for WGPU macros or mutate WGPU pack resources.
for function_name, old_call, guarded_call in (
    (
        "open_shader_options",
        """        if let Some(renderer) = &self.renderer {
            renderer.define_pack_macros(&mut macros);
        }""",
        """        if let Some(renderer) = &self.renderer {
            if super::GameRendererBackend::shader_packs_supported(renderer) {
                renderer.define_pack_macros(&mut macros);
            }
        }""",
    ),
    (
        "save_shader_options",
        """        if let Some(renderer) = &mut self.renderer {
            renderer.drop_shader_packs();
        }""",
        """        if let Some(renderer) = &mut self.renderer {
            if super::GameRendererBackend::shader_packs_supported(renderer) {
                renderer.drop_shader_packs();
            }
        }""",
    ),
    (
        "shader_pack_failed",
        """        if let Some(renderer) = &mut self.renderer {
            // Marks this dimension as loaded, without a pack, so it is not tried again.
            renderer.set_shader_pack(dimension, None, &[]);
        }""",
        """        if let Some(renderer) = &mut self.renderer {
            if super::GameRendererBackend::shader_packs_supported(renderer) {
                // Marks this dimension as loaded, without a pack, so it is not tried again.
                renderer.set_shader_pack(dimension, None, &[]);
            }
        }""",
    ),
):
    function_start = shader_packs_source.find("fn " + function_name + "(")
    function_end = shader_packs_source.find("\n    }", function_start)
    if function_start < 0 or function_end < 0:
        raise SystemExit("Could not isolate " + function_name + " shader-pack callsite")
    function = shader_packs_source[function_start:function_end]
    if old_call in function:
        function = function.replace(old_call, guarded_call, 1)
    elif guarded_call not in function and guarded_call.replace(
        "renderer.define_pack_macros(&mut macros)",
        "super::GameRendererBackend::define_pack_macros(renderer, &mut macros)",
    ).replace(
        "renderer.drop_shader_packs()",
        "super::GameRendererBackend::drop_shader_packs(renderer)",
    ).replace(
        "renderer.set_shader_pack(dimension, None, &[])",
        "super::GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])",
    ) not in function:
        raise SystemExit(function_name + " shader-pack call is not capability-gated")
    shader_packs_source = shader_packs_source[:function_start] + function + shader_packs_source[function_end:]

native_tick_start = native_shaders_source.find("pub(super) fn tick_native_shader_pack(")
native_tick_end = native_shaders_source.find("\n    }", native_tick_start)
if native_tick_start < 0 or native_tick_end < 0:
    raise SystemExit("Could not isolate native shader-pack polling")
native_tick = native_shaders_source[native_tick_start:native_tick_end]
native_guard = """        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            return;
        }
"""
if "shader_packs_supported" not in native_tick:
    anchor = "pub(super) fn tick_native_shader_pack(&mut self, path: &Path) {\n"
    if native_tick.count(anchor) != 1:
        raise SystemExit("Could not locate native shader-pack poll guard insertion point")
    native_tick = native_tick.replace(anchor, anchor + native_guard, 1)
elif native_tick.count("shader_packs_supported") != 1:
    raise SystemExit("Native shader-pack capability guard is duplicated")
if native_tick.index("shader_packs_supported") > native_tick.index("let now = Instant::now()"):
    raise SystemExit("Native shader-pack capability guard must precede fingerprint and polling state")
native_shaders_source = native_shaders_source[:native_tick_start] + native_tick + native_shaders_source[native_tick_end:]

# Shader-pack compilation and installation must dispatch through the same
# object-safe contract as the rest of Game. The GPU builder is captured before
# leaving the event thread, then consumes only owned CPU inputs on its worker.
shader_call_migrations = (
    (
        "renderer.set_shader_pack(dimension, Some(prepared.post), &table)",
        "super::GameRendererBackend::set_shader_pack(renderer, dimension, Some(prepared.post), &table)",
        1,
    ),
    (
        "renderer.set_shader_pack(dimension, None, &[])",
        "super::GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])",
        2,
    ),
    (
        "renderer.has_active_shader_pack()",
        "super::GameRendererBackend::has_active_shader_pack(renderer)",
        2,
    ),
    (
        "renderer.drop_shader_packs()",
        "super::GameRendererBackend::drop_shader_packs(renderer)",
        2,
    ),
    (
        "r.shader_pack_dimension()",
        "super::GameRendererBackend::shader_pack_dimension(r)",
        1,
    ),
    (
        "renderer.define_pack_macros(&mut macros)",
        "super::GameRendererBackend::define_pack_macros(renderer, &mut macros)",
        3,
    ),
    (
        "renderer.pack_inputs()",
        "super::GameRendererBackend::pack_inputs(renderer).expect(\"shader-pack-capable backend must provide shader inputs\")",
        2,
    ),
)
shader_call_formatted_variants = {
    "renderer.set_shader_pack(dimension, Some(prepared.post), &table)": (
        """super::GameRendererBackend::set_shader_pack(
                        renderer,
                        dimension,
                        Some(prepared.post),
                        &table,
                    )""",
    ),
    "renderer.pack_inputs()": (
        """super::GameRendererBackend::pack_inputs(renderer)
                            .expect("shader-pack-capable backend must provide shader inputs")""",
    ),
}
for old, new, expected_count in shader_call_migrations:
    old_count = shader_packs_source.count(old)
    new_count = shader_packs_source.count(new)
    formatted_count = sum(
        shader_packs_source.count(variant)
        for variant in shader_call_formatted_variants.get(old, ())
    )
    if old_count:
        if old_count != expected_count or new_count or formatted_count:
            raise SystemExit("Shader-pack callsite migration is ambiguous: " + old)
        shader_packs_source = shader_packs_source.replace(old, new)
    elif new_count + formatted_count != expected_count:
        raise SystemExit("Shader-pack backend dispatch is incomplete: " + new)

old_builder = "let ctx = renderer.shader_pack_build_context();"
new_builder = """let build_shader_pack = super::GameRendererBackend::shader_pack_builder(renderer)
                                    .expect("shader-pack-capable backend must provide a pipeline builder");"""
if old_builder in shader_packs_source:
    if shader_packs_source.count(old_builder) != 1 or "let build_shader_pack = super::GameRendererBackend::shader_pack_builder(renderer)" in shader_packs_source:
        raise SystemExit("Shader-pack builder capture is ambiguous")
    shader_packs_source = shader_packs_source.replace(old_builder, new_builder, 1)
elif shader_packs_source.count("let build_shader_pack = super::GameRendererBackend::shader_pack_builder(renderer)") != 1:
    raise SystemExit("Shader-pack worker must capture one object-safe backend builder")
old_build = "let built = ctx.build(prepared.post, &table);"
new_build = "let built = build_shader_pack(prepared.post, table);"
if old_build in shader_packs_source:
    if shader_packs_source.count(old_build) != 1:
        raise SystemExit("Shader-pack worker build call is ambiguous")
    shader_packs_source = shader_packs_source.replace(old_build, new_build, 1)
elif shader_packs_source.count(new_build) != 1:
    raise SystemExit("Shader-pack worker does not invoke its captured backend builder")
old_install = """renderer
                                    .install_built_shader_pack(dimension, Some(built_pack.built))"""
new_install = """super::GameRendererBackend::install_built_shader_pack(
                                    renderer, dimension, built_pack.built,
                                )"""
if old_install in shader_packs_source:
    if shader_packs_source.count(old_install) != 1:
        raise SystemExit("Built shader-pack installation call is ambiguous")
    shader_packs_source = shader_packs_source.replace(old_install, new_install, 1)
elif shader_packs_source.count("super::GameRendererBackend::install_built_shader_pack(") != 1:
    raise SystemExit("Built shader-pack installation is not dispatched through GameRendererBackend")

if "built: horizon_client::gfx::PackPost," in shader_packs_source:
    shader_packs_source = shader_packs_source.replace(
        "built: horizon_client::gfx::PackPost,",
        "built: super::BuiltShaderPack,",
        1,
    )
elif "built: super::BuiltShaderPack," not in shader_packs_source:
    raise SystemExit("BuiltShaderPack worker result must erase the WGPU PackPost type")

old_native_install = """renderer
                .set_native_shader_pack(Some((report, constants, tags, materials, lights)))"""
new_native_install = """super::GameRendererBackend::set_native_shader_pack(
                renderer, Some((report, constants, tags, materials, lights)),
            )"""
if old_native_install in native_shaders_source:
    if native_shaders_source.count(old_native_install) != 1:
        raise SystemExit("Native shader-pack installation call is ambiguous")
    native_shaders_source = native_shaders_source.replace(old_native_install, new_native_install, 1)
elif native_shaders_source.count("super::GameRendererBackend::set_native_shader_pack(") != 1:
    raise SystemExit("Native shader-pack installation is not dispatched through GameRendererBackend")

# Keep the newly generated Rust callsites rustfmt-shaped without reformatting
# unrelated files in the vendored source snapshot.
shader_format_migrations = (
    (
        """if let Some((programs, notes)) =
                        super::GameRendererBackend::set_shader_pack(renderer, dimension, Some(prepared.post), &table)
                    {""",
        """if let Some((programs, notes)) = super::GameRendererBackend::set_shader_pack(
                        renderer,
                        dimension,
                        Some(prepared.post),
                        &table,
                    ) {""",
        "prepared shader-pack installation formatting",
    ),
    (
        """} else if self
            .renderer
            .as_ref()
            .is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))
        {""",
        """} else if self.renderer.as_ref().is_some_and(|r| {
            super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension)
        }) {""",
        "shader-pack dimension query formatting",
    ),
    (
        """let inputs = super::GameRendererBackend::pack_inputs(renderer).expect("shader-pack-capable backend must provide shader inputs");""",
        """let inputs = super::GameRendererBackend::pack_inputs(renderer)
                            .expect("shader-pack-capable backend must provide shader inputs");""",
        "Android shader-pack input formatting",
    ),
    (
        """(macros, super::GameRendererBackend::pack_inputs(renderer).expect("shader-pack-capable backend must provide shader inputs"))""",
        """(
                        macros,
                        super::GameRendererBackend::pack_inputs(renderer)
                            .expect("shader-pack-capable backend must provide shader inputs"),
                    )""",
        "desktop shader-pack input formatting",
    ),
    (
        """if let Some((programs, notes)) = super::GameRendererBackend::install_built_shader_pack(
                                    renderer, dimension, built_pack.built,
                                )
                                {""",
        """if let Some((programs, notes)) =
                                    super::GameRendererBackend::install_built_shader_pack(
                                        renderer,
                                        dimension,
                                        built_pack.built,
                                    )
                                {""",
        "built shader-pack installation formatting",
    ),
)
for old, new, label in shader_format_migrations:
    if old in shader_packs_source:
        if shader_packs_source.count(old) != 1:
            raise SystemExit(label + " is ambiguous")
        shader_packs_source = shader_packs_source.replace(old, new, 1)
    elif new not in shader_packs_source:
        raise SystemExit(label + " is missing")

for label, text, stale in (
    ("shader_packs.rs", shader_packs_source, (
        "renderer.set_shader_pack(", "renderer.has_active_shader_pack(",
        "renderer.drop_shader_packs(", "renderer.shader_pack_dimension(",
        "renderer.define_pack_macros(", "renderer.pack_inputs(",
        "renderer.shader_pack_build_context(", "renderer.install_built_shader_pack(",
        "ctx.build(prepared.post, &table)",
    )),
    ("native_shaders.rs", native_shaders_source, ("renderer.set_native_shader_pack(",)),
):
    for call in stale:
        if call in text:
            raise SystemExit(label + " retains concrete WGPU shader operation: " + call)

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

# Keep the control socket's existing WGPU diagnostics while making unavailable
# native-backend values explicit nulls instead of reading concrete WGPU fields.
renderer_start = control_source.find("        let renderer = self.renderer.as_ref().map(|r| {")
renderer_end = control_source.find("\n        // The keyboard as the OS reports it", renderer_start)
renderer_diagnostics = """        let renderer_diagnostics = self.renderer.as_ref().map(|r| super::GameRendererBackend::diagnostics(r));
        let renderer = renderer_diagnostics.as_ref().map(|d| {
            json!({
                "gpu": d.gpu.as_deref(),
                "vendor": d.vendor.map(vendor_name),
                "driver": d.driver.as_deref(),
                "device_type": d.device_type.as_deref(),
                "backend": d.backend.as_deref(),
                "world_render_size": d.world_render_size,
                "size": d.size,
                "present_mode": d.present_mode.as_deref(),
                "drawn_sections": d.drawn_sections,
                "section_draws": d.section_draws,
                "section_draw_calls": d.section_draw_calls,
                "terrain_pass_draws": d.terrain_pass_draws,
                "culled_sections": d.culled_sections,
                "uploaded_bytes": d.uploaded_bytes,
                "resident_sections": d.resident_sections,
                "arena_bytes": d.arena_bytes,
                "section_vertex_bytes": d.section_vertex_bytes,
                "gpu_allocated_bytes": d.gpu_allocated_bytes,
                "gpu_reserved_bytes": d.gpu_reserved_bytes,
            })
        });"""
if "let renderer_diagnostics = self.renderer.as_ref().map(|r| super::GameRendererBackend::diagnostics(r));" not in control_source:
    if renderer_start < 0 or renderer_end < 0:
        raise SystemExit("Could not isolate concrete control-status renderer diagnostics")
    control_source = control_source[:renderer_start] + renderer_diagnostics + control_source[renderer_end:]
old_lod_diagnostics = '''            "resident_quads": self.renderer.as_ref().map_or(0, |r| r.lod_quads()),
            "levels": self.renderer.as_ref().map_or_else(Vec::new, |r| r.lod_levels()),'''
new_lod_diagnostics = '''            "resident_quads": renderer_diagnostics.as_ref().map_or(Some(0), |d| d.lod_quads),
            "levels": renderer_diagnostics.as_ref().map_or(Some(Vec::new()), |d| d.lod_levels.clone()),'''
if old_lod_diagnostics in control_source:
    control_source = control_source.replace(old_lod_diagnostics, new_lod_diagnostics, 1)
elif new_lod_diagnostics not in control_source:
    raise SystemExit("Control status LOD diagnostics are neither concrete nor backend-neutral")
status_start = control_source.find("    fn control_status(&self) -> Value {")
status_end = control_source.find("\n    fn ", status_start + 1)
if status_start < 0 or status_end < 0:
    raise SystemExit("Could not isolate backend-neutral control status")
status = control_source[status_start:status_end]
if "GameRendererBackend::diagnostics(r)" not in status or any(
    marker in status for marker in (
        "r.device.", "r.info.", "r.config.", "r.drawn_sections", "r.section_draws",
        "r.section_draw_calls", "r.terrain_pass_draws", "r.uploaded_bytes",
        "r.lod_quads()", "r.lod_levels()",
    )
):
    raise SystemExit("Control status still reads concrete WGPU renderer diagnostics")

# The terrain stream already has backend-neutral upload/revision capabilities.
# Route the two Game callsites through that contract instead of inherent WGPU
# methods so the native backend owns the same section lifecycle.
for old, new, label in (
    (
        "renderer.upload_section(key, mesh, eye_in_section)",
        "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)",
        "section mesh upload",
    ),
    (
        "renderer.section_lod_revision()",
        "GameRendererBackend::section_lod_revision(renderer)",
        "section LOD revision",
    ),
):
    if old in source:
        if source.count(old) != 1:
            raise SystemExit("Game " + label + " callsite is ambiguous")
        source = source.replace(old, new, 1)
    elif source.count(new) != 1:
        raise SystemExit("Game " + label + " is not dispatched through GameRendererBackend")

# Preserve the existing WGPU context-reuse behavior when Game has a previous
# renderer; otherwise select GLES2 only for the Android OpenGL API preference.
renderer_for_start = source.find("    /// The renderer for the window, with the current block sprites, GUI")
renderer_for_end = source.find("    fn apply_settings(&mut self) {", renderer_for_start)
if renderer_for_start < 0 or renderer_for_end < 0:
    raise SystemExit("Could not isolate Game renderer recreation methods")
renderer_for = source[renderer_for_start:renderer_for_end]
if "Result<Box<dyn GameRendererBackend>>" not in renderer_for or "self.renderer.as_mut()" not in renderer_for:
    source = source[:renderer_for_start] + renderer_for_template + "\n" + source[renderer_for_end:]
else:
    for marker in (
        "fn new_renderer(&mut self, window: Arc<Window>) -> Result<Box<dyn GameRendererBackend>>",
        "self.renderer.as_mut()",
        "GameRendererBackend::recreate(",
    ):
        if marker not in renderer_for:
            raise SystemExit("Existing polymorphic Game renderer recreation is incomplete: " + marker)

# The final owner is a boxed object-safe backend. Keep the WGPU-only adapter
# and the GLES2 adapter behind the same contract, including split capability.
split_module = "mod split_backend;\npub(crate) use split_backend::{GameSplitBackend, GameSplitCompositor, GameSplitFrame};\n"
if "mod split_backend;" not in source:
    source = source.replace("mod split;\n", "mod split;\n" + split_module, 1)
elif source.count("mod split_backend;") != 1:
    raise SystemExit("GameSplitBackend module declaration is duplicated")

trait_start = source.find("pub(crate) trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not isolate GameRendererBackend for final object-safe supertraits")
trait = source[trait_start:trait_end]
if "+ GameSplitBackend" not in trait:
    trait = trait.replace("    >\n{", "    > + GameSplitBackend\n{", 1)
    if "+ GameSplitBackend" not in trait:
        raise SystemExit("Could not attach GameSplitBackend to GameRendererBackend")
    source = source[:trait_start] + trait + source[trait_end:]

trait_start = source.find("pub(crate) trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
trait = source[trait_start:trait_end]
if "fn resource_pack_reload_supported(&self) -> bool;" not in trait:
    anchor = "    fn shader_packs_supported(&self) -> bool;\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not add the resource-pack reload capability to GameRendererBackend")
    trait = trait.replace(
        anchor,
        anchor + "    /// Live asset replacement is allowed only when the backend can commit it transactionally.\n    fn resource_pack_reload_supported(&self) -> bool;\n",
        1,
    )
    source = source[:trait_start] + trait + source[trait_end:]

wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
if "fn resource_pack_reload_supported(&self) -> bool" not in wgpu_impl:
    anchor = "    fn shader_packs_supported(&self) -> bool {\n        true\n    }\n"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not add WGPU resource-pack reload capability")
    wgpu_impl = wgpu_impl.replace(anchor, anchor + "\n    fn resource_pack_reload_supported(&self) -> bool {\n        true\n    }\n", 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]

factory = """pub(super) fn build_game_renderer(
    window: Arc<Window>,
    offscreen: bool,
    pack: &PackResources,
    gui: &UiResources,
    prepared: Option<horizon_client_render::gfx::PreparedTextures>,
    api: horizon_client::graphics::GraphicsApi,
) -> Result<Box<dyn GameRendererBackend>> {
    #[cfg(target_os = "android")]
    if api == horizon_client::graphics::GraphicsApi::OpenGl {
        return Err("Android GLES2 Game startup remains disabled until the complete native Frame graph is implemented".into());
    }
    Ok(Box::new(build_renderer(
        window, offscreen, pack, gui, None, prepared, api,
    )?))
}

"""
if "pub(super) fn build_game_renderer(" not in source:
    source = source.replace("/// The loading screen's renderer:", factory + "/// The loading screen's renderer:", 1)
factory_start = source.find("pub(super) fn build_game_renderer(")
factory_end = source.find("/// The loading screen's renderer:", factory_start)
factory_scope = source[factory_start:factory_end] if factory_start >= 0 and factory_end > factory_start else ""
if ("Android GLES2 Game startup remains disabled until the complete native Frame graph is implemented" not in factory_scope
        or "Gles2GameBackend::new(runtime, window.clone())" in factory_scope):
    raise SystemExit("Existing Game renderer factory must keep Android GLES2 startup fail-closed")

game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
if game_start < 0 or game_end < 0:
    raise SystemExit("Could not isolate Game owner for final boxing")
game_fields = source[game_start:game_end]
if "renderer: Option<Box<dyn GameRendererBackend>>" not in game_fields:
    if game_fields.count("renderer: Option<Renderer>,") != 1:
        raise SystemExit("Game renderer owner is neither the expected concrete field nor the boxed field")
    game_fields = game_fields.replace(
        "renderer: Option<Renderer>,",
        "renderer: Option<Box<dyn GameRendererBackend>> ,".replace("> ,", ">,"),
        1,
    )
    source = source[:game_start] + game_fields + source[game_end:]

loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or "renderer: Option<Renderer>," not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")

# The Runtime-transfer implementation remains staged behind the fail-closed
# guard. Preserve the guard while installing the boxed backend template.
finish_start = source.find("    fn finish(&mut self, loaded: Loaded)", source.find("impl Loading {"))
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate final Loading::finish handoff")
finish = source[finish_start:finish_end]
if handoff_guard not in finish and loading_guard not in finish:
    raise SystemExit("Loading::finish lost its fail-closed native GLES2 startup guard")
if handoff_guard in finish and finish.count(handoff_guard) != 1:
    raise SystemExit("Loading::finish contains a duplicated native GLES2 startup guard")
if loading_guard in finish and finish.count(loading_guard) != 1:
    raise SystemExit("Loading::finish contains a duplicated native GLES2 startup guard")
renderer_start = finish.find("        let renderer_at = Instant::now();")
renderer_end = finish.find("        log::info!(\n            \"Horizon: world renderer ready after {} ms\",", renderer_start)
if renderer_start < 0 or renderer_end < 0:
    raise SystemExit("Could not replace Loading::finish renderer construction with the polymorphic handoff")
finish = finish[:renderer_start] + template + "\n" + finish[renderer_end:]
guard_at = max(finish.find(handoff_guard), finish.find(loading_guard))
runtime_take_at = finish.find("self.gles2.take()")
if (runtime_take_at < 0 or "let renderer: Box<dyn GameRendererBackend>" not in finish
        or guard_at < 0 or guard_at > runtime_take_at):
    raise SystemExit("Loading::finish must keep Runtime transfer behind the fail-closed native GLES2 startup guard")
source = source[:finish_start] + finish + source[finish_end:]

# The native loading Runtime also participates in the presented-entry gate.
source = source.replace(
    """                let defer_gles_world = cfg!(target_os = "android")
                    && loading
                        .renderer
                        .as_ref()
                        .is_some_and(|r| horizon_render_api::RenderBackend::backend_info(r).is_gles)
                    && (!loading.menu.needs_world_renderer() || !loading.menu.entry_presented);""",
    """                let defer_gles_world = cfg!(target_os = "android")
                    && (loading.gles2.is_some()
                        || loading
                            .renderer
                            .as_ref()
                            .is_some_and(|r| horizon_render_api::RenderBackend::backend_info(r).is_gles))
                    && (!loading.menu.needs_world_renderer() || !loading.menu.entry_presented);""",
    1,
)

# Split-screen owns only opaque frame/compositor handles. Every operation is
# dispatched through GameSplitBackend; native GLES2 inherits explicit errors.
split_source = split_source.replace(
    """use super::{
    Game, UiResources, build_renderer,
    pad::{PadId, PadRouter},
    start_game,
};""",
    """use super::{
    Game, GameRendererBackend, GameSplitBackend, GameSplitCompositor, UiResources,
    pad::{PadId, PadRouter},
    start_game, rendering_api,
};""",
    1,
)
split_source = split_source.replace(
    "use horizon_client::{Result, gfx::compositor::Compositor, widgets};",
    "use horizon_client::{Result, widgets};",
    1,
)
if "GameSplitBackend" not in split_source:
    raise SystemExit("split.rs imports did not receive the backend-neutral split contract")

enable_method = """    /// Another player joins: P1 renders offscreen on the same device and a compositor presents
    /// on its window; the world is meshed again for the new renderer.
    #[inline(never)]
    fn enable(&mut self) -> Result<()> {
        let window = self.host.window.clone().ok_or("no window")?;
        let mut old = self.host.renderer.take().ok_or("no renderer")?;
        if let Err(error) = GameSplitBackend::split_supported(old.as_ref()) {
            self.host.renderer = Some(old);
            return Err(error.into());
        }
        GameSplitBackend::split_wait_idle(old.as_mut());
        if let Err(error) = GameSplitBackend::split_release_surface(old.as_mut()) {
            self.host.renderer = Some(old);
            return Err(error.into());
        }
        let api = rendering_api(&self.host.settings);
        let renderer = match GameRendererBackend::recreate(
            old.as_mut(), window.clone(), true, &self.host.pack, &self.host.gui, None, api,
        ) {
            Ok(renderer) => renderer,
            Err(error) => {
                let restore = GameSplitBackend::split_restore_surface(old.as_mut());
                self.host.renderer = Some(old);
                return Err(match restore {
                    Ok(()) => error,
                    Err(restore) => format!("{error}; previous surface restoration failed: {restore}").into(),
                });
            }
        };
        let compositor = match GameSplitBackend::split_compositor(old.as_ref(), window.clone()) {
            Ok(compositor) => compositor,
            Err(error) => {
                drop(renderer);
                let restore = GameSplitBackend::split_restore_surface(old.as_mut());
                self.host.renderer = Some(old);
                return Err(match restore {
                    Ok(()) => error.into(),
                    Err(restore) => format!("{error}; previous surface restoration failed: {restore}").into(),
                });
            }
        };
        drop(old);
        self.host.renderer = Some(renderer);
        self.host.options.offscreen = true;
        self.host.options.paced_by_split = true;
        self.host.apply_settings();
        self.host.clear_lod();
        self.host.all_sections_changed();
        self.surfaces = vec![Surface {
            key: 1,
            placement: Placement::Free(None),
            size: window.inner_size(),
            window,
            compositor,
            focused: true,
            title: String::new(),
        }];
        self.planned_window(0, 1);
        Ok(())
    }

"""
split_source = replace_region(
    split_source,
    "    /// Another player joins: P1 renders offscreen on the same device and a compositor presents",
    "    /// P1 alone again: it draws on its window again.",
    enable_method,
    "split::enable",
)

disable_method = """    /// P1 alone again: it draws on its window again.
    #[inline(never)]
    fn disable(&mut self, event_loop: &ActiveEventLoop) -> Result<()> {
        if self.surfaces.is_empty() {
            return Ok(());
        }
        // Keep guests, windows, renderer and compositor intact until the
        // surface has been returned and the onscreen backend is ready.
        let mut main = self.surfaces.remove(0);
        let window = main.window.clone();
        let Some(mut old) = self.host.renderer.take() else {
            self.surfaces.insert(0, main);
            return Err("no renderer".into());
        };
        GameSplitBackend::split_wait_idle(old.as_mut());
        if let Err(error) = GameSplitBackend::split_take_back(old.as_ref(), &mut main.compositor) {
            self.host.renderer = Some(old);
            self.surfaces.insert(0, main);
            return Err(error.into());
        }
        let api = rendering_api(&self.host.settings);
        let renderer = match GameRendererBackend::recreate(
            old.as_mut(), window.clone(), false, &self.host.pack, &self.host.gui, None, api,
        ) {
            Ok(renderer) => renderer,
            Err(error) => {
                let restore = GameSplitBackend::split_restore_compositor(old.as_ref(), &mut main.compositor);
                self.host.renderer = Some(old);
                self.surfaces.insert(0, main);
                return Err(match restore {
                    Ok(()) => error,
                    Err(restore) => format!("{error}; split compositor retained pending restoration: {restore}").into(),
                });
            }
        };
        drop(old);
        self.host.renderer = Some(renderer);
        for k in (0..self.guests.len()).rev() {
            self.remove_guest(k);
        }
        self.applied.clear();
        self.p1_window = 1;
        self.windows.truncate(1);
        self.surfaces.clear();
        window.set_visible(true);
        self.window1_shown = true;
        self.host.window = Some(window.clone());
        self.host.options.offscreen = false;
        self.host.options.paced_by_split = false;
        self.focus = 0;
        self.host.keyboard_mouse = true;
        self.host.view_at = [0, 0];
        self.host.apply_settings();
        self.host.clear_lod();
        self.host.all_sections_changed();
        let id = window.id();
        self.host.window_event(event_loop, id, WindowEvent::Resized(window.inner_size()));
        Ok(())
    }

"""
split_source = replace_region(
    split_source,
    "    /// P1 alone again: it draws on its window again.",
    "    /// P1 is playing in its own world, which others can join.",
    disable_method,
    "split::disable",
)

present_method = """    fn present(&mut self) {
        let views = self.views();
        let renderers: Vec<_> = std::iter::once(&self.host.renderer)
            .chain(self.guests.iter().map(|g| &g.game.renderer))
            .collect();
        let vsync = self.host.settings.vsync;
        let paced = windows::paced_surface(self.window1_shown, self.surfaces.len());
        for (k, surface) in self.surfaces.iter_mut().enumerate() {
            let frames: Vec<_> = renderers
                .iter()
                .zip(&views)
                .filter(|(_, view)| view.0 == k)
                .filter_map(|(renderer, view)| {
                    let renderer = renderer.as_ref()?.as_ref();
                    Some((GameSplitBackend::split_frame(renderer)?, view.1))
                })
                .collect();
            let frame_views: Vec<_> = frames.iter().map(|(frame, at)| (frame, *at)).collect();
            if let Some(renderer) = self.host.renderer.as_ref() {
                let _ = GameSplitBackend::split_vsync(
                    renderer.as_ref(), &mut surface.compositor, vsync && k == paced,
                );
                if let Err(error) = GameSplitBackend::split_present(
                    renderer.as_ref(), &mut surface.compositor, &frame_views,
                ) {
                    log::warn!("Horizon: splitscreen compositor present failed: {error}");
                }
            }
        }
        drop(renderers);
        let renderers = std::iter::once(&mut self.host.renderer)
            .chain(self.guests.iter_mut().map(|g| &mut g.game.renderer));
        for renderer in renderers.flatten() {
            GameSplitBackend::split_set_paced_elsewhere(renderer.as_mut(), true);
            GameSplitBackend::split_wait_in_flight(renderer.as_mut());
        }
    }
"""
split_source = replace_region(
    split_source,
    "    fn present(&mut self) {",
    "\n}\n\nimpl ApplicationHandler",
    present_method,
    "split::present",
)
if "build_renderer(" in split_source or "renderer.offscreen_frame()" in split_source:
    raise SystemExit("split.rs retains concrete WGPU renderer calls after the split migration")
split_source = split_source.replace(
    "                s.compositor.resize(size.width, size.height);",
    "                if let Some(renderer) = self.host.renderer.as_ref() {\n                    if let Err(error) = GameSplitBackend::split_resize(\n                        renderer.as_ref(), &mut s.compositor, size.width, size.height,\n                    ) {\n                        log::warn!(\"Horizon: splitscreen compositor resize failed: {error}\");\n                    }\n                }",
    1,
)

split_windows_source = split_windows_source.replace(
    "pub(super) compositor: Compositor,",
    "pub(super) compositor: GameSplitCompositor,",
    1,
)
split_windows_source = split_windows_source.replace(
    """                    let renderer = self.host.renderer.as_ref().ok_or("no renderer")?;
                    Ok::<_, Box<dyn std::error::Error>>((w.clone(), renderer.compositor(w)?))""",
    """                    let renderer = self.host.renderer.as_ref().ok_or("no renderer")?;
                    let compositor = GameSplitBackend::split_compositor(renderer.as_ref(), w.clone())?;
                    Ok::<_, Box<dyn std::error::Error>>((w.clone(), compositor))""",
    1,
)

players_preflight = """        if self.surfaces.is_empty() {
            let renderer = self.host.renderer.as_ref().ok_or("no renderer")?;
            GameSplitBackend::split_supported(renderer.as_ref())?;
        }
"""
if "GameSplitBackend::split_supported(renderer.as_ref())?;" not in split_players_source:
    split_players_source = split_players_source.replace(
        '''        let seat = self.free_seat().ok_or("every seat is taken")?;''',
        players_preflight + "        let seat = self.free_seat().ok_or(\"every seat is taken\")?;",
        1,
    )
split_players_source = split_players_source.replace(
    """        guest.renderer = Some(build_renderer(
            window.clone(),
            true,
            &guest.pack,
            &guest.gui,
            host.renderer.as_ref(),
            None,
            host.settings.horizon.api,
        )?);""",
    """        guest.renderer = Some(GameRendererBackend::recreate(
            host.renderer.as_mut().ok_or("no renderer")?.as_mut(),
            window.clone(),
            true,
            &guest.pack,
            &guest.gui,
            None,
            rendering_api(&host.settings),
        )?);""",
    1,
)
if "GameSplitBackend::split_wait_idle(renderer.as_mut());" not in split_players_source:
    split_players_source = split_players_source.replace(
        "    pub(super) fn remove_guest(&mut self, k: usize) {\n",
        """    pub(super) fn remove_guest(&mut self, k: usize) {
        // Guest renderers are destroyed on disconnect/error as well as disable;
        // drain GPU ownership once before the Guest drops.
        if let Some(renderer) = self.guests.get_mut(k).and_then(|guest| guest.game.renderer.as_mut()) {
            GameSplitBackend::split_wait_idle(renderer.as_mut());
        }
""",
        1,
    )
if "build_renderer(" in split_players_source or "GameSplitBackend::split_supported(renderer.as_ref())?;" not in split_players_source:
    raise SystemExit("players.rs is not backend-neutral or lacks the pre-profile split capability gate")

# Resource-pack reload remains available for WGPU and is rejected before
# staging/applying assets on GLES2 until set_world_assets is transactional.
packs_source = packs_source.replace(
    "Game, PackResources, Resources, UiResources, build_renderer, prepare_renderer_textures,",
    "Game, GameRendererBackend, PackResources, Resources, UiResources, build_game_renderer, prepare_renderer_textures, rendering_api,",
    1,
)
reload_gate = """        if self.renderer.as_ref().is_some_and(|renderer| {
            !GameRendererBackend::resource_pack_reload_supported(renderer.as_ref())
        }) || (cfg!(target_os = "android")
            && rendering_api(&self.settings) == horizon_client::graphics::GraphicsApi::OpenGl)
        {
            let message = "Resource-pack reload is disabled on GLES2 until world asset replacement is transactional";
            if self.screen != super::Screen::Options {
                self.open_options_at(self.title.is_some(), horizon_client::options_ui::Page::Packs);
            }
            self.ui.options.resource_error = Some(message.to_owned());
            return;
        }
"""
if "Resource-pack reload is disabled on GLES2" not in packs_source:
    packs_source = packs_source.replace(
        "    pub(super) fn reload_packs(&mut self) {\n",
        "    pub(super) fn reload_packs(&mut self) {\n" + reload_gate,
        1,
    )
apply_gate = """        if self.renderer.as_ref().is_some_and(|renderer| {
            !GameRendererBackend::resource_pack_reload_supported(renderer.as_ref())
        }) || (cfg!(target_os = "android")
            && rendering_api(&self.settings) == horizon_client::graphics::GraphicsApi::OpenGl)
        {
            return Err("Resource-pack reload is disabled on GLES2 until world asset replacement is transactional".into());
        }
"""
if "apply_staged_pack" in packs_source and "return Err(\"Resource-pack reload is disabled on GLES2" not in packs_source:
    packs_source = packs_source.replace(
        "    pub(super) fn apply_staged_pack(&mut self, staged: StagedPack) -> horizon_client::Result<()> {\n",
        "    pub(super) fn apply_staged_pack(&mut self, staged: StagedPack) -> horizon_client::Result<()> {\n" + apply_gate,
        1,
    )
old_reload = """        if let Some(renderer) = &mut self.renderer {
            renderer.release_surface();
        }
        let renderer = match self
            .window
            .clone()
            .map(|window| {
                build_renderer(
                    window,
                    self.options.offscreen,
                    &pack,
                    &gui,
                    self.renderer.as_ref(),
                    Some(textures),
                    self.settings.horizon.api,
                )
            })
            .transpose()
        {
            Ok(renderer) => renderer,
            Err(error) => {
                if let Some(renderer) = &mut self.renderer {
                    renderer.recreate_surface().map_err(|restore| {
                        format!(
                            "{error}; could not restore the previous rendering surface: {restore}"
                        )
                    })?;
                }
                return Err(error);
            }
        };"""
new_reload = """        if let Some(renderer) = &mut self.renderer {
            horizon_render_api::RenderBackend::release_surface(renderer.as_mut());
        }
        let renderer = match self.window.clone().map(|window| {
            match self.renderer.as_mut() {
                Some(previous) => GameRendererBackend::recreate(
                    previous.as_mut(),
                    window,
                    self.options.offscreen,
                    &pack,
                    &gui,
                    Some(textures),
                    rendering_api(&self.settings),
                ),
                None => build_game_renderer(
                    window,
                    self.options.offscreen,
                    &pack,
                    &gui,
                    Some(textures),
                    rendering_api(&self.settings),
                ),
            }
        }).transpose() {
            Ok(renderer) => renderer,
            Err(error) => {
                if let Some(renderer) = &mut self.renderer {
                    horizon_render_api::RenderBackend::recreate_surface(renderer.as_mut()).map_err(|restore| {
                        format!("{error}; could not restore the previous rendering surface: {restore}")
                    })?;
                }
                return Err(error);
            }
        };"""
if old_reload in packs_source:
    packs_source = packs_source.replace(old_reload, new_reload, 1)
elif "GameRendererBackend::recreate(" not in packs_source:
    raise SystemExit("Could not migrate packs.rs WGPU renderer recreation")
packs_source = packs_source.replace(
    """            if let Some(old) = &self.renderer {
                renderer.resize(old.config.width, old.config.height);
            }
            self.renderer = Some(renderer);""",
    """            if let Some(old) = &self.renderer {
                let [width, height] = GameRendererBackend::screen_size(old.as_ref());
                horizon_render_api::RenderBackend::resize(renderer.as_mut(), width, height);
            }
            self.renderer = Some(renderer);""",
    1,
)
if "build_renderer(" in packs_source or "renderer.config.width" in packs_source:
    raise SystemExit("packs.rs still uses concrete WGPU renderer APIs")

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
    (shader_packs_path, shader_packs_source),
    (native_shaders_path, native_shaders_source),
    (split_backend_path, split_backend_template),
    (split_path, split_source),
    (split_windows_path, split_windows_source),
    (split_players_path, split_players_source),
    (packs_path, packs_source),
):
    if path.read_text(encoding="utf-8") != contents:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(contents)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

print("Game owns a boxed renderer backend; Loading keeps native Runtime transfer fail-closed; split-screen dispatches through opaque WGPU-only operations with rollback; GLES2 resource-pack reload remains gated.")
