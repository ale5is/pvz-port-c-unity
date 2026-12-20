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
shader_packs_path = root / "crates/horizon-client/src/game/shader_packs.rs"
native_shaders_path = root / "crates/horizon-client/src/game/native_shaders.rs"
debug_lines_path = root / "crates/horizon-client/src/game/debug_lines.rs"
saving_path = root / "crates/horizon-client/src/game/saving.rs"
android_input_path = root / "crates/horizon-client/src/game/android_input.rs"
debug_keys_path = root / "crates/horizon-client/src/game/debug_keys.rs"
smartf3_path = root / "crates/horizon-client/src/game/android_bundled/smartf3/native.rs"
runtime_path = root / "crates/horizon-client/src/android/gles2_egl.rs"
if any(not path.is_file() for path in (game_path, template_path, renderer_for_template_path, backend_path, backend_template_path, control_path, shader_packs_path, native_shaders_path, debug_lines_path, saving_path, android_input_path, debug_keys_path, smartf3_path, runtime_path)):
    raise SystemExit("Missing Game/debug-lines source, GLES2 backend source, or backend handoff templates")

source = game_path.read_text(encoding="utf-8")
original_source = source
template = template_path.read_text(encoding="utf-8").rstrip("\n")
renderer_for_template = renderer_for_template_path.read_text(encoding="utf-8").rstrip("\n")
backend_source = backend_path.read_text(encoding="utf-8")
backend_template = backend_template_path.read_text(encoding="utf-8")
control_source = control_path.read_text(encoding="utf-8")
shader_packs_source = shader_packs_path.read_text(encoding="utf-8")
native_shaders_source = native_shaders_path.read_text(encoding="utf-8")
debug_lines_source = debug_lines_path.read_text(encoding="utf-8")
saving_source = saving_path.read_text(encoding="utf-8")
android_input_source = android_input_path.read_text(encoding="utf-8")
debug_keys_source = debug_keys_path.read_text(encoding="utf-8")
smartf3_source = smartf3_path.read_text(encoding="utf-8")
runtime_source = runtime_path.read_text(encoding="utf-8")

system_info_struct = """/// Cheap adapter identity for the per-frame F3 System Specs overlay.
#[derive(Default)]
pub(crate) struct GameRendererSystemInfo {
    gpu: Option<String>,
    vendor: Option<u32>,
    driver: Option<String>,
    device_type: Option<String>,
    backend: Option<String>,
    hdr_line: Option<String>,
}
"""
system_info_marker = "pub(crate) struct GameRendererSystemInfo {"
if system_info_marker not in source:
    diagnostics_comment = "/// Optional renderer diagnostics; unavailable WGPU-only values stay None on native backends.\n"
    trait_comment = "/// Renderer operations owned by the live Game event loop.\n"
    if source.count(diagnostics_comment) == 1:
        anchor = diagnostics_comment
    elif source.count(trait_comment) == 1:
        # First install: the diagnostics type is also new, so insert identity
        # before the common trait anchor. The diagnostics block is inserted
        # immediately after it below.
        anchor = trait_comment
    else:
        raise SystemExit("Could not locate GameRendererSystemInfo insertion point")
    source = source.replace(anchor, system_info_struct + "\n" + anchor, 1)
elif source.count(system_info_marker) != 1 or "hdr_line: Option<String>" not in source:
    raise SystemExit("GameRendererSystemInfo is duplicated or incomplete")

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
    wait_ms: Option<f32>,
    gpu_encoder_timestamps_supported: Option<bool>,
    gpu_stage_distributions: Option<Vec<(&'static str, f32, f32, f32, usize)>>,
    gpu_stages: Option<Vec<(&'static str, f32, f32, usize)>>,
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
diagnostic_extra_fields = """    wait_ms: Option<f32>,
    gpu_encoder_timestamps_supported: Option<bool>,
    gpu_stage_distributions: Option<Vec<(&'static str, f32, f32, f32, usize)>>,
    gpu_stages: Option<Vec<(&'static str, f32, f32, usize)>>,
"""
diagnostic_field_names = (
    "wait_ms: Option<f32>",
    "gpu_encoder_timestamps_supported: Option<bool>",
    "gpu_stage_distributions: Option<Vec<(&'static str, f32, f32, f32, usize)>>",
    "gpu_stages: Option<Vec<(&'static str, f32, f32, usize)>>",
)
present_diagnostic_fields = [name in source for name in diagnostic_field_names]
if not any(present_diagnostic_fields):
    anchor = "    lod_levels: Option<Vec<[u64; 2]>> ,\n".replace("> ,", ">,")
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate GameRendererDiagnostics extension point")
    source = source.replace(anchor, anchor + diagnostic_extra_fields, 1)
elif not all(present_diagnostic_fields):
    raise SystemExit("GameRendererDiagnostics has a partial F3 performance-metrics extension")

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
system_info_signature = "    fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo;\n"
shader_pass_times_signature = "    fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>;\n"
diagnostics_signature = "    fn diagnostics(&self) -> GameRendererDiagnostics;\n"
f3_capabilities = """    /// Exact WGPU present-mode suffix; native backends may not expose an equivalent.
    fn present_mode_label(&self) -> Option<&'static str>;
    /// Borrow the last CPU lightmap image when this backend retains one.
    fn lightmap_pixels(&self) -> Option<&[u8; 1024]>;
"""
if not all(signature in trait for signature in (
    "    fn present_mode_label(&self) -> Option<&'static str>;\n",
    "    fn lightmap_pixels(&self) -> Option<&[u8; 1024]>;\n",
)):
    if any(signature in trait for signature in (
        "    fn present_mode_label(&self) -> Option<&'static str>;\n",
        "    fn lightmap_pixels(&self) -> Option<&[u8; 1024]>;\n",
    )):
        raise SystemExit("GameRendererBackend has a partial F3 present/lightmap capability set")
    anchor = "    fn screen_size(&self) -> [u32; 2];\n"
    if trait.count(anchor) != 1:
        raise SystemExit("Could not locate GameRendererBackend screen-size capability for F3 accessors")
    trait = trait.replace(anchor, anchor + f3_capabilities, 1)
    source = source[:trait_start] + trait + source[trait_end:]
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    trait = source[trait_start:trait_end]
elif any(trait.count(signature) != 1 for signature in (
    "    fn present_mode_label(&self) -> Option<&'static str>;\n",
    "    fn lightmap_pixels(&self) -> Option<&[u8; 1024]>;\n",
)):
    raise SystemExit("GameRendererBackend F3 present/lightmap capabilities are duplicated")
if system_info_signature not in trait:
    if trait.count(diagnostics_signature) == 1:
        system_info_anchor = diagnostics_signature
    else:
        # On the first clean patcher pass, diagnostics is inserted later in
        # this file. Use the pre-existing screen-size method as the stable
        # anchor rather than depending on a capability that does not exist yet.
        system_info_anchor = "    fn screen_size(&self) -> [u32; 2];\n"
        if trait.count(system_info_anchor) != 1:
            raise SystemExit("Could not locate GameRendererBackend screen-size capability for cheap system-info insertion")
    trait = trait.replace(system_info_anchor, system_info_signature + system_info_anchor, 1)
    source = source[:trait_start] + trait + source[trait_end:]
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    trait = source[trait_start:trait_end]
elif trait.count(system_info_signature) != 1:
    raise SystemExit("GameRendererBackend system-info capability is duplicated")
if shader_pass_times_signature not in trait:
    if trait.count(system_info_signature) != 1:
        raise SystemExit("Could not locate GameRendererBackend system-info capability for shader timing insertion")
    trait = trait.replace(system_info_signature, system_info_signature + shader_pass_times_signature, 1)
    source = source[:trait_start] + trait + source[trait_end:]
    trait_start = source.find("trait GameRendererBackend:")
    trait_end = source.find("\n}\n", trait_start)
    trait = source[trait_start:trait_end]
elif trait.count(shader_pass_times_signature) != 1:
    raise SystemExit("GameRendererBackend shader-pass timing capability is duplicated")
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

# Adding the shader-pack operation block changes the trait's byte length. Re-find
# its end even when `recreate` was already present; otherwise the later debug
# capability replacement can splice the old suffix back into queue_lods.
trait_start = source.find("trait GameRendererBackend:")
trait_end = source.find("\n}\n", trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not re-isolate GameRendererBackend after shader-pack capability insertion")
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
wgpu_f3_accessors = """    fn present_mode_label(&self) -> Option<&'static str> {
        Some(match self.config.present_mode {
            wgpu::PresentMode::Immediate => " (immediate)",
            wgpu::PresentMode::Mailbox => " (mailbox)",
            wgpu::PresentMode::Fifo => " (fifo)",
            wgpu::PresentMode::FifoRelaxed => " (fifo relaxed)",
            _ => return None,
        })
    }

    fn lightmap_pixels(&self) -> Option<&[u8; 1024]> {
        Some(&self.lightmap_pixels)
    }

"""
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_f3_methods = [
    "fn present_mode_label(&self) -> Option<&'static str>",
    "fn lightmap_pixels(&self) -> Option<&[u8; 1024]>",
]
present_wgpu_f3 = [marker in wgpu_impl for marker in wgpu_f3_methods]
if not any(present_wgpu_f3):
    anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for F3 present/lightmap accessors")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_f3_accessors + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif not all(present_wgpu_f3) or any(wgpu_impl.count(marker) != 1 for marker in wgpu_f3_methods):
    raise SystemExit("WGPU GameRendererBackend has a partial or duplicated F3 present/lightmap adapter")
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
            wait_ms: Some(self.last_wait.as_secs_f32() * 1000.0),
            gpu_encoder_timestamps_supported: Some(self.device.features().contains(wgpu::Features::TIMESTAMP_QUERY_INSIDE_ENCODERS)),
            gpu_stage_distributions: Some(self.gpu_stage_distributions()),
            gpu_stages: Some(self.gpu_stage_times()),
            suspended: Some(self.suspended),
        }
    }

"""
if "fn diagnostics(&self) -> GameRendererDiagnostics" not in wgpu_impl:
    anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for diagnostics insertion")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_diagnostics + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif wgpu_impl.count("fn diagnostics(&self) -> GameRendererDiagnostics") != 1:
    raise SystemExit("WGPU GameRendererBackend diagnostics method is duplicated")
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_diagnostics_start = wgpu_impl.find("    fn diagnostics(&self) -> GameRendererDiagnostics {")
wgpu_diagnostics_end = wgpu_impl.find("\n    }", wgpu_diagnostics_start)
if wgpu_diagnostics_start < 0 or wgpu_diagnostics_end < 0:
    raise SystemExit("Could not isolate WGPU diagnostics implementation")
wgpu_diagnostics_method = wgpu_impl[wgpu_diagnostics_start:wgpu_diagnostics_end]
wgpu_extra_values = """            wait_ms: Some(self.last_wait.as_secs_f32() * 1000.0),
            gpu_encoder_timestamps_supported: Some(self.device.features().contains(wgpu::Features::TIMESTAMP_QUERY_INSIDE_ENCODERS)),
            gpu_stage_distributions: Some(self.gpu_stage_distributions()),
            gpu_stages: Some(self.gpu_stage_times()),
"""
wgpu_extra_markers = (
    "wait_ms: Some(self.last_wait.as_secs_f32() * 1000.0)",
    "gpu_encoder_timestamps_supported: Some(self.device.features().contains(wgpu::Features::TIMESTAMP_QUERY_INSIDE_ENCODERS))",
    "gpu_stage_distributions: Some(self.gpu_stage_distributions())",
    "gpu_stages: Some(self.gpu_stage_times())",
)
present_wgpu_extra = [marker in wgpu_diagnostics_method for marker in wgpu_extra_markers]
if not any(present_wgpu_extra):
    anchor = "            lod_levels: Some(self.lod_levels()),\n"
    if wgpu_diagnostics_method.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU F3 diagnostics extension point")
    wgpu_diagnostics_method = wgpu_diagnostics_method.replace(anchor, anchor + wgpu_extra_values, 1)
elif not all(present_wgpu_extra):
    raise SystemExit("WGPU diagnostics have a partial F3 performance-metrics extension")
wgpu_impl = wgpu_impl[:wgpu_diagnostics_start] + wgpu_diagnostics_method + wgpu_impl[wgpu_diagnostics_end:]
source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_system_info = """    fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo {
        GameRendererSystemInfo {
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
            hdr_line: include_hdr.then(|| Renderer::hdr_line(self)),
        }
    }

"""
if "fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo" not in wgpu_impl:
    anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for cheap system-info insertion")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_system_info + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif wgpu_impl.count("fn system_info(&self, include_hdr: bool) -> GameRendererSystemInfo") != 1:
    raise SystemExit("WGPU system-info capability is duplicated")
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
wgpu_shader_times = """    fn shader_pass_times(&self) -> Option<Vec<(String, f32)>> {
        Some(Renderer::shader_pass_times(self))
    }

"""
if "fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>" not in wgpu_impl:
    anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
    if wgpu_impl.count(anchor) != 1:
        raise SystemExit("Could not locate WGPU recreation adapter for shader-pass timing insertion")
    wgpu_impl = wgpu_impl.replace(anchor, wgpu_shader_times + anchor, 1)
    source = source[:wgpu_start] + wgpu_impl + source[wgpu_end:]
elif wgpu_impl.count("fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>") != 1:
    raise SystemExit("WGPU shader-pass timing capability is duplicated")
wgpu_shader_pack_capability = """    fn shader_packs_supported(&self) -> bool {
        true
    }

"""
wgpu_start = source.find("impl GameRendererBackend for Renderer {")
wgpu_end = source.find("\n}\n", wgpu_start)
wgpu_impl = source[wgpu_start:wgpu_end]
if "fn shader_packs_supported(&self) -> bool" not in wgpu_impl:
    anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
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
        anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate GLES2 recreation adapter for diagnostics insertion in " + label)
        impl_text = impl_text.replace(anchor, native_diagnostics + anchor, 1)
    elif impl_text.count("fn diagnostics(&self) -> GameRendererDiagnostics") != 1:
        raise SystemExit(label + " diagnostics method is duplicated")
    native_system_info = """    fn system_info(&self, _include_hdr: bool) -> GameRendererSystemInfo {
        let info = horizon_render_api::RenderBackend::backend_info(self);
        GameRendererSystemInfo {
            gpu: Some(info.name),
            backend: Some(info.backend_name),
            ..GameRendererSystemInfo::default()
        }
    }

"""
    if "fn system_info(&self, _include_hdr: bool) -> GameRendererSystemInfo" not in impl_text:
        anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate " + label + " recreation adapter for cheap system-info insertion")
        impl_text = impl_text.replace(anchor, native_system_info + anchor, 1)
    elif impl_text.count("fn system_info(&self, _include_hdr: bool) -> GameRendererSystemInfo") != 1:
        raise SystemExit(label + " system-info capability is duplicated")
    native_shader_times = """    fn shader_pass_times(&self) -> Option<Vec<(String, f32)>> { None }

"""
    if "fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>" not in impl_text:
        anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate " + label + " recreation adapter for shader-pass timing insertion")
        impl_text = impl_text.replace(anchor, native_shader_times + anchor, 1)
    elif impl_text.count("fn shader_pass_times(&self) -> Option<Vec<(String, f32)>>") != 1:
        raise SystemExit(label + " shader-pass timing capability is duplicated")
    native_f3_accessors = """    fn present_mode_label(&self) -> Option<&'static str> {
        None
    }

    fn lightmap_pixels(&self) -> Option<&[u8; 1024]> {
        self.runtime.lightmap_pixels()
    }

"""
    native_f3_methods = (
        "fn present_mode_label(&self) -> Option<&'static str>",
        "fn lightmap_pixels(&self) -> Option<&[u8; 1024]>",
    )
    present_native_f3 = [marker in impl_text for marker in native_f3_methods]
    if not any(present_native_f3):
        anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
        if impl_text.count(anchor) != 1:
            raise SystemExit("Could not locate " + label + " recreation adapter for F3 present/lightmap insertion")
        impl_text = impl_text.replace(anchor, native_f3_accessors + anchor, 1)
    elif not all(present_native_f3) or any(impl_text.count(marker) != 1 for marker in native_f3_methods):
        raise SystemExit(label + " has a partial or duplicated F3 present/lightmap adapter")
    native_shader_pack_capability = """    fn shader_packs_supported(&self) -> bool {
        false
    }

"""
    if "fn shader_packs_supported(&self) -> bool" not in impl_text:
        anchor = "    fn recreate(\n        &self,\n        window: Arc<Window>,"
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

# The initial atlas install deliberately uploads a zero-filled placeholder
# lightmap. Track validity separately from Runtime::initialized so F3 does not
# mistake that placeholder for the first computed Sky lightmap.
runtime_valid_field = "    /// A computed frame lightmap has replaced the uploaded zero-filled placeholder.\n    lightmap_valid: bool,\n"
if "    lightmap_valid: bool,\n" not in runtime_source:
    runtime_field_anchor = "    initialized: bool,\n"
    if runtime_source.count(runtime_field_anchor) != 1:
        raise SystemExit("Could not locate Runtime::initialized field for valid-lightmap state")
    runtime_source = runtime_source.replace(runtime_field_anchor, runtime_field_anchor + runtime_valid_field, 1)
elif runtime_source.count("    lightmap_valid: bool,\n") != 1:
    raise SystemExit("Runtime lightmap-valid field is duplicated")
runtime_init_anchor = "            surface_attached: true, initialized: false, hud_ready: false,\n"
runtime_init_replacement = "            surface_attached: true, initialized: false, lightmap_valid: false, hud_ready: false,\n"
if runtime_init_anchor in runtime_source:
    runtime_source = runtime_source.replace(runtime_init_anchor, runtime_init_replacement, 1)
elif runtime_source.count("lightmap_valid: false") != 1:
    raise SystemExit("Could not initialize Runtime lightmap-valid state to false")

old_same_lightmap = """        if assets.lightmap.as_ref() == rgba {
            return Ok(());
        }"""
new_same_lightmap = """        if assets.lightmap.as_ref() == rgba {
            // The placeholder already uploaded these exact pixels; the live
            // frame has now confirmed them as a valid lightmap.
            self.lightmap_valid = true;
            return Ok(());
        }"""
if old_same_lightmap in runtime_source:
    runtime_source = runtime_source.replace(old_same_lightmap, new_same_lightmap, 1)
elif new_same_lightmap not in runtime_source:
    raise SystemExit("Could not mark an identical, already-uploaded lightmap as valid")
old_lightmap_commit = """        if let Some(assets) = self.cached_assets.as_mut() {
            assets.lightmap = replacement;
        }
        Ok(())"""
new_lightmap_commit = """        if let Some(assets) = self.cached_assets.as_mut() {
            assets.lightmap = replacement;
        }
        // Commit validity only after both the GL upload and CPU cache replace succeed.
        self.lightmap_valid = true;
        Ok(())"""
if old_lightmap_commit in runtime_source:
    runtime_source = runtime_source.replace(old_lightmap_commit, new_lightmap_commit, 1)
elif new_lightmap_commit not in runtime_source:
    raise SystemExit("Could not commit valid-lightmap state after the successful GL/cache transaction")

# Borrow only a real computed lightmap. The zero-filled initialization texture
# is intentionally not a valid F3 chart; no GL readback is needed.
runtime_getter = """    /// Borrow the last valid 16x16 RGBA lightmap; no GL readback is performed.
    pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]> {
        if !self.lightmap_valid {
            return None;
        }
        self.cached_assets.as_ref()?.lightmap.as_ref().try_into().ok()
    }

"""
runtime_anchor = "    pub(crate) fn update_lightmap(&mut self, generation: WindowGeneration, rgba: &[u8]) -> Result<(), String> {\n"
old_runtime_getter = """    /// Borrow the retained 16x16 RGBA lightmap; no GL readback is performed.
    pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]> {
        if !self.initialized {
            return None;
        }
        self.cached_assets.as_ref()?.lightmap.as_ref().try_into().ok()
    }

"""
if old_runtime_getter in runtime_source:
    runtime_source = runtime_source.replace(old_runtime_getter, runtime_getter, 1)
elif "pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]>" not in runtime_source:
    if runtime_source.count(runtime_anchor) != 1:
        raise SystemExit("Could not locate Runtime::update_lightmap for cached F3 lightmap getter")
    runtime_source = runtime_source.replace(runtime_anchor, runtime_getter + runtime_anchor, 1)
elif runtime_source.count("pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]>") != 1:
    raise SystemExit("Runtime cached lightmap getter is duplicated")

# Shader packs remain a WGPU-only capability. Preflight before pack loading or
# GPU work, and clear stale CPU pack metadata if the active backend changes.
shader_inputs_start = shader_packs_source.find("pub(super) fn shader_pack_inputs(")
shader_inputs_end = shader_packs_source.find("\n    }", shader_inputs_start)
if shader_inputs_start < 0 or shader_inputs_end < 0:
    raise SystemExit("Could not isolate shader_pack_inputs for backend capability gating")
shader_inputs = shader_packs_source[shader_inputs_start:shader_inputs_end]
borrowed_pick = """        let picked = active_pack(
            dev.as_deref().unwrap_or(&self.settings.horizon.shader_pack),
            &self.settings.mods,
        );"""
owned_pick = """        let picked = active_pack(
            dev.as_deref().unwrap_or(&self.settings.horizon.shader_pack),
            &self.settings.mods,
        ).to_owned();"""
if borrowed_pick in shader_inputs:
    if shader_inputs.count(borrowed_pick) != 1:
        raise SystemExit("Shader-pack selection borrow anchor is duplicated")
    shader_inputs = shader_inputs.replace(borrowed_pick, owned_pick, 1)
elif shader_inputs.count(owned_pick) != 1:
    raise SystemExit("Could not preserve an owned shader-pack selection across Game cache invalidation")
borrowed_native_pick = "super::native_shaders::NativeShaders::picking(picked)"
owned_native_pick = "super::native_shaders::NativeShaders::picking(&picked)"
if borrowed_native_pick in shader_inputs:
    if shader_inputs.count(borrowed_native_pick) != 1:
        raise SystemExit("Native shader selection call is duplicated")
    shader_inputs = shader_inputs.replace(borrowed_native_pick, owned_native_pick, 1)
elif shader_inputs.count(owned_native_pick) != 1:
    raise SystemExit("Native shader selection must borrow the owned pack name")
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
if owned_pick not in shader_inputs or owned_native_pick not in shader_inputs:
    raise SystemExit("Shader-pack selection must own its name before mutating Game section state")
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

# The chunk-count debug line is available on WGPU, but GLES2 deliberately
# reports no visibility count. Read the optional backend-neutral metric and
# render an explicit unknown marker rather than reaching into Renderer or
# fabricating zero on the native backend.
debug_chunk_start = debug_lines_source.find("    fn debug_chunk_render_line(")
debug_entity_start = debug_lines_source.find("    fn debug_entity_render_line(", debug_chunk_start)
if debug_chunk_start < 0 or debug_entity_start < 0:
    raise SystemExit("Could not isolate Game chunk-render debug diagnostics")
debug_chunk = debug_lines_source[debug_chunk_start:debug_entity_start]
old_chunk_count = '''        d.line(format!(
            "C: {}/{total} (s) D: {distance}, pC: {:03}, aB: {:02}",
            r.drawn_sections,
            self.streaming.pending(),
            0
        ));'''
new_chunk_count = '''        let drawn_sections = horizon_render_api::RenderBackend::metrics(r).drawn_sections
            .map_or_else(|| "?".to_owned(), |count| count.to_string());
        d.line(format!(
            "C: {drawn_sections}/{total} (s) D: {distance}, pC: {:03}, aB: {:02}",
            self.streaming.pending(),
            0
        ));'''
if old_chunk_count in debug_chunk:
    if debug_chunk.count(old_chunk_count) != 1:
        raise SystemExit("Game chunk-render diagnostics have an ambiguous concrete WGPU count")
    debug_chunk = debug_chunk.replace(old_chunk_count, new_chunk_count, 1)
    debug_lines_source = debug_lines_source[:debug_chunk_start] + debug_chunk + debug_lines_source[debug_entity_start:]
elif new_chunk_count not in debug_chunk:
    raise SystemExit("Game chunk-render diagnostics are neither concrete nor backend-neutral")
if "r.drawn_sections" in debug_chunk:
    raise SystemExit("Game chunk-render diagnostics still read the concrete WGPU section count")

# Saving uses a HUD-only loading frame. The generic RenderBackend::render_frame
# path is intentionally unsupported by Gles2GameBackend because it lacks the
# HUD atlas; dispatch through the existing HUD-aware GameRendererBackend path.
saving_start = saving_source.find("    pub(super) fn render_closing_save(")
saving_end = saving_source.find("\n    }", saving_start)
if saving_start < 0 or saving_end < 0:
    raise SystemExit("Could not isolate the Game closing-save renderer call")
saving_method = saving_source[saving_start:saving_end]
old_saving_size = "        let mut hud = HudBatch::new(super::GameRendererBackend::screen_size(renderer));"
new_saving_size = """        let screen_size = super::GameRendererBackend::screen_size(renderer);
        let mut hud = HudBatch::new(screen_size);"""
if old_saving_size in saving_method:
    if saving_method.count(old_saving_size) != 1:
        raise SystemExit("Closing-save framebuffer-size callsite is ambiguous")
    saving_method = saving_method.replace(old_saving_size, new_saving_size, 1)
elif new_saving_size not in saving_method:
    raise SystemExit("Closing-save HUD no longer uses the backend-neutral framebuffer size")

old_saving_render = "        renderer.render(&loading_frame(&hud))?;"
new_saving_render = """        super::GameRendererBackend::render_game_frame(
            renderer,
            &loading_frame(&hud),
            &hud,
            &self.gui.atlas,
            self.settings.gamma,
            self.settings.extras.fullbright,
            screen_size,
        )?;"""
if old_saving_render in saving_method:
    if saving_method.count(old_saving_render) != 1:
        raise SystemExit("Closing-save concrete WGPU render callsite is ambiguous")
    saving_method = saving_method.replace(old_saving_render, new_saving_render, 1)
elif new_saving_render not in saving_method:
    raise SystemExit("Closing-save frame is neither concrete WGPU nor HUD-aware backend-neutral")
if "renderer.render(" in saving_method or "RenderBackend::render_frame" in saving_method:
    raise SystemExit("Closing-save frame still bypasses the HUD-aware backend contract")
saving_source = saving_source[:saving_start] + saving_method + saving_source[saving_end:]

# Android performance context is an F3/telemetry consumer too. Keep its exact
# WGPU measurements, but obtain them through the same optional snapshot as the
# control socket so a native backend never needs WGPU device/allocator fields.
performance_start = android_input_source.find("    pub(super) fn android_performance_context(&self) -> serde_json::Value {")
performance_end = android_input_source.find("\n    }", performance_start)
if performance_start < 0 or performance_end < 0:
    raise SystemExit("Could not isolate Android performance-context renderer diagnostics")
performance_method = android_input_source[performance_start:performance_end]
old_performance_renderer = '''        let renderer = self.renderer.as_ref().map(|r| {
            let [arena, vertices] = r.section_vertex_bytes();
            let memory = r.device.generate_allocator_report();
            serde_json::json!({"gpu":r.info.name,"backend":format!("{:?}",r.info.backend),
                "surface":[r.config.width,r.config.height],"world_size":r.world_render_size(),
                "present":format!("{:?}",r.config.present_mode),
                "wait_ms":r.last_wait.as_secs_f32()*1000.0,
                "gpu_profiling_requested":crate::device_runtime::preferences().gpu_profile,
                "gpu_encoder_timestamps_supported":r.device.features().contains(wgpu::Features::TIMESTAMP_QUERY_INSIDE_ENCODERS),
                "terrain_pass_draws": r.terrain_pass_draws,
                "gpu_stage_distributions":r.gpu_stage_distributions().into_iter().map(|(stage,p50,p95,p99,n)|serde_json::json!({"stage":stage,"p50_ms":p50,"p95_ms":p95,"p99_ms":p99,"samples":n})).collect::<Vec<_>>(),
                "gpu_stages":r.gpu_stage_times().into_iter().map(|(stage, median_ms, max_ms, samples)|
                    serde_json::json!({"stage":stage,"median_ms":median_ms,"max_ms":max_ms,"samples":samples})).collect::<Vec<_>>(),
                "draw_calls":r.section_draw_calls,"drawn_sections":r.drawn_sections,
                "resident_sections":r.resident_sections(),"uploaded_bytes_total":r.uploaded_bytes,
                "arena_bytes":arena,"section_vertex_bytes":vertices,
                "gpu_allocated_bytes":memory.as_ref().map(|m|m.total_allocated_bytes),
                "gpu_reserved_bytes":memory.as_ref().map(|m|m.total_reserved_bytes)})
        });'''
new_performance_renderer = '''        let renderer = self.renderer.as_ref().map(|r| {
            let diagnostics = super::GameRendererBackend::diagnostics(r);
            serde_json::json!({"gpu":diagnostics.gpu.as_deref(),"backend":diagnostics.backend.as_deref(),
                "surface":diagnostics.size,"world_size":diagnostics.world_render_size,
                "present":diagnostics.present_mode.as_deref(),"wait_ms":diagnostics.wait_ms,
                "gpu_profiling_requested":crate::device_runtime::preferences().gpu_profile,
                "gpu_encoder_timestamps_supported":diagnostics.gpu_encoder_timestamps_supported,
                "terrain_pass_draws":diagnostics.terrain_pass_draws,
                "gpu_stage_distributions":diagnostics.gpu_stage_distributions.map(|stages| stages.into_iter().map(|(stage,p50,p95,p99,n)|serde_json::json!({"stage":stage,"p50_ms":p50,"p95_ms":p95,"p99_ms":p99,"samples":n})).collect::<Vec<_>>()),
                "gpu_stages":diagnostics.gpu_stages.map(|stages| stages.into_iter().map(|(stage, median_ms, max_ms, samples)|
                    serde_json::json!({"stage":stage,"median_ms":median_ms,"max_ms":max_ms,"samples":samples})).collect::<Vec<_>>()),
                "draw_calls":diagnostics.section_draw_calls,"drawn_sections":diagnostics.drawn_sections,
                "resident_sections":diagnostics.resident_sections,"uploaded_bytes_total":diagnostics.uploaded_bytes,
                "arena_bytes":diagnostics.arena_bytes,"section_vertex_bytes":diagnostics.section_vertex_bytes,
                "gpu_allocated_bytes":diagnostics.gpu_allocated_bytes,
                "gpu_reserved_bytes":diagnostics.gpu_reserved_bytes})
        });'''
if old_performance_renderer in performance_method:
    performance_method = performance_method.replace(old_performance_renderer, new_performance_renderer, 1)
elif new_performance_renderer not in performance_method:
    raise SystemExit("Android performance context still reads concrete WGPU renderer diagnostics")
for stale in ("r.section_vertex_bytes()", "r.device.", "r.info.", "r.config.", "r.world_render_size()", "r.last_wait", "r.gpu_stage_distributions()", "r.gpu_stage_times()", "r.section_draw_calls", "r.drawn_sections", "r.resident_sections()", "r.uploaded_bytes"):
    if stale in performance_method:
        raise SystemExit("Android performance context still reads concrete WGPU state: " + stale)
android_input_source = android_input_source[:performance_start] + performance_method + android_input_source[performance_end:]

# The standard F3 performance line must distinguish unsupported from a false
# WGPU setting: GLES2 does not expose indirect-draw state, so never call it
# "naive". The existing trait capability preserves WGPU's exact bool.
performance_lines_start = debug_keys_source.find("    pub(super) fn debug_performance_lines(")
performance_lines_end = debug_keys_source.find("\n    /// `DebugEntrySystemSpecs`", performance_lines_start)
if performance_lines_start < 0 or performance_lines_end < 0:
    raise SystemExit("Could not isolate F3 terrain-rendering performance line")
performance_lines = debug_keys_source[performance_lines_start:performance_lines_end]
new_performance_lines = '''    pub(super) fn debug_performance_lines(&self, d: &mut debug_overlay::Displayer) {
        let s = &self.settings;
        d.line(format!(
            "{}{}B: {}",
            if s.improved_transparency {
                "improved-transparency "
            } else {
                ""
            },
            match s.clouds.as_str() {
                "false" => "",
                "fast" => "fast-clouds ",
                _ => "fancy-clouds ",
            },
            s.biome_blend
        ));
        d.line("Filtering: None");
        let terrain_rendering = self.renderer.as_ref().map_or("naive", |r| {
            match super::GameRendererBackend::indirect_draws(r) {
                Ok(true) => "multidrawindirect",
                Ok(false) => "naive",
                Err(_) => "unknown",
            }
        });
        d.line(format!("Terrain Rendering: {terrain_rendering}"));
    }
'''
if "GameRendererBackend::indirect_draws(r)" not in performance_lines:
    if "r.multi_draw" not in performance_lines:
        raise SystemExit("F3 terrain-rendering line is neither direct WGPU nor backend-neutral")
    debug_keys_source = debug_keys_source[:performance_lines_start] + new_performance_lines + debug_keys_source[performance_lines_end:]
elif "r.multi_draw" in performance_lines:
    raise SystemExit("F3 terrain-rendering line still reads Renderer.multi_draw")

# F3 System Specs is evaluated by the debug overlay and must not invoke the
# heavyweight diagnostics snapshot (which includes GPU allocator reporting).
# Keep the exact WGPU identity fields behind a cheap backend capability.
system_lines_start = debug_keys_source.find("    pub(super) fn debug_system_lines(")
system_lines_end = debug_keys_source.find("\n    /// `DebugEntryTps`", system_lines_start)
if system_lines_start < 0 or system_lines_end < 0:
    raise SystemExit("Could not isolate F3 System Specs GPU identity lines")
system_lines = debug_keys_source[system_lines_start:system_lines_end]
new_system_lines = '''    pub(super) fn debug_system_lines(
        &self,
        d: &mut debug_overlay::Displayer,
        framebuffer: [i32; 2],
    ) {
        if let Some(r) = self.renderer.as_ref() {
            static CPU: std::sync::OnceLock<String> = std::sync::OnceLock::new();
            d.group(
                "system",
                [format!(
                    "CPU: {}",
                    CPU.get_or_init(horizon_client::crash::cpu)
                )],
            );
            let info = super::GameRendererBackend::system_info(r, self.settings.horizon.hdr);
            let vendor = match (info.vendor, info.backend.as_deref()) {
                (Some(0), Some("Metal")) => "Apple".to_owned(),
                (Some(vendor), _) => debug_overlay::vendor_name(vendor),
                (None, _) => "Unknown".to_owned(),
            };
            d.group(
                "system",
                [format!("Display: {}x{} ({vendor})", framebuffer[0], framebuffer[1])],
            );
            if let Some(w) = self.window.as_ref() {
                let density = w.scale_factor();
                let logical = w.inner_size().to_logical::<f64>(density);
                d.group(
                    "system",
                    [format!(
                        "Window: {}x{} ({density:.2}x pixel density)",
                        logical.width.round() as i32,
                        logical.height.round() as i32
                    )],
                );
            }
            let kind = match info.device_type.as_deref() {
                Some("integrated") => " (iGPU)",
                Some("discrete") => " (dGPU)",
                Some("virtual") => " (vGPU)",
                Some("cpu") => " (software)",
                _ => "",
            };
            let gpu = info.gpu.as_deref().unwrap_or("Unknown");
            let backend = info.backend.as_deref().unwrap_or("Unknown");
            let driver = info.driver.as_deref().unwrap_or("");
            d.group(
                "system",
                [
                    format!("{gpu}{kind}"),
                    format!("{backend} {}", driver.trim().lines().next().unwrap_or(""))
                        .trim_end()
                        .to_owned(),
                ],
            );
            if let Some(hdr_line) = info.hdr_line {
                d.group("system", [hdr_line]);
            }
        }
    }
'''
if "GameRendererBackend::system_info(r, self.settings.horizon.hdr)" not in system_lines:
    debug_keys_source = debug_keys_source[:system_lines_start] + new_system_lines + debug_keys_source[system_lines_end:]
elif any(marker in system_lines for marker in ("r.info", "r.hdr_line()", "GameRendererBackend::diagnostics(r)")):
    raise SystemExit("F3 System Specs still reads concrete or heavyweight renderer diagnostics")

# The FPS line and optional lightmap chart are also F3 consumers. Keep the
# four original WGPU suffixes byte-for-byte, while native GLES2 reports no
# guessed present mode and borrows its retained CPU lightmap without readback.
old_fps_present = '''        let present = self
            .renderer
            .as_ref()
            .map_or("", |r| match r.config.present_mode {
                wgpu::PresentMode::Immediate => " (immediate)",
                wgpu::PresentMode::Mailbox => " (mailbox)",
                wgpu::PresentMode::Fifo => " (fifo)",
                wgpu::PresentMode::FifoRelaxed => " (fifo relaxed)",
                _ => "",
            });'''
new_fps_present = '''        let present = self
            .renderer
            .as_ref()
            .and_then(|r| super::GameRendererBackend::present_mode_label(r))
            .unwrap_or("");'''
if old_fps_present in debug_keys_source:
    debug_keys_source = debug_keys_source.replace(old_fps_present, new_fps_present, 1)
elif debug_keys_source.count("super::GameRendererBackend::present_mode_label(r)") != 1:
    raise SystemExit("Standard F3 FPS line is neither concrete WGPU nor backend-neutral")
if debug_keys_source.count("super::GameRendererBackend::present_mode_label(r)") != 1:
    raise SystemExit("Standard F3 FPS line has a missing or duplicated present-mode query")

old_lightmap_chart = '''            if self.debug_charts.lightmap
                && let Some(r) = &self.renderer
            {
                draws.extend(horizon_client::debug_chart::lightmap(
                    &r.lightmap_pixels,
                    width,
                    height,
                ));
            }'''
new_lightmap_chart = '''            if self.debug_charts.lightmap
                && let Some(r) = &self.renderer
                && let Some(pixels) = super::GameRendererBackend::lightmap_pixels(r)
            {
                draws.extend(horizon_client::debug_chart::lightmap(
                    pixels,
                    width,
                    height,
                ));
            }'''
if old_lightmap_chart in debug_keys_source:
    debug_keys_source = debug_keys_source.replace(old_lightmap_chart, new_lightmap_chart, 1)
elif "super::GameRendererBackend::lightmap_pixels(r)" not in debug_keys_source:
    raise SystemExit("Standard F3 lightmap chart is neither concrete WGPU nor backend-neutral")
if "&r.lightmap_pixels" in debug_keys_source:
    raise SystemExit("Standard F3 still reads Renderer.lightmap_pixels directly")

# Shader-pack pass timing is a requested debug feature, not a reason to query
# WGPU every frame. Ask for the optional timing capability only while the F3
# overlay is enabled; Some(empty) means WGPU has no samples yet, None means the
# backend (GLES2) does not expose shader-pack timing.
old_pass_lines = '''                    let pass_lines = self.renderer.as_ref().map_or_else(Vec::new, |r| {
                        overlay::shader_pass_lines(&r.shader_pass_times())
                    });
                    if self.debug && !pass_lines.is_empty() {
                        d.group("shader pack", pass_lines);
                    }'''
new_pass_lines = '''                    let pass_lines = if self.debug {
                        self.renderer.as_ref()
                            .and_then(|r| super::GameRendererBackend::shader_pass_times(r))
                            .map_or_else(Vec::new, |times| overlay::shader_pass_lines(&times))
                    } else {
                        Vec::new()
                    };
                    if !pass_lines.is_empty() {
                        d.group("shader pack", pass_lines);
                    }'''
if old_pass_lines in debug_lines_source:
    debug_lines_source = debug_lines_source.replace(old_pass_lines, new_pass_lines, 1)
elif new_pass_lines not in debug_lines_source:
    raise SystemExit("F3 shader-pack pass timing is still coupled to the concrete WGPU renderer")
if "r.shader_pass_times()" in debug_lines_source:
    raise SystemExit("F3 debug-lines still calls Renderer::shader_pass_times directly")

# SmartF3 is a second Android-only F3 surface. Keep its own identity and
# performance fields backend-neutral as well; its module is nested under
# game::android_bundled, hence the two-level parent path to GameRendererBackend.
smartf3_system_start = smartf3_source.find("    fn smartf3_system(&self, framebuffer: [i32; 2]) -> sf::System {")
smartf3_system_end = smartf3_source.find("\n    /// `simple_performance_impactors`", smartf3_system_start)
if smartf3_system_start < 0 or smartf3_system_end < 0:
    raise SystemExit("Could not isolate SmartF3 System Specs adapter identity")
smartf3_system = smartf3_source[smartf3_system_start:smartf3_system_end]
new_smartf3_system = '''    fn smartf3_system(&self, framebuffer: [i32; 2]) -> sf::System {
        let mut system = sf::System {
            memory: memory(),
            ..sf::System::default()
        };
        let Some(r) = self.renderer.as_ref() else {
            return system;
        };
        static CPU: OnceLock<String> = OnceLock::new();
        system.cpu = Some(CPU.get_or_init(horizon_client::crash::cpu).clone());
        let info = super::super::GameRendererBackend::system_info(r, false);
        let vendor = match (info.vendor, info.backend.as_deref()) {
            (Some(0), Some("Metal")) => "Apple".to_owned(),
            (Some(vendor), _) => debug_overlay::vendor_name(vendor),
            (None, _) => "Unknown".to_owned(),
        };
        system.display = Some(format!(
            "{}x{} ({vendor})",
            framebuffer[0], framebuffer[1]
        ));
        if let Some(w) = self.window.as_ref() {
            let density = w.scale_factor();
            let logical = w.inner_size().to_logical::<f64>(density);
            system.window = Some(format!(
                "{}x{} ({density:.2}x pixel density)",
                logical.width.round() as i32,
                logical.height.round() as i32
            ));
        }
        let kind = match info.device_type.as_deref() {
            Some("integrated") => " (iGPU)",
            Some("discrete") => " (dGPU)",
            Some("virtual") => " (vGPU)",
            Some("cpu") => " (software)",
            _ => "",
        };
        system.gpu = Some(format!("{}{kind}", info.gpu.as_deref().unwrap_or("Unknown")));
        let driver = info.driver.as_deref().unwrap_or("");
        system.driver = Some(
            format!(
                "{} {}",
                info.backend.as_deref().unwrap_or("Unknown"),
                driver.trim().lines().next().unwrap_or("")
            )
            .trim_end()
            .to_owned(),
        );
        system
    }
'''
if "GameRendererBackend::system_info(r, false)" not in smartf3_system:
    if "r.info" not in smartf3_system:
        raise SystemExit("SmartF3 System Specs is neither direct WGPU nor backend-neutral")
    smartf3_source = smartf3_source[:smartf3_system_start] + new_smartf3_system + smartf3_source[smartf3_system_end:]
elif "r.info" in smartf3_system:
    raise SystemExit("SmartF3 System Specs still reads Renderer.info")
smartf3_system = smartf3_source[smartf3_system_start:smartf3_source.find("\n    /// `simple_performance_impactors`", smartf3_system_start)]

old_smart_fps_present = '''        let present = self
            .renderer
            .as_ref()
            .map_or("", |r| match r.config.present_mode {
                wgpu::PresentMode::Immediate => " (immediate)",
                wgpu::PresentMode::Mailbox => " (mailbox)",
                wgpu::PresentMode::Fifo => " (fifo)",
                wgpu::PresentMode::FifoRelaxed => " (fifo relaxed)",
                _ => "",
            });'''
new_smart_fps_present = '''        let present = self
            .renderer
            .as_ref()
            .and_then(|r| super::super::GameRendererBackend::present_mode_label(r))
            .unwrap_or("");'''
if old_smart_fps_present in smartf3_source:
    smartf3_source = smartf3_source.replace(old_smart_fps_present, new_smart_fps_present, 1)
elif smartf3_source.count("super::super::GameRendererBackend::present_mode_label(r)") != 1:
    raise SystemExit("SmartF3 FPS line is neither concrete WGPU nor backend-neutral")
if smartf3_source.count("super::super::GameRendererBackend::present_mode_label(r)") != 1:
    raise SystemExit("SmartF3 FPS line has a missing or duplicated present-mode query")

old_smart_lightmap_chart = '''        if self.debug_charts.lightmap
            && let Some(r) = &self.renderer
        {
            draws.extend(horizon_client::debug_chart::lightmap(
                &r.lightmap_pixels,
                width,
                height,
            ));
        }'''
new_smart_lightmap_chart = '''        if self.debug_charts.lightmap
            && let Some(r) = &self.renderer
            && let Some(pixels) = super::super::GameRendererBackend::lightmap_pixels(r)
        {
            draws.extend(horizon_client::debug_chart::lightmap(
                pixels,
                width,
                height,
            ));
        }'''
if old_smart_lightmap_chart in smartf3_source:
    smartf3_source = smartf3_source.replace(old_smart_lightmap_chart, new_smart_lightmap_chart, 1)
elif "super::super::GameRendererBackend::lightmap_pixels(r)" not in smartf3_source:
    raise SystemExit("SmartF3 lightmap chart is neither concrete WGPU nor backend-neutral")
if "&r.lightmap_pixels" in smartf3_source:
    raise SystemExit("SmartF3 still reads Renderer.lightmap_pixels directly")

smartf3_rendering_start = smartf3_source.find("    fn smartf3_rendering(&self) -> Vec<String> {")
smartf3_rendering_end = smartf3_source.find("\n    /// The block at `pos`", smartf3_rendering_start)
if smartf3_rendering_start < 0 or smartf3_rendering_end < 0:
    raise SystemExit("Could not isolate SmartF3 rendering performance fields")
smartf3_rendering = smartf3_source[smartf3_rendering_start:smartf3_rendering_end]
new_smartf3_rendering = '''    fn smartf3_rendering(&self) -> Vec<String> {
        let s = &self.settings;
        let terrain_rendering = self.renderer.as_ref().map_or("naive", |r| {
            match super::super::GameRendererBackend::indirect_draws(r) {
                Ok(true) => "multidrawindirect",
                Ok(false) => "naive",
                Err(_) => "unknown",
            }
        });
        let mut lines = vec![
            format!(
                "{}{}B: {}",
                if s.improved_transparency {
                    "improved-transparency "
                } else {
                    ""
                },
                match s.clouds.as_str() {
                    "false" => "",
                    "fast" => "fast-clouds ",
                    _ => "fancy-clouds ",
                },
                s.biome_blend
            ),
            "Filtering: None".to_owned(),
            format!("Terrain Rendering: {terrain_rendering}"),
        ];
        if let Some(r) = self.renderer.as_ref()
            && let Some(times) = super::super::GameRendererBackend::shader_pass_times(r)
        {
            lines.extend(debug_overlay::shader_pass_lines(&times));
        }
        lines
    }
'''
if "GameRendererBackend::indirect_draws(r)" not in smartf3_rendering:
    if "r.multi_draw" not in smartf3_rendering:
        raise SystemExit("SmartF3 Terrain Rendering is neither direct WGPU nor backend-neutral")
    smartf3_source = smartf3_source[:smartf3_rendering_start] + new_smartf3_rendering + smartf3_source[smartf3_rendering_end:]
elif any(marker in smartf3_rendering for marker in ("r.multi_draw", "r.shader_pass_times()")):
    raise SystemExit("SmartF3 rendering still reads concrete WGPU performance state")
smartf3_rendering = smartf3_source[smartf3_rendering_start:smartf3_source.find("\n    /// The block at `pos`", smartf3_rendering_start)]
if "r.shader_pass_times()" in smartf3_source or "r.multi_draw" in smartf3_source or "r.info" in smartf3_source:
    # Other SmartF3 systems may still have unrelated renderer reads; fail only
    # when they are in the three F3 methods migrated above.
    for name, body in (("smartf3_system", smartf3_system), ("smartf3_rendering", smartf3_rendering)):
        if any(marker in body for marker in ("r.info", "r.multi_draw", "r.shader_pass_times()")):
            raise SystemExit("SmartF3 " + name + " still reads concrete WGPU state")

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
    (shader_packs_path, shader_packs_source),
    (native_shaders_path, native_shaders_source),
    (debug_lines_path, debug_lines_source),
    (saving_path, saving_source),
    (android_input_path, android_input_source),
    (debug_keys_path, debug_keys_source),
    (smartf3_path, smartf3_source),
    (runtime_path, runtime_source),
):
    if path.read_text(encoding="utf-8") != contents:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(contents)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)

print("Game retains its concrete WGPU renderer; control/performance diagnostics, standard F3 and Android SmartF3 identity/present-mode/lightmap/indirect/timing consumers, debug/status and shader-pack capabilities dispatch through GameRendererBackend; GLES2 hides the zero placeholder and exposes only its last valid cached CPU lightmap, shader packs fail closed before GPU work, and Loading-to-Game remains fail-closed.")
