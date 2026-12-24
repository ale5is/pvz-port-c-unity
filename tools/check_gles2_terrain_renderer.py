#!/usr/bin/env python3
"""Static ABI and draw-path checks for the native GLES2 terrain renderer."""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1]).resolve()
header = (root / "gles2_terrain_renderer.h").read_text(encoding="utf-8")
weather_header = (root / "gles2_weather_renderer.h").read_text(encoding="utf-8")
source = (root / "gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
mesh_bounds = (root / "gles2_mesh_bounds.h").read_text(encoding="utf-8")
adapter_header = (root / "horizon_terrain_adapter.h").read_text(encoding="utf-8")
adapter_source = (root / "horizon_terrain_adapter.cpp").read_text(encoding="utf-8")
cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
native_host = (root / "native_hud.cpp").read_text(encoding="utf-8")
bridge_header = (root / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
bridge_source = (root / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
hud_header = (root / "gles2_hud_renderer.h").read_text(encoding="utf-8")
hud_source = (root / "gles2_hud_renderer.cpp").read_text(encoding="utf-8")
hud_runs = (root / "gles2_hud_runs.h").read_text(encoding="utf-8")
repo_root = Path(__file__).resolve().parents[1]
hud_adapter = (repo_root / "patches/horizon-078/gles2-hud-adapter.py").read_text(encoding="utf-8")
android_build_patch = (repo_root / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
terrain_adapter_patch = (repo_root / "patches/horizon-078/gles2-terrain-adapter.py").read_text(encoding="utf-8")
frame_abi_patch = (repo_root / "patches/horizon-078/renderer-frame-v1-abi.py").read_text(encoding="utf-8")
game_backend_patch = (repo_root / "patches/horizon-078/renderer-gles2-game-backend.py").read_text(encoding="utf-8")
glint_phase_header = (root / "gles2_glint_phase.h").read_text(encoding="utf-8")
glint_phase_test = (repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_glint_phase_test.cpp").read_text(encoding="utf-8")
portal_contract_header = (root / "gles2_end_portal_contract.h").read_text(encoding="utf-8")
portal_contract_test = (repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_end_portal_contract_test.cpp").read_text(encoding="utf-8")
energy_swirl_header = (root / "gles2_energy_swirl_contract.h").read_text(encoding="utf-8")
energy_swirl_test = (repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_energy_swirl_contract_test.cpp").read_text(encoding="utf-8")
terrain_partition = (root / "gles2_terrain_partition.h").read_text(encoding="utf-8")
terrain_partition_test = (repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_terrain_partition_test.cpp").read_text(encoding="utf-8")
pinned_sides = (repo_root / "upstream/horizon-078/crates/horizon-client-render/src/mesher/sides.rs").read_text(encoding="utf-8")
pinned_gfx = (repo_root / "upstream/horizon-078/crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
pinned_entity_shader = (repo_root / "upstream/horizon-078/crates/horizon-client-render/src/entity.wgsl").read_text(encoding="utf-8")
native_weather = (repo_root / "upstream/horizon-078/crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")

portal_shader_block = source.split("vec3 portal_color(int index)", 1)[1].split("\n}", 1)[0]
portal_reference_block = pinned_entity_shader.split("const PORTAL_COLORS", 1)[1].split(");", 1)[0]
native_portal_colors = [tuple(float(value.strip()) for value in item.split(","))
                        for item in re.findall(r"if \(index == \d+\) return vec3\(([^)]+)\)", portal_shader_block)]
pinned_portal_colors = [tuple(float(value.strip()) for value in item.split(","))
                        for item in re.findall(r"vec3\(([^)]+)\)", portal_reference_block)]
if len(pinned_portal_colors) != 16 or native_portal_colors != pinned_portal_colors:
    raise SystemExit("FAIL: GLES2 End portal layer colours must match all 16 pinned upstream WGSL values in order")
print("PASS: GLES2 End portal colours match all 16 pinned upstream WGSL layers")

for label, candidate, markers in [
    ("renderer context-loss abandonment", header, ("void abandon_context() noexcept;",)),
    ("C++ weather vertex ABI", weather_header, (
        "struct Gles2WeatherVertex", "float light_color[4];",
        "offsetof(Gles2WeatherVertex, light_color) == 40",
        "sizeof(Gles2WeatherVertex) == 56",
    )),
    ("Rust/C++ weather vertex ABI and dynamic-light sampling", native_weather, (
        "pub light_color: [f32; 4],",
        "std::mem::size_of::<Gles2WeatherVertex>() == 56",
        "std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40",
        "fn weather_vertex_light_color(",
        "dynamic_light::level_at(position, dynamic_lights)",
        "lightmap: &[u8; 16 * 16 * 4]",
        "light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?",
    )),
    ("Frame v1 field-44 terrain dynamic-light shader and bridge", header + source + bridge_header + bridge_source + android_build_patch, (
        "kMaxDynamicLights = 16",
        "decode_gles2_dynamic_light_records(",
        "dynamic_lights_are_valid(&frame_dynamic_lights)",
        "set_dynamic_lights(const float* records, std::size_t count)",
        "u_dynamic_light_count",
        "u_dynamic_lights[16]",
        "native_dynamic_block_light(vec3 camera_relative_position)",
        "light.w - length(camera_relative_position - light.xyz)",
        "v_light.y = max(v_light.y, native_dynamic_block_light(camera_relative_position));",
        "if (u_direct_uv < 0.5)",
        "glUniform4fv(uniforms.dynamic_lights",
        "pavo_gles2_set_dynamic_lights",
        "self.renderer.set_dynamic_lights(&frame_dynamic_lights)?;",
    )),
    ("renderer split terrain phases", header, (
        "float max_section_distance, std::uint64_t chunk_fade_ms,\n                       std::int32_t world_min_y,\n                       const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,\n                       bool apply_visibility,\n                       bool draw_solid, bool draw_translucent);",
    )),
    ("native bridge split terrain phases", bridge_header, (
        "float max_section_distance, std::uint64_t chunk_fade_ms,\n    std::int32_t world_min_y,\n    const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,\n    int apply_visibility,\n    int draw_solid, int draw_translucent);",
    )),
    ("native bridge split terrain dispatch", bridge_source, (
        "draw_solid != 0, draw_translucent != 0",
    )),
    ("renderer item-glint API", header, (
        "GLuint item_glint_texture, GLuint armor_glint_texture,\n                           float glint_alpha, float glint_ticks,",
        "GLint item_glint = -1;",
        "GLint armor_glint = -1;",
        "GLint glint_offset_u = -1;",
        "GLint glint_offset_v = -1;",
        "GLint glint_alpha = -1;",
    )),
    ("HUD item-glint texture ownership", hud_header, ("GLuint glint_texture() const { return glint_texture_; }",)),
    ("HUD armor-glint texture ownership", hud_header, ("GLuint glint_armor_texture() const { return glint_armor_texture_; }",)),
    ("HUD run coverage header is copied and tracked by the Android build patcher", android_build_patch, (
        '"gles2_hud_runs.h"',
        'Could not uniquely add the HUD run header to the Cargo rerun list',
    )),
    ("HUD armor-glint, crosshair and screen-effects program lifecycle", hud_source, ("upload_texture(&glint_armor_texture_, glint_armor_rgba", "glint_armor_width, glint_armor_height, GL_REPEAT", "if (glint_armor_texture_) glDeleteTextures(1, &glint_armor_texture_);", "if (crosshair_program_) glDeleteProgram(crosshair_program_);", "if (screen_program_) glDeleteProgram(screen_program_);", "void Gles2HudRenderer::abandon_context() noexcept", "vertex_buffer_ = screen_vertex_buffer_ = atlas_texture_ = glint_texture_ = glint_armor_texture_ = program_ = crosshair_program_ = portal_program_ = screen_program_ = 0;")),
    ("HUD armor-glint initialization rollback and draw preflight", hud_source, (
        "if (program_ || crosshair_program_ || portal_program_ || screen_program_ || vertex_buffer_ || screen_vertex_buffer_ || atlas_texture_ || glint_texture_ || glint_armor_texture_)",
        "const auto fail_after_cleanup = [this]()",
        "const std::string failure = error_;",
        "release();",
        "error_ = failure;",
        "!program_ || !crosshair_program_ || !portal_program_ || !vertex_buffer_ || !atlas_texture_ || !glint_texture_ || !glint_armor_texture_",
    )),
    ("CPU armor-glint scroll phase helper and tests", glint_phase_header + glint_phase_test, (
        "inline float normalized_glint_phase(float ticks, float period) noexcept",
        "std::fmod(static_cast<double>(ticks), static_cast<double>(period))",
        "std::nextafter(1.0f, 0.0f)",
        "std::numeric_limits<float>::denorm_min()",
        "normalized_glint_phase(55000.0f, 110000.0f)",
        "normalized_glint_phase(-7500.0f, 30000.0f)",
        "normalized_glint_phase(ticks + 330000.0f, 110000.0f)",
    )),
    ("CPU End portal projection/time/atlas contract and tests", portal_contract_header + portal_contract_test, (
        "inline bool valid_time(float shader_game_time)",
        "inline bool valid_sprites(const float* rects)",
        "inline int layer_count(float overlay)",
        "inline Vec2 sample_uv(const float rect[4], const Vec4& projected)",
        "inline Vec4 portal_layer(const Vec4& p, float layer, float shader_game_time)",
        "std::fmod(layer * layer * 2.0f + layer * 18.0f, 360.0f)",
        "const float k = (4.5f - layer / 4.0f) * 2.0f;",
        "x += 17.0f / layer * p.w;",
        "y += (2.0f + layer / 1.5f) * (shader_game_time * 1.5f) * p.w;",
        "return {0.5f * x + 0.25f * p.w, 0.5f * y + 0.25f * p.w, p.z, p.w};",
        "assert(layer_count(9.0f) == 15)",
        "assert(layer_count(10.0f) == 16)",
        "assert(!valid_sprites(invalid.data()))",
        "assert(std::fabs(layer16.x - 1.3017873f) < 0.0001f)",
    )),
    ("CPU EnergySwirlLayer packed atlas contract and tests", energy_swirl_header + energy_swirl_test, (
        "inline Vec2 unpack_u16_pair(std::uint32_t packed)",
        "inline bool valid_sprite_rect(Vec2 origin, std::uint32_t packed_size",
        "inline Vec2 sample_uv(Vec2 uv, Vec2 origin, std::uint32_t packed_size",
        "std::floor(fract(uv.x) * extent_x)",
        "std::floor(fract(uv.y) * extent_y)",
        "assert(valid_sprite_rect(origin, size, 1024, 512))",
        "assert(!valid_sprite_rect(0xfffffff0u, size, 1024, 512))",
    )),
    ("End portal Rust/C++ bridge ABI", bridge_header + bridge_source, (
        "const float end_portal_sprites[8], float shader_game_time",
        "false, false, false, nullptr, end_portal_sprites, shader_game_time",
    )),
    ("HUD adapter armor-glint image", hud_adapter, (
        "pub glint_armor_rgba: &'a [u8],",
        "glint_armor_rgba: &atlas.glint_armor.0,",
    )),
    ("Rust Frame v1 entity-wire decoding", android_build_patch + frame_abi_patch, (
        "decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)",
        "decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)",
        "horizon_client_render::gles2_frame_v1::decode_entity_vertices(bytes, field.element_count)",
        "horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)",
        "entity_vertex_decoder_round_trips_the_complete_wire_record",
        "dynamic_light_decoder_rejects_more_than_the_native_sixteen_light_limit",
        "decode_frame_v1_f32(native_frame_fields.field(36)?, 36)",
        "decode_frame_v1_f32(native_frame_fields.field(37)?, 37)",
        "decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)",
        "decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)",
        "decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)",
        "decode_frame_v1_f32(native_frame_fields.field(13)?, 13)",
        "decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)",
        "decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)",
        "decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)",
        "decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)",
        "decode_frame_v1_sky(native_frame_fields.field(10)?, 10)",
        "decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)",
        "decode_frame_v1_f32(native_frame_fields.field(65)?, 65)",
        "decode_frame_v1_f32(native_frame_fields.field(66)?, 66)",
        "decode_frame_v1_f32(native_frame_fields.field(67)?, 67)",
        "let frame_lightmap = horizon_client_render::gles2_lightmap::build(",
        "decode_frame_v1_weather_vertices_into(",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "let resolved_frame_fog = native_frame_fog(",
        "let native_fog_range = resolved_frame_fog.range;",
        "let native_fog_color = resolved_frame_fog.color;",
        "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
        "frame_v1_optional_f32x4_decoder_preserves_absent_and_present_values",
        "pub fn decode_optional_f32x2(",
        "pub fn decode_f32x3(",
        "pub fn decode_optional_fogdata(",
        "fog_wire_decoders_preserve_optional_and_fixed_values",
        "fog_wire_decoders_reject_bad_lengths_and_non_finite_values",
        "pub fn decode_f32x2(",
        "pub fn decode_sky_v1(",
        "sky_v1_decoder_maps_all_32_values_to_the_upstream_sky_record",
        "sky_v1_and_f32x2_decoders_reject_bad_lengths_and_non_finite_values",
        "decode_frame_v1_f32(native_frame_fields.field(36)?, 36)",
        "decode_frame_v1_f32(native_frame_fields.field(37)?, 37)",
        "decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)",
        "decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)",
        "decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)",
        "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
        "frame_v1_optional_f32x4_decoder_preserves_absent_and_present_values",
    )),
    ("Rust entity armor-glint routing", android_build_patch, (
        "if !overlay_filter.is_empty() && !overlay_filter.contains(&((quad[0].layer & 0xffff) as u16))",
        "copy_entity_vertices_filtered_into(&source, &[], &mut output, &[0, 7, 8, 9, 10, 36, 6])",
        "&frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[0, 1, 5, 6, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36]",
        "entity_converter_filters_supported_material_runs_without_reordering_quads",
        "[0u32, 35, 14, 13, 15, 7, 8, 9, 10, 32, 33, 36, 0, 6]",
        "assert_eq!(output[18].opaque_layer, 9.0);",
        "assert_eq!(output[24].opaque_layer, 10.0);",
        "assert_eq!(output[30].opaque_layer, 36.0);",
        "assert_eq!(output[42].opaque_layer, 6.0);",
        "entity_converter_rejects_non_finite_dynamic_light_sources",
        "assert!(!dynamic_lights_are_finite(&invalid));",
        "frame_glint_alpha, frame_glint_ticks",
    )),
    ("Frame v1 entity payload finite preflight", android_build_patch, (
        "pub(crate) fn entity_vertices_are_finite(",
        "vertex.pos.iter().chain(vertex.uv.iter()).chain(vertex.glint_uv.iter())",
        "Frame v1 {pass} contain non-finite position, UV, or glint data before GLES2 frame clear",
        "pub(crate) fn dynamic_lights_are_finite(source: &[[f32; 4]]) -> bool",
    "Frame v1 dynamic lights must contain at most 16 finite positions with integer levels 1..=15 before GLES2 frame work",
        "vertex.pos.iter().all(|value| value.is_finite())",
        '("entities", frame_entities.as_slice()),',
        '("additive entities", frame_additive.as_slice()),',
        '("see-through entities", frame_see_through.as_slice()),',
        '("celestial entities", frame_celestial.as_slice()),',
        '("first-person hand", frame_hand.as_slice()),',
        "end_portal_contract_requires_two_valid_atlas_sprites_and_position_only_quads",
        "non_finite_position[2].pos[1] = f32::NAN;",
        "assert!(!end_portal_layers_supported(&non_finite_position));",
    )),
    ("renderer context-loss abandonment implementation", source, (
        "void Gles2TerrainRenderer::abandon_context() noexcept",
        "sections_.clear();",
        "owner_thread_set_ = false;",
    )),
    ("native bridge context-loss ABI", bridge_header, ("void pavo_gles2_abandon(PavoGles2Handle* handle);",)),
    ("native bridge context-loss ABI implementation", bridge_source, (
        'extern "C" void pavo_gles2_abandon(PavoGles2Handle* handle)',
        "handle->renderer.abandon_context();",
        "handle->hud_renderer.abandon_context();",
        "handle->initialized = false;",
    )),
    ("native bridge entity-pass ABI", bridge_header, ("int see_through, int polygon_offset, int water_mask, int entity_shadow, int translucent_item, int nether_lighting,\n    const float end_portal_sprites[8], float shader_game_time);", "float glint_alpha, float glint_ticks, int additive,")),
    ("native bridge entity-pass ABI implementation", bridge_source, (
        "int see_through, int polygon_offset, int water_mask, int entity_shadow, int translucent_item, int nether_lighting,\n    const float end_portal_sprites[8], float shader_game_time)",
        "entity_shadow != 0, translucent_item != 0, nether_lighting != 0,\n            false, false, false, nullptr, end_portal_sprites, shader_game_time",
        "handle->hud_renderer.glint_texture()",
        "handle->hud_renderer.glint_armor_texture()",
        "float glint_alpha",
        "float glint_ticks",
    )),
    ("native bridge EnergySwirlLayer precision query", bridge_header + bridge_source, (
        "pavo_gles2_supports_energy_swirl(PavoGles2Handle* handle, int atlas_width, int atlas_height)",
        "handle->renderer.supports_energy_swirl(atlas_width, atlas_height) ? 1 : 0",
    )),
    ("native bridge partial-initialization cleanup", bridge_source, (
        "void pavo_gles2_destroy(PavoGles2Handle* handle)",
        "handle->renderer.release();",
        "handle->hud_renderer.release();",
        "if (!handle->renderer.initialize(",
        "set_error(handle, handle->renderer.last_error());\n        handle->renderer.release();\n        handle->atlas = {};",
    )),
    ("Rust EGL context-loss recovery", android_build_patch, (
        "fn pavo_gles2_abandon(handle: *mut c_void);",
        "pub(crate) fn abandon(&mut self)",
        "abandoned: bool",
        "self.abandoned = true",
        "self.renderer.abandon();",
        "self.renderer = super::gles2_native::Backend::new()?;",
    )),
    ("Rust entity material-pass ABI and filtered conversion", android_build_patch, (
        "glint_alpha: f32, glint_ticks: f32, additive: i32, see_through: i32, polygon_offset: i32, water_mask: i32, entity_shadow: i32, translucent_item: i32, nether_lighting: i32,",
        "polygon_offset: bool,",
        "water_mask: bool,",
        "entity_shadow: bool,",
        "i32::from(polygon_offset)",
        "i32::from(water_mask)",
        "i32::from(entity_shadow)",
        "i32::from(translucent_item)",
        "pub(crate) fn copy_entity_vertices_filtered_into(",
        "pub(crate) fn energy_swirl_layers_supported(",
        "let packed_uv_metadata = crumbling || energy_swirl || beacon;",
        "if energy_swirl && overlay_filter.is_empty()",
        "energy_swirl_contract_preserves_packed_sprite_origin_and_size",
        "if has_energy_swirl && !self.renderer.supports_energy_swirl(",
        "&frame_entities, &[], &mut self.entity_scratch, &[34]",
        "EnergySwirlLayer is a separate unlit ONE/ONE pass",
        "fn entity_converter_filters_supported_material_runs_without_reordering_quads()",
        "fn entity_converter_preserves_armor_glint_uv_when_filtered()",
        "overlay_filter: &[u16]",
        "!overlay_filter.is_empty() && !overlay_filter.contains(&((quad[0].layer & 0xffff) as u16))",
        "&[0, 7, 8, 9, 10, 36, 6]",
        "end_portal_layers_supported(&frame_entities)",
        "end_portal_sprites_supported(",
        "shader_game_time_supported(frame_shader_game_time)",
        "frame_end_portal_sprites, frame_shader_game_time",
        "&[35]",
        "&[13]",
        "&[14]",
        "&[15]",
        "&[32, 33]",
        "&[14]",
        "glint_alpha: f32",
        "frame_glint_alpha",
        "frame_glint_ticks",
        "frame.glint_armor_rgba",
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
    )),
    ("Rust Game backend frame fade ABI", game_backend_patch, (
        "frame_section_distance, chunk_fade_ms, true, false",
        "frame_section_distance, chunk_fade_ms, false, true",
    )),
]:
    missing_markers = [item for item in markers if item not in candidate]
    if missing_markers:
        raise SystemExit(f"FAIL: {label}: missing {missing_markers}")
frame_start = android_build_patch.find("pub(crate) fn render_terrain_and_hud(")
frame_end = android_build_patch.find("pub(crate) fn update_lightmap(", frame_start)
if frame_start < 0 or frame_end < 0:
    raise SystemExit("FAIL: cannot isolate generated GLES2 Frame v1 transaction for pre-clear validation")
frame_source = android_build_patch[frame_start:frame_end]
preclear_contract = (
    "energy_swirl_layers_supported(\n            frame.entities, frame_hud.atlas_width, frame_hud.atlas_height,\n        )",
    "let frame_entities = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)?;",
    "if has_energy_swirl && !self.renderer.supports_energy_swirl(",
    "end_portal_layers_supported(&frame_entities)",
    "let frame_hand = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(54)?, 54)?;",
    "if !super::gles2_native::entity_vertices_are_finite(vertices)",
    "let frame_dynamic_lights = super::gles2_native::decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)?;",
    "if !super::gles2_native::dynamic_lights_are_valid(&frame_dynamic_lights)",
    "self.begin_frame(generation, frame_clear)?",
)
preclear_offsets = [frame_source.find(marker) for marker in preclear_contract]
if any(offset < 0 for offset in preclear_offsets) or preclear_offsets != sorted(preclear_offsets):
    raise SystemExit("FAIL: portal, entity payload and dynamic-light count/level checks must all run before GLES2 begin_frame clears the back buffer")
print("PASS: portal/entity/dynamic-light validation is ordered before GLES2 frame clear")
lightning_pass_at = frame_source.find("if !self.lightning_scratch.is_empty()")
energy_swirl_pass_at = frame_source.find("// EnergySwirlLayer is a separate unlit ONE/ONE pass")
additive_pass_at = frame_source.find("// Ordinary additive entities follow the vanilla energy-swirl pass.")
if min(lightning_pass_at, energy_swirl_pass_at, additive_pass_at) < 0 or not lightning_pass_at < energy_swirl_pass_at < additive_pass_at:
    raise SystemExit("FAIL: GLES2 entity pass order must match WGPU lightning -> EnergySwirlLayer -> additive")
print("PASS: WGPU lightning/EnergySwirlLayer/additive entity order is preserved")
print("PASS: EGL context loss abandons stale GL names before creating the replacement backend")

error_clears = re.findall(r"error_\[0\]\s*=\s*'([^']*)';", source)
if not error_clears or any(value != r"\0" for value in error_clears):
    raise SystemExit("FAIL: renderer error buffers must be cleared with the single-character NUL literal")

required_header = [
    "thread that owns the current EGL context",
    "std::thread::id owner_thread_",
    "bool owner_thread_set_ = false;",
    "bool bind_or_check_owner_thread(const char* operation);",
    "bool check_owner_thread(const char* operation);",
    "struct UniformLocations",
    "UniformLocations opaque_uniforms_",
    "UniformLocations solid_uniforms_",
    "UniformLocations translucent_uniforms_",
    "bool upload_section(",
    "bool update_atlas_layer(std::uint32_t layer",
    "bool use_solid_ranges = false",
    "bool set_section_solid_ranges(",
    "float center_y = 8.0f;",
    "bool has_solid_ranges = false;",
    "GLuint opaque_vbo = 0;",
    "GLuint cutout_vbo = 0;",
    "GLsizei opaque_count = 0;",
    "GLsizei cutout_count = 0;",
    "bool partitioned_solid = false;",
    "std::vector<std::pair<GLint, GLsizei>> opaque_ranges;",
    "std::vector<std::pair<GLint, GLsizei>> cutout_ranges;",
    "void remove_section(",
    "void remove_column(",
    "void draw_sections(",
    "float max_section_distance, std::uint64_t chunk_fade_ms,\n                       std::int32_t world_min_y,\n                       const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,\n                       bool apply_visibility,\n                       bool draw_solid, bool draw_translucent",
    "std::map<std::array<std::int32_t, 3>, SectionBuffers> sections_",
    "section_count() const",
    "offsetof(Gles2TerrainVertex, position) == 0",
    "offsetof(Gles2TerrainVertex, uv) == 12",
    "offsetof(Gles2TerrainVertex, atlas_origin) == 20",
    "offsetof(Gles2TerrainVertex, atlas_scale) == 28",
    "offsetof(Gles2TerrainVertex, color) == 36",
    "offsetof(Gles2TerrainVertex, emission) == 40",
    "offsetof(Gles2TerrainVertex, material_flags) == 41",
    "offsetof(Gles2TerrainVertex, light) == 42",
    "offsetof(Gles2TerrainVertex, opaque_layer) == 44",
    "offsetof(Gles2TerrainVertex, entity_tier) == 48",
    "offsetof(Gles2TerrainVertex, glint_uv) == 52",
    "sizeof(Gles2TerrainVertex) == 60",
    "GLuint entity_vbo_ = 0;",
    "std::size_t entity_vbo_capacity_bytes_ = 0;",
    "kMaximumResidentTerrainVboBytes = 32u * 1024u * 1024u",
    "kMaximumTerrainVboReplacementPeakBytes = 48u * 1024u * 1024u",
    "GLuint water_mask_program_ = 0;",
    "UniformLocations water_mask_uniforms_;",
    "GLuint entity_shadow_program_ = 0;",
    "UniformLocations entity_shadow_uniforms_;",
    "GLuint energy_swirl_program_ = 0;",
    "UniformLocations energy_swirl_uniforms_;",
    "bool additive = false, bool see_through = false,\n                           bool polygon_offset = false, bool water_mask = false,\n                           bool entity_shadow = false,",
]
required_source = [
    "class TextureUploadState",
    "glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active_texture_)",
    "glGetIntegerv(GL_UNPACK_ALIGNMENT, &previous_unpack_alignment_)",
    "glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous_texture_binding_)",
    "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(previous_texture_binding_))",
    "glPixelStorei(GL_UNPACK_ALIGNMENT, previous_unpack_alignment_)",
    "bool has_gl_extension(const char* extensions, const char* extension)",
    "std::strchr(extension, ' ')",
    "match == extensions || match[-1] == ' '",
    "const bool right_boundary = next == '\\0' || next == ' ';",
    "has_gl_extension(extensions, \"GL_OES_standard_derivatives\")",
    "#version 100",
    "glBindAttribLocation(program, 0, \"a_position\")",
    "glBindAttribLocation(program, 7, \"a_material\")",
    "GL_UNSIGNED_BYTE, GL_TRUE, stride",
    "offsetof(Gles2TerrainVertex, color)",
    "offsetof(Gles2TerrainVertex, light)",
    "offsetof(Gles2TerrainVertex, emission)",
    "glBufferData(GL_ARRAY_BUFFER",
    "class ArrayBufferUploadState",
    "glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode_)",
    "glGetIntegerv(GL_FRONT_FACE, &front_face_)",
    "glFrontFace(static_cast<GLenum>(front_face_))",
    "glActiveTexture(GL_TEXTURE2)",
    "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture2_)",
    "glActiveTexture(GL_TEXTURE3)",
    "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_)",
    "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture3_))",
    "glActiveTexture(static_cast<GLenum>(active_texture_))",
    "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture2_))",
    "uniform sampler2D u_glint_item;",
    "uniform float u_glint_alpha;",
    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_glint_uv;\n#else\nvarying mediump vec2 v_glint_uv;\n#endif",
    "uniform float u_crumbling;",
    "uniform vec2 u_crumbling_sprite;",
    "CRUMBLING_UV_BEGIN",
    "floor(fract(v_uv) * extent)",
    "glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO)",
    "texture2D(u_glint_item, v_glint_uv)",
    "uniform sampler2D u_glint_armor;",
    "uniform float u_glint_offset_u;",
    "uniform float u_glint_offset_v;",
    "overlay == 36.0",
    "scaled.x * c - scaled.y * sn - u_glint_offset_u",
    "scaled.x * sn + scaled.y * c + u_glint_offset_v",
    "float angle = 0.17453292;",
    "vec2 scaled = v_glint_uv * 0.16;",
    "glActiveTexture(GL_TEXTURE3)",
    "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_)",
    "texture2D(u_glint_armor, armor_uv)",
    "glUniform1i(uniforms.armor_glint, 3)",
    '#include "gles2_glint_phase.h"',
    "normalized_glint_phase(glint_ticks, 110000.0f)",
    "normalized_glint_phase(glint_ticks, 30000.0f)",
    "uniform sampler2D u_glint_armor;",
    "uniform float u_glint_offset_u;",
        "uniform float u_glint_offset_v;",
    "glActiveTexture(GL_TEXTURE3)",
    "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_)",
    "texture2D(u_glint_armor, armor_uv)",
    "scaled.x * c - scaled.y * sn - u_glint_offset_u",
        "scaled.x * sn + scaled.y * c + u_glint_offset_v",
    "u_glint_offset_v",
    "color.rgb += glint.rgb * glint.rgb;",
    "color.a = max(color.a, u_glint_alpha);",
    "uniforms->item_glint = glGetUniformLocation(program, \"u_glint_item\");",
    "uniforms->glint_alpha = glGetUniformLocation(program, \"u_glint_alpha\");",
    "uniforms->armor_glint = glGetUniformLocation(program, \"u_glint_armor\");",
    "uniforms->glint_offset_u = glGetUniformLocation(program, \"u_glint_offset_u\");",
        "uniforms->glint_offset_v = glGetUniformLocation(program, \"u_glint_offset_v\");",
    "glUniform1f(uniforms.glint_offset_u, glint_offset_u)",
    "glUniform1f(uniforms.glint_offset_v, glint_offset_v)",
    "!item_glint_texture || !armor_glint_texture",
    "glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &polygon_offset_factor_)",
    "glGetFloatv(GL_POLYGON_OFFSET_UNITS, &polygon_offset_units_)",
    "glPolygonOffset(polygon_offset_factor_, polygon_offset_units_)",
    "glCullFace(static_cast<GLenum>(cull_mode_))",
    "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
    "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
    "glColorMask(!water_mask, !water_mask, !water_mask, !water_mask);",
    "const GLuint entity_program = water_mask ? water_mask_program_ :",
    "(entity_shadow ? entity_shadow_program_ :\n             (has_energy_swirl ? energy_swirl_program_ : translucent_program_));",
    "bool Gles2TerrainRenderer::supports_energy_swirl(int atlas_width, int atlas_height) const",
    "fragment_highp_available_ || (atlas_width <= 512 && atlas_height <= 512)",
    "pavo::gles2_energy_swirl::valid_sprite_rect(",
    "glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ONE, GL_ONE)",
    "const char* kEnergySwirlFragmentShader = R\"GLSL(#version 100",
    "energy_swirl_program_ = link_program(energy_swirl_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));",
    "if (energy_swirl_program_) glDeleteProgram(energy_swirl_program_);",
    "energy_swirl_program_ = 0;",
    "if (polygon_offset || entity_shadow || crumbling)",
    "glPolygonOffset(1.0f, 10.0f);",
    "const char* kWaterMaskFragmentShader = R\"GLSL(#version 100",
    "const char* kEntityShadowFragmentShader = R\"GLSL(#version 100",
    "entity_shadow_program_ = link_program(entity_shadow_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));",
    "if (entity_shadow_program_) glDeleteProgram(entity_shadow_program_);",
    "entity_shadow_program_ = 0;",
    "gl_FragColor = vec4(0.0);",
    "water_mask_program_ = link_program(water_mask_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));",
    "if (water_mask_program_) glDeleteProgram(water_mask_program_);",
    "water_mask_program_ = 0;",
    "glCullFace(GL_BACK);",
    "glEnable(GL_POLYGON_OFFSET_FILL);",
    "glPolygonOffset(1.0f, 10.0f);",
    "glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer_binding_)",
    "glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer_binding_))",
    "bool Gles2TerrainRenderer::cache_uniforms",
    'uniforms->mvp = glGetUniformLocation(program, "u_mvp")',
    "draw_buffer_range(solid_program_, solid_uniforms_",
    "draw_buffer_range(translucent_program_, translucent_uniforms_",
    "bool Gles2TerrainRenderer::draw_entity_batch(",
    "const float end_portal_sprites[8], float shader_game_time)",
    "uniform vec4 u_end_portal_sprites[2];",
    "uniform float u_shader_game_time;",
    "vec3 portal_color(int index)",
    "vec3 portal_sample(vec4 rect, vec4 projected)",
    "vec4 portal_layer(vec4 p, float layer)",
    "radians(mod(layer * layer * 2.0 + layer * 18.0, 360.0))",
    "float layers = overlay == 9.0 ? 15.0 : 16.0;",
    "if (u_direct_uv > 0.5 && (overlay == 9.0 || overlay == 10.0))",
    "v_local = u_direct_uv > 0.5",
    "!gles2_end_portal::valid_sprites(end_portal_sprites)",
    "!gles2_end_portal::valid_time(shader_game_time)",
    "vertex.opaque_layer - expected_overlay",
    "vertex.color[0] != 0",
    "glUniform4fv(uniforms.end_portal_sprites, 2, end_portal_sprites)",
    "glUniform1f(uniforms.shader_game_time, shader_game_time)",
    "portal_sprites_active != portal_time_active",
    "translucent_uniforms_.end_portal_sprites < 0 || translucent_uniforms_.shader_game_time < 0",
    "glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices)",
    "entity_vbo_capacity_bytes_",
    "glBufferData(GL_ARRAY_BUFFER,",
    "glActiveTexture(GL_TEXTURE1)",
    "glBufferData(GL_ARRAY_BUFFER",
    "(count % 3) != 0",
    "Terrain vertex count must be a triangle list",
    "glDrawArrays(GL_TRIANGLES, first, count)",
    "Solid side range",
    "range.first, range.second",
    "index <= 7",
    "glEnableVertexAttribArray(7)",
    "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
    "glDepthMask(GL_FALSE)",
    "glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)",
    "v_material.x * 119.0",
    "kMaximumResidentSections = 512",
    "terrain_vbo_replacement_peak_within_budget(",
    "previous_bytes > resident_bytes_",
    "replacement_bytes > kMaximumResidentBytes - retained_bytes",
    "GLES2 section VBO replacement peak exceeds the 48 MiB old+new budget",
    "temporary plus resident VBO budget exceeded",
    "resident_bytes_ = retained_bytes + replacement_bytes",
    "Incoming %s side range",
    "replacement.has_solid_ranges = use_solid_ranges",
    "replacement.partitioned_solid = partitioned",
    "replacement.opaque_ranges = std::move(opaque_ranges)",
    "replacement.cutout_ranges = std::move(cutout_ranges)",
    "resident_bytes_ = retained_bytes + replacement_bytes",
    "resident_bytes_ -= it->second.byte_size",
    "resident_bytes_ = 0",
    "sections_.try_emplace(section_key)",
    "existing->second = std::move(replacement)",
    "Not enough memory to register the resident GLES2 section",
    "Resident GLES2 section table exceeds its allocation limit",
    "void Gles2TerrainRenderer::remove_section",
    "void Gles2TerrainRenderer::remove_column",
    "void Gles2TerrainRenderer::draw_sections",
    "if (draw_solid)",
    "if (draw_translucent)",
    "const GLenum draw_error = glGetError();",
    "Terrain draw failed (GL 0x%x)",
    "for (const auto& entry : lods_)",
    "entry.first[0]) * tile_size",
    "entry.first[1]) * tile_size",
    "gles2_terrain_mesh_center_y(",
    "origin[1] + entry.second.center_y - camera_position[1]",
    "visible.reserve(visible_capacity_needed)",
    "std::sort(visible.begin()",
    "distance_squared > max_section_distance_squared",
    "clear_sections();",
    "Gles2TerrainRenderer::bind_or_check_owner_thread",
    "Gles2TerrainRenderer::check_owner_thread",
    "std::this_thread::get_id()",
    "must run on the EGL context owner thread",
    "requires initialize() on the EGL context owner thread",
    "if (!check_owner_thread(\"upload_solid\")) return false;",
    "if (!check_owner_thread(\"upload_translucent\")) return false;",
    "if (!check_owner_thread(\"update_atlas_layer\")) return false;",
    "if (!check_owner_thread(\"upload_section\")) return false;",
    "if (!check_owner_thread(\"set_section_solid_ranges\")) return false;",
    "if (!check_owner_thread(\"remove_section\")) return;",
    "if (!check_owner_thread(\"remove_column\")) return;",
    "if (!check_owner_thread(\"clear_sections\")) return;",
    "if (!check_owner_thread(\"draw_sections\")) return;",
    "if (!check_owner_thread(\"draw\")) return;",
    "if (!check_owner_thread(\"release\")) return;",
    "if (!bind_or_check_owner_thread(\"initialize\")) return false;",
]
required_atlas_contract = [
    "if (sprite_size <= 0 || sprite_size > atlas_width || sprite_size > atlas_height",
    "Invalid atlas/lightmap pixels, dimensions, or sprite size",
    "rgba_byte_size(atlas_width, atlas_height, &atlas_bytes)",
    "rgba_byte_size(lightmap_width, lightmap_height, &lightmap_bytes)",
    "GLsizeiptr",
    "GL_LINEAR",
    "GL_FRAGMENT_PRECISION_HIGH",
]
if "atlas_width % sprite_size" in source or "atlas_height % sprite_size" in source:
    raise SystemExit("FAIL: renderer: gutter-packed atlas dimensions must not be required to divide by sprite size")
atlas_update_start = source.index("bool Gles2TerrainRenderer::update_atlas_layer(")
atlas_update_end = source.index("\nbool Gles2TerrainRenderer::prepare_crumbling_atlas(", atlas_update_start)
atlas_update_body = source[atlas_update_start:atlas_update_end]
if "TextureUploadState upload_state(GL_TEXTURE0);" not in atlas_update_body:
    raise SystemExit("FAIL: animated atlas upload must preserve prior GLES2 texture state")
if "glBindTexture(GL_TEXTURE_2D, 0);" in atlas_update_body or "glPixelStorei(GL_UNPACK_ALIGNMENT, 4);" in atlas_update_body:
    raise SystemExit("FAIL: animated atlas upload must not reset shared GL state to assumed defaults")
for item in [
    'if (!check_owner_thread("update_atlas_layer")) return false;',
    "byte_count != expected_bytes",
    "layer >= cell_count",
    "padded_cell.resize",
    "glTexSubImage2D(GL_TEXTURE_2D",
    "GL_UNPACK_ALIGNMENT, 1",
    "TextureUploadState upload_state(GL_TEXTURE0)",
]:
    if item not in atlas_update_body:
        raise SystemExit(f"FAIL: animated atlas update contract missing {item}")
if "glTexImage2D" in atlas_update_body:
    raise SystemExit("FAIL: animated atlas updates must replace one cell, not reallocate the full texture")
for marker in ("renderer.upload_section(", "renderer.draw_sections(invalid_mvp", "GLES2 section draw and invalid-parameter reporting passed"):
    if marker not in native_host:
        raise SystemExit(f"FAIL: native smoke test does not exercise {marker}")
if "const float fog_range[4] = {1.0f, 2.0f, 1.0f, 2.0f};" not in native_host:
    raise SystemExit("FAIL: native smoke test must provide both complete environmental/render-distance fog intervals")
for matrix in ("invalid_mvp", "mvp"):
    call = re.compile(
        rf"renderer\.draw_sections\({matrix},\s*section_camera_position,\s*fog_color,\s*fog_range,\s*"
        r"64\.0f,\s*600u,\s*0,\s*nullptr,\s*0,\s*false,\s*true,\s*true\);"
    )
    if not call.search(native_host):
        raise SystemExit(f"FAIL: native smoke test {matrix} draw must match the complete world-min-Y/visibility/solid/translucent ABI")
print("PASS: GLES2 section draw path and invalid-matrix error reporting")

if "renderer.update_atlas_layer(0, pixels.data(), pixels.size())" not in native_host:
    raise SystemExit("FAIL: native GLES2 render loop must exercise animated atlas cell updates")
if "next_animation_update = animation_now + std::chrono::milliseconds(500)" not in native_host:
    raise SystemExit("FAIL: animated atlas smoke test must be frame-time scheduled, not updated every draw")
if "create_animation_frame(animation_frame)" not in native_host:
    raise SystemExit("FAIL: animated atlas smoke test must alternate source frame pixels")
if "renderer.initialize(atlas.data(), 6, 6, lightmap.data(), 16, 16, 1)" not in native_host:
    raise SystemExit("FAIL: animated atlas smoke test must use a valid 2x2 grid of guttered 1px sprites")
print("PASS: GLES2 render loop animates a sprite by updating one atlas cell every 500ms")
if (16 + 2) % 16 == 0:
    raise SystemExit("FAIL: regression fixture must exercise a non-divisible gutter-packed atlas cell")
for item in required_atlas_contract:
    if item not in source:
        raise SystemExit(f"FAIL: renderer atlas contract missing {item}")
print("PASS: gutter-packed 18px cells are accepted for 16px source sprites")

if source.count("#ifdef GL_FRAGMENT_PRECISION_HIGH") != 5:
    raise SystemExit("FAIL: renderer: all five fragment shaders need GLES2 fragment highp fallback")
if "numeric_limits<GLsizeiptr>::max()" not in source:
    raise SystemExit("FAIL: renderer: VBO byte count must fit GLsizeiptr on 32-bit ARM")
if "upload_texture(&atlas_texture_, atlas_rgba, atlas_width, atlas_height, GL_LINEAR)" not in source:
    raise SystemExit("FAIL: renderer: guttered terrain atlas must use linear filtering")
if "rgba_byte_size" not in source or "max_size / (w * 4)" not in source:
    raise SystemExit("FAIL: renderer: RGBA texture allocation must use overflow-safe byte arithmetic")
draw_start = source.index("void Gles2TerrainRenderer::draw_buffer_range")
draw_end = source.index("void Gles2TerrainRenderer::draw(", draw_start)
if "glGetUniformLocation" in source[draw_start:draw_end]:
    raise SystemExit("FAIL: renderer: uniform locations must not be queried in the per-frame draw path")
if source.count("glGetUniformLocation(") != 31:
    raise SystemExit("FAIL: renderer: expected 31 cached uniform lookup call sites shared by the five GLES2 program variants")
for uniform, field in (("u_lod_fade_code", "lod_fade_code"), ("u_lod_level", "lod_level"),
                       ("u_section_visibility", "section_visibility"), ("u_celestial", "celestial"),
                       ("u_crumbling", "crumbling"), ("u_crumbling_sprite", "crumbling_sprite"),
                       ("u_colored_light_count", "colored_light_count"),
                       ("u_colored_light_position_radius[0]", "colored_light_position_radius"),
                       ("u_colored_light_color_intensity[0]", "colored_light_color_intensity"),
                       ("u_emissive_layer_count", "emissive_layer_count"),
                       ("u_emissive_layers[0]", "emissive_layers"),
                       ("u_end_portal_sprites[0]", "end_portal_sprites"),
                       ("u_shader_game_time", "shader_game_time")):
    if f'uniforms->{field} = glGetUniformLocation(program, "{uniform}")' not in source:
        raise SystemExit(f"FAIL: renderer: missing cached shader uniform lookup for {uniform}")
if "solid_uniforms_ = {};" not in source or "translucent_uniforms_ = {};" not in source:
    raise SystemExit("FAIL: renderer: cached uniform locations must reset on release")
if source.count("if (!cache_uniforms(") != 6:
    raise SystemExit("FAIL: renderer: all six linked GLES2 program variants must cache their own uniform locations")
cache_start = source.index("bool Gles2TerrainRenderer::cache_uniforms(")
cache_end = source.index("bool Gles2TerrainRenderer::upload_texture(", cache_start)
cache_body = source[cache_start:cache_end]
for marker in (
    "const bool emissive_count_active = uniforms->emissive_layer_count >= 0;",
    "const bool emissive_array_active = uniforms->emissive_layers >= 0;",
    "if (emissive_count_active != emissive_array_active)",
    "GLES2 emissive-layer uniform contract is only partially linked",
):
    if marker not in cache_body:
        raise SystemExit("FAIL: renderer: field46 uniform pair must link atomically: " + marker)
emissive_upload_start = source.index(
    "if (uniforms.emissive_layer_count >= 0 &&", draw_start, draw_end
)
emissive_upload_end = source.index("if (uniforms.mvp >= 0)", emissive_upload_start, draw_end)
emissive_upload = source[emissive_upload_start:emissive_upload_end]
for marker in (
    "uniforms.emissive_layers_revision != emissive_layers_revision_",
    "glUniform1i(uniforms.emissive_layer_count, static_cast<GLint>(emissive_layer_count_));",
    "if (emissive_layer_count_ != 0)",
    "glUniform2fv(uniforms.emissive_layers, static_cast<GLsizei>(emissive_layer_count_),",
    "uniforms.emissive_layers_revision = emissive_layers_revision_;",
):
    if marker not in emissive_upload:
        raise SystemExit("FAIL: renderer: field46 mapping upload/revision contract is incomplete: " + marker)
release_start = source.index("void Gles2TerrainRenderer::release()")
release_body = source[release_start:]
if release_body.find("glActiveTexture(GL_TEXTURE1)") > release_body.rfind("glActiveTexture(GL_TEXTURE0)"):
    raise SystemExit("FAIL: renderer: release must clear both texture units and restore unit zero")
upload_start = source.index("bool Gles2TerrainRenderer::upload_texture(")
upload_end = source.index("bool Gles2TerrainRenderer::initialize(", upload_start)
upload_body = source[upload_start:upload_end]
if "TextureUploadState upload_state(GL_TEXTURE0);" not in upload_body:
    raise SystemExit("FAIL: renderer: initial texture uploads must preserve the caller's GLES2 state")
if "glActiveTexture(GL_TEXTURE0);" in upload_body or "glBindTexture(GL_TEXTURE_2D, 0);" in upload_body or "glPixelStorei(GL_UNPACK_ALIGNMENT, 4);" in upload_body:
    raise SystemExit("FAIL: renderer: initial texture uploads must not reset shared GLES2 state to assumed defaults")
if "glPixelStorei(GL_UNPACK_ALIGNMENT, 1);" not in upload_body:
    raise SystemExit("FAIL: renderer: initial RGBA uploads must set byte-aligned unpacking while uploading")
upload_section_start = source.index("bool Gles2TerrainRenderer::upload_section(")
upload_section_end = source.index("bool Gles2TerrainRenderer::set_section_solid_ranges(", upload_section_start)
upload_section_body = source[upload_section_start:upload_section_end]
for item in [
    "opaque_count % 3 != 0 || cutout_count % 3 != 0",
    "opaque_first_count_pairs",
    "cutout_first_count_pairs",
    "parse_ranges(opaque_first_count_pairs, opaque_range_count, opaque_count",
    "parse_ranges(cutout_first_count_pairs, cutout_range_count, cutout_count",
    "replacement.partitioned_solid = partitioned",
    "upload_buffer(&replacement.opaque_vbo",
    "upload_buffer(&replacement.cutout_vbo",
    "upload_buffer(&replacement.translucent_vbo",
]:
    if item not in upload_section_body:
        raise SystemExit(f"FAIL: upload_section partition contract missing {item}")
range_start = source.index("bool Gles2TerrainRenderer::set_section_solid_ranges(")
range_end = source.index("void Gles2TerrainRenderer::remove_section(", range_start)
range_body = source[range_start:range_end]
required_range_contract = [
    "if (!key || (range_count && !first_count_pairs))",
    "sections_.find(section_key)",
    "if (it == sections_.end())",
    "range_count > std::numeric_limits<std::size_t>::max() / 2",
    "range_count > static_cast<std::size_t>(it->second.opaque_count) / 6",
    "ranges.reserve(range_count)",
    "catch (const std::bad_alloc&)",
    "catch (const std::length_error&)",
    "Not enough memory to allocate solid side ranges",
    "Solid side range count exceeds the vector allocation limit",
    "first % 6 != 0",
    "count % 3 != 0",
    "end > static_cast<std::uint64_t>(it->second.opaque_count)",
    "end < first",
    "first < previous_end",
    "std::numeric_limits<GLint>::max()",
    "std::numeric_limits<GLsizei>::max()",
    "it->second.opaque_ranges = std::move(ranges)",
    "it->second.has_solid_ranges = true",
]
for item in required_range_contract:
    if item not in range_body:
        raise SystemExit(f"FAIL: renderer solid-range contract missing {item}")
if range_body.index("it->second.opaque_ranges = std::move(ranges)") < range_body.index("for (std::size_t i = 0; i < range_count; ++i)"):
    raise SystemExit("FAIL: renderer: solid ranges must be committed only after all entries validate")
print("PASS: solid ranges reject invalid, out-of-bounds, unaligned and overlapping ranges atomically")

sections_start = source.index("void Gles2TerrainRenderer::draw_sections(")
sections_end = source.index("void Gles2TerrainRenderer::draw(", sections_start)
sections_body = source[sections_start:sections_end]
for item in [
    "visible.reserve(visible_capacity_needed)",
    "catch (const std::bad_alloc&)",
    "catch (const std::length_error&)",
    "Not enough memory to grow the visible GLES2 section scratch list",
    "Visible GLES2 section scratch list exceeds the vector allocation limit",
]:
    if item not in sections_body:
        raise SystemExit(f"FAIL: renderer visible-list allocation guard missing {item}")
initial_lod_sort = sections_body.find("std::sort(visible.begin()")
solid_loop = sections_body.find("for (const auto& section : visible)", initial_lod_sort)
translucent_sort = sections_body.find("std::sort(visible.begin()", initial_lod_sort + 1)
blend_enable = sections_body.find("glEnable(GL_BLEND)", translucent_sort)
blend_func = sections_body.find("glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,", blend_enable)
depth_enable = sections_body.find("glDepthMask(GL_TRUE)", blend_func)
translucent_loop = sections_body.find("for (const auto& section : visible)", translucent_sort)
depth_restore = sections_body.find("glDepthMask(GL_TRUE)", translucent_loop)
blend_disable = sections_body.find("glDisable(GL_BLEND)", depth_restore)
if min(initial_lod_sort, solid_loop, translucent_sort, blend_enable, blend_func, depth_enable, translucent_loop, depth_restore, blend_disable) < 0:
    raise SystemExit("FAIL: renderer: incomplete LOD/opaque/translucent pass state sequence")
if not (initial_lod_sort < solid_loop < translucent_sort < blend_enable < blend_func < depth_enable < translucent_loop < depth_restore < blend_disable):
    raise SystemExit("FAIL: renderer: LOD ordering must precede opaque/cutout drawing; translucent sections must then be sorted back-to-front, blended with WGPU depth writes, and restore depth/blend state")
global_phase_marker = sections_body.find("// Match gfx.rs [Part::Opaque, Part::Cutout, Part::All].")
opaque_global_loop = sections_body.find("for (const auto& section : visible)", global_phase_marker)
cutout_global_loop = sections_body.find("for (const auto& section : visible)", opaque_global_loop + 1)
legacy_global_loop = sections_body.find("for (const auto& section : visible)", cutout_global_loop + 1)
global_translucent_sort = sections_body.find("std::sort(visible.begin()", legacy_global_loop + 1)
global_translucent_loop = sections_body.find("for (const auto& section : visible)", global_translucent_sort)
if min(global_phase_marker, opaque_global_loop, cutout_global_loop, legacy_global_loop,
       global_translucent_sort, global_translucent_loop) < 0:
    raise SystemExit("FAIL: renderer: missing global opaque/cutout/legacy/translucent pass loops")
if not (global_phase_marker < opaque_global_loop < cutout_global_loop < legacy_global_loop <
        global_translucent_sort < global_translucent_loop):
    raise SystemExit("FAIL: renderer: global terrain passes must be opaque, cutout, legacy Part::All, then sorted translucent")
if ("TerrainSectionDrawMode::SplitOpaqueCutout" not in sections_body[opaque_global_loop:cutout_global_loop] or
        "draw_batch(section, opaque_program_, opaque_uniforms_" not in sections_body[opaque_global_loop:cutout_global_loop]):
    raise SystemExit("FAIL: renderer: opaque global phase does not submit the opaque VBO")
if ("TerrainSectionDrawMode::CombinedOpaqueCutout" not in sections_body[cutout_global_loop:legacy_global_loop] or
        "draw_batch(section, solid_program_, solid_uniforms_, buffers.cutout_vbo" not in sections_body[cutout_global_loop:legacy_global_loop] or
        "buffers.opaque_vbo" not in sections_body[cutout_global_loop:legacy_global_loop]):
    raise SystemExit("FAIL: renderer: cutout global phase does not submit the cutout VBO")
if ("TerrainSectionDrawMode::LegacyAll" not in sections_body[legacy_global_loop:global_translucent_sort] or
        "buffers.opaque_vbo" not in sections_body[legacy_global_loop:global_translucent_sort]):
    raise SystemExit("FAIL: renderer: legacy Part::All fallback must follow the two safe solid phases")
if "return a.distance_squared > b.distance_squared;" not in sections_body:
    raise SystemExit("FAIL: renderer: translucent sections must be sorted far-to-near")
if "return a.key < b.key;" not in sections_body:
    raise SystemExit("FAIL: renderer: equal-distance translucent sections must use deterministic section-key ordering")
if sections_body.count("distance_squared > max_section_distance_squared) continue;") != 1:
    raise SystemExit("FAIL: renderer: the detail-distance limit must cull near sections exactly once")
lod_visibility_start = sections_body.index("// Horizon TileKey is")
lod_visibility_end = sections_body.index("// Draw coarse LOD first", lod_visibility_start)
if "max_section_distance_squared" in sections_body[lod_visibility_start:lod_visibility_end]:
    raise SystemExit("FAIL: renderer: streamed far LOD tiles must keep their independent range and fade-out, outside the near-section detail-distance cull")
print("PASS: near sections obey detail distance while streamed far LOD tiles retain their independent range and fade-out")
print("PASS: near sections and far LOD tiles share opaque and globally sorted translucent terrain passes")

# The terrain pass is embedded in a future multi-pass renderer. It must leave
# predictable GLES state for HUD, entities and other passes that follow it.
cleanup_markers = [
    "glDepthMask(GL_TRUE);",
    "glDisable(GL_BLEND);",
    "glActiveTexture(GL_TEXTURE1);",
    "glBindTexture(GL_TEXTURE_2D, 0);",
    "glActiveTexture(GL_TEXTURE0);",
    "glBindTexture(GL_TEXTURE_2D, 0);",
    "glUseProgram(0);",
]
cleanup_positions = []
search_from = translucent_loop
for marker in cleanup_markers:
    position = sections_body.find(marker, search_from)
    if position < 0:
        raise SystemExit("FAIL: terrain pass must restore depth, blend, texture-unit and program state after translucent drawing")
    cleanup_positions.append(position)
    search_from = position + len(marker)
if sections_body.find("const GLenum draw_error = glGetError();", search_from) < 0:
    raise SystemExit("FAIL: terrain pass must check GL errors after restoring shared state")
print("PASS: terrain pass restores shared GLES2 state before subsequent renderer passes")
print("PASS: EGL context ownership is bound once and enforced for every public GL operation")

required_adapter_header = [
    "sizeof(HorizonTerrainVertex) == 24",
    "bool build_gles2_terrain_atlas(",
    "bool convert_horizon_terrain_vertices(",
    "bool upload_horizon_section(",
    "bool upload_horizon_section_with_ranges(",
]
required_adapter_source = [
    "layer_major_rgba",
    "pixel_bytes < source_bytes",
    "(vertex_count % 4) != 0",
    "converted.push_back(quad[0])",
    "converted.push_back(quad[1])",
    "converted.push_back(quad[2])",
    "converted.push_back(quad[3])",
    "All sprite layers do not fit in one GLES2 atlas texture",
    "15 - (alpha_flags & 0x0f)",
    "alpha_flags >> 4",
    "input.layer & 0x7fffu",
    "constexpr std::size_t gutter = 1",
    "built.cell_size = static_cast<int>(cell)",
    "atlas.cell_size != atlas.sprite_size + 2",
    "static_cast<std::size_t>(atlas.cell_size) + 1",
    "input.light >> 8",
    "vertex.opaque_layer",
    "static_cast<float>(input.uv[0]) / uv_steps",
    "convert_horizon_solid_batches(",
    "constexpr std::uint16_t kOpaqueLayerBit = 0x8000u",
    "inspect_terrain_partition(source, count, 4",
    "Pinned mesher marked solid terrain partitionable but its opaque/cutout quads are not grouped",
    "convert_horizon_terrain_vertices(source, opaque_vertices",
    "Pinned mesher marked solid terrain partitionable but its opaque/cutout quads are not grouped",
    "converted_opaque.data(), converted_opaque.size()",
    "converted_cutout.data(), converted_cutout.size()",
    "converted_translucent.data(), converted_translucent.size()",
    "renderer->upload_section(key,",
    "renderer->last_error()",
    "first_count_pairs[0] != UINT32_MAX",
    "const bool allow_partition = first_count_pairs[1] == 1u",
    "source_ranges = first_count_pairs + 2",
    "pack_partitioned_ranges(source_ranges, source_range_count",
    "renderer->upload_section(key,",
]
required_host = [
    '#include "gles2_terrain_renderer.h"',
    "pavo::Gles2TerrainRenderer renderer;",
    "renderer.initialize(",
    "renderer.upload_solid(",
    "renderer.draw(",
    "renderer.release();",
    "EGL_DEPTH_SIZE, 16",
    "ANativeWindow_setBuffersGeometry(window, 0, 0, native_format) != 0",
    "eglSwapInterval(display, 1)",
    "engine->rendering.store(false)",
    "engine->window != window",
    "eglQuerySurface(display, surface, EGL_WIDTH, &width) != EGL_TRUE",
]
missing = [f"header: {item}" for item in required_header if item not in header]
missing += [f"renderer: {item}" for item in required_source if item not in source]
missing += [f"adapter header: {item}" for item in required_adapter_header if item not in adapter_header]
missing += [f"adapter source: {item}" for item in required_adapter_source if item not in adapter_source]
missing += [f"native host: {item}" for item in required_host if item not in native_host]
upload_buffer_start = source.index("bool Gles2TerrainRenderer::upload_buffer(")
upload_buffer_end = source.index("\nbool Gles2TerrainRenderer::upload_solid(", upload_buffer_start)
upload_buffer_body = source[upload_buffer_start:upload_buffer_end]
for item in [
    "ArrayBufferUploadState upload_state;",
    "GLuint replacement_buffer = 0;",
    "glGenBuffers(1, &replacement_buffer);",
    "glBufferData(GL_ARRAY_BUFFER",
    "const GLenum error = glGetError();",
    "if (error != GL_NO_ERROR)",
    "glDeleteBuffers(1, &replacement_buffer);",
    "if (*buffer) glDeleteBuffers(1, buffer);",
    "*buffer = replacement_buffer;",
    "if (count == 0)",
    "*buffer = 0;",
    "*vertex_count = 0;",
]:
    if item not in upload_buffer_body:
        raise SystemExit(f"FAIL: renderer standalone VBO replacement missing {item}")
old_buffer_delete = upload_buffer_body.rindex("if (*buffer) glDeleteBuffers(1, buffer);")
error_check = upload_buffer_body.index("const GLenum error = glGetError();")
error_branch = upload_buffer_body.index("if (error != GL_NO_ERROR)")
temporary_delete = upload_buffer_body.index("glDeleteBuffers(1, &replacement_buffer);", error_branch)
if "glBindBuffer(GL_ARRAY_BUFFER, 0);" in upload_buffer_body:
    raise SystemExit("FAIL: renderer VBO upload must restore the caller's array-buffer binding")
if not (upload_buffer_body.index("ArrayBufferUploadState upload_state;") <
        upload_buffer_body.index("glBufferData(GL_ARRAY_BUFFER") <
        error_check < error_branch < temporary_delete < old_buffer_delete <
        upload_buffer_body.index("*buffer = replacement_buffer;")):
    raise SystemExit("FAIL: renderer standalone VBO must retain the previous buffer until replacement upload succeeds")
empty_branch = upload_buffer_body.index("if (count == 0)")
if not (empty_branch < upload_buffer_body.index("glGenBuffers(1, &replacement_buffer);") and
        upload_buffer_body.index("*buffer = 0;", empty_branch) <
        upload_buffer_body.index("*vertex_count = 0;", empty_branch)):
    raise SystemExit("FAIL: renderer empty VBO upload must explicitly clear both buffer and vertex count")
entity_draw_start = source.index("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_draw_end = source.index("\nvoid Gles2TerrainRenderer::draw(", entity_draw_start)
entity_draw = source[entity_draw_start:entity_draw_end]
for item in [
    "bool additive, bool see_through, bool polygon_offset, bool water_mask,\n    bool entity_shadow, bool translucent_item, bool nether_lighting",
    "(water_mask && (entity_shadow || translucent_item))",
    "(entity_shadow && translucent_item)",
    "(entity_shadow && !entity_shadow_program_)",
    "(additive && (see_through || polygon_offset || water_mask || entity_shadow || translucent_item))",
    "(see_through && (polygon_offset || water_mask || entity_shadow || translucent_item))",
    "(polygon_offset && (water_mask || entity_shadow || translucent_item))",
    "(water_mask && (entity_shadow || translucent_item))",
    "(entity_shadow && translucent_item)",
    "(water_mask && !water_mask_program_)",
    "if (see_through || polygon_offset || entity_shadow || crumbling)",
    "if (polygon_offset || entity_shadow || crumbling)",
    "if (entity_shadow) glPolygonOffset(0.015f, 128.0f);",
    "glEnable(GL_CULL_FACE);",
    "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
    "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
    "const GLsizeiptr required_bytes =",
    "if (!entity_vbo_ || static_cast<std::size_t>(required_bytes) > entity_vbo_capacity_bytes_)",
    "glGenBuffers(1, &replacement_buffer);",
    "glBufferData(GL_ARRAY_BUFFER, required_bytes, upload_vertices, GL_STREAM_DRAW);",
    "glBufferData(GL_ARRAY_BUFFER,\n                         static_cast<GLsizeiptr>(entity_vbo_capacity_bytes_),\n                         nullptr, GL_STREAM_DRAW);",
    "glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices);",
    "if (water_mask)",
    "glDisable(GL_BLEND);",
    "draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0,",
]:
    if item not in entity_draw:
        raise SystemExit(f"FAIL: reusable entity VBO path missing {item}")
growth_error = entity_draw.index("if (upload_error != GL_NO_ERROR)")
replacement_cleanup = entity_draw.index("glDeleteBuffers(1, &replacement_buffer);", growth_error)
old_buffer_delete = entity_draw.index("if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);")
new_buffer_commit = entity_draw.index("entity_vbo_ = replacement_buffer;")
if not growth_error < replacement_cleanup < old_buffer_delete < new_buffer_commit:
    raise SystemExit("FAIL: entity VBO growth must preserve the previous buffer until replacement upload succeeds")
orphan = entity_draw.index("glBufferData(GL_ARRAY_BUFFER,\n                         static_cast<GLsizeiptr>(entity_vbo_capacity_bytes_),\n                         nullptr, GL_STREAM_DRAW);")
sub_update = entity_draw.index("glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices);")
if orphan >= sub_update:
    raise SystemExit("FAIL: entity VBO must orphan in-flight storage before sub-update")
abandon_start = source.index("void Gles2TerrainRenderer::abandon_context() noexcept")
release_start = source.index("void Gles2TerrainRenderer::release()", abandon_start)
release_end = source.index("}  // namespace pavo", release_start)
abandon_body = source[abandon_start:release_start]
release_body = source[release_start:release_end]
for item in ("entity_vbo_ = 0;", "entity_vbo_capacity_bytes_ = 0;"):
    if item not in abandon_body or item not in release_body:
        raise SystemExit(f"FAIL: entity VBO context lifecycle missing {item}")
if "if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);" not in release_body:
    raise SystemExit("FAIL: renderer release must delete the retained entity VBO")
for item in [
    "opaque_program_ = 0;",
    "opaque_uniforms_ = {};",
    "sections_.clear();",
    "lods_.clear();",
]:
    if item not in abandon_body:
        raise SystemExit(f"FAIL: opaque/cutout renderer context abandonment missing {item}")
if "if (opaque_program_) glDeleteProgram(opaque_program_);" not in release_body:
    raise SystemExit("FAIL: renderer release must delete the opaque-only terrain shader")
for item in [
    "if (entry.second.opaque_vbo) glDeleteBuffers(1, &entry.second.opaque_vbo);",
    "if (entry.second.cutout_vbo) glDeleteBuffers(1, &entry.second.cutout_vbo);",
    "if (it->second.opaque_vbo) glDeleteBuffers(1, &it->second.opaque_vbo);",
    "if (it->second.cutout_vbo) glDeleteBuffers(1, &it->second.cutout_vbo);",
]:
    if item not in source:
        raise SystemExit(f"FAIL: opaque/cutout VBO lifecycle missing {item}")
print("PASS: reusable entity VBO growth, orphaned updates, and EGL lifecycle")

if len(re.findall(r"^attribute\s", source, re.MULTILINE)) != 8:
    missing.append("renderer: GLES2 path must stay within the eight guaranteed vertex attribute slots")
if "horizon_terrain_adapter.cpp" not in cmake:
    missing.append("CMake: CPU terrain adapter must be compiled into the Android native target")
if "find_library(glesv2-lib GLESv2)" not in cmake or "${glesv2-lib}" not in cmake:
    missing.append("CMake: GLESv2 must be linked to the native target")
if missing:
    print("\n".join("FAIL: " + item for item in missing), file=sys.stderr)
    raise SystemExit(1)
print("PASS: 60-byte Rust/C++ terrain vertex ABI")
print("PASS: 24-byte Horizon input converts into the 60-byte GLES2 vertex ABI")
atlas_start = adapter_source.index("bool build_gles2_terrain_atlas(")
atlas_end = adapter_source.index("\nbool convert_horizon_terrain_vertices(", atlas_start)
atlas_body = adapter_source[atlas_start:atlas_end]
for item in [
    "built.pixels.assign(layout.packed_bytes, 0)",
    "catch (const std::bad_alloc&)",
    "catch (const std::length_error&)",
    "Not enough memory to allocate the GLES2 terrain atlas",
    "GLES2 terrain atlas exceeds the vector allocation limit",
    "*atlas = std::move(built)",
]:
    if item not in atlas_body:
        raise SystemExit(f"FAIL: Horizon atlas allocation contract missing {item}")

conversion_start = adapter_source.index("bool convert_horizon_terrain_vertices(")
conversion_end = adapter_source.index("\n}  // namespace pavo", conversion_start)
conversion_body = adapter_source[conversion_start:conversion_end]
for item in [
    "atlas.sprite_size > std::numeric_limits<int>::max() - 2",
    "atlas_columns > std::numeric_limits<std::size_t>::max() / atlas_rows",
    "quad_count > converted.max_size() / 6",
    "Gles2TerrainVertex quad[4]{};",
    "std::all_of(input.position, input.position + 3",
    "std::isfinite(vertex.uv[0])",
    "std::isfinite(vertex.uv[1])",
    "converted.reserve(quad_count * 6)",
    "output->swap(converted)",
    "catch (const std::bad_alloc&)",
    "catch (const std::length_error&)",
    "Not enough memory to expand the Horizon terrain mesh",
    "Expanded Horizon terrain mesh exceeds the vector allocation limit",
]:
    if item not in conversion_body:
        raise SystemExit(f"FAIL: Horizon CPU adapter conversion contract missing {item}")
quad_order = [
    "converted.push_back(quad[0]);",
    "converted.push_back(quad[1]);",
    "converted.push_back(quad[2]);",
    "converted.push_back(quad[2]);",
    "converted.push_back(quad[3]);",
    "converted.push_back(quad[0]);",
]
quad_positions = []
search_from = 0
for item in quad_order:
    position = conversion_body.find(item, search_from)
    if position < 0:
        raise SystemExit("FAIL: Horizon quad expansion must preserve the exact (0,1,2,2,3,0) triangle winding")
    quad_positions.append(position)
    search_from = position + len(item)
if "output->clear()" in conversion_body or "converted.reserve(vertex_count)" in conversion_body:
    raise SystemExit("FAIL: Horizon CPU adapter must preserve output atomically and avoid the oversized intermediate vertex buffer")
upload_start = adapter_source.index("bool upload_horizon_section(")
upload_body = adapter_source[upload_start:adapter_source.index("}  // namespace pavo", upload_start)]
for item in [
    "if (!renderer || !key)",
    "convert_horizon_solid_batches(solid, solid_count, atlas, uv_steps, false",
    "convert_horizon_terrain_vertices(translucent, translucent_count",
    "renderer->upload_section(key,",
    "converted_opaque.data(), converted_opaque.size()",
    "converted_cutout.data(), converted_cutout.size()",
    "set_error(error, renderer->last_error())",
]:
    if item not in upload_body:
        raise SystemExit(f"FAIL: Horizon section upload boundary missing {item}")
if not (upload_body.index("convert_horizon_solid_batches(solid") <
        upload_body.index("convert_horizon_terrain_vertices(translucent") <
        upload_body.index("renderer->upload_section(key,")):
    raise SystemExit("FAIL: both section layers must convert before the atomic GPU replacement")
ranges_start = adapter_source.index("bool upload_horizon_section_with_ranges(")
ranges_end = adapter_source.index("}  // namespace pavo", ranges_start)
ranges_body = adapter_source[ranges_start:ranges_end]
for item in [
    "first_count_pairs[0] != UINT32_MAX",
    "first_count_pairs[1] > 1u",
    "const bool allow_partition = first_count_pairs[1] == 1u",
    "source_ranges = first_count_pairs + 2",
    "convert_horizon_solid_batches(solid, solid_count, atlas, uv_steps, allow_partition",
    "convert_horizon_terrain_vertices(translucent, translucent_count",
    "pack_partitioned_ranges(source_ranges, source_range_count",
    "renderer->upload_section(key,",
    "opaque_ranges.data(), opaque_ranges.size() / 2",
    "cutout_ranges.data(), cutout_ranges.size() / 2",
]:
    if item not in ranges_body:
        raise SystemExit(f"FAIL: Horizon side-range upload adapter missing {item}")
if not (ranges_body.index("convert_horizon_solid_batches(solid") <
        ranges_body.index("convert_horizon_terrain_vertices(translucent") <
        ranges_body.index("pack_partitioned_ranges(source_ranges") <
        ranges_body.index("renderer->upload_section(key,")):
    raise SystemExit("FAIL: both Horizon mesh layers must convert before atomic geometry/range upload")
print("PASS: Horizon CPU vertex conversion is overflow-checked, bounded, allocation-safe and atomic")
print("PASS: Horizon quad expansion preserves exact (0,1,2,2,3,0) triangle winding")
print("PASS: layer-major sprite pixels pack with duplicated filtering gutters")
print("PASS: light, emission tier, fluid face, opaque flag and UV scale are decoded")
print("PASS: eight GLES2 attributes, including packed emission/material bytes")
print("PASS: atlas/lightmap sampling and VBO draw path")
print("PASS: keyed multi-section residency, atomic replacement and bounded 512-section cache")
print("PASS: 32 MiB resident GPU VBO budget plus 48 MiB old+new replacement peak, with eviction")
print("PASS: Horizon side-range validation and GLES2 glDrawArrays range culling")
print("PASS: column/section eviction, distance culling and back-to-front translucent sections")
print("PASS: opaque/cutout depth passes and translucent alpha-blend/depth-write pass")
print("PASS: Android NativeActivity executes the GLES2 terrain renderer")
print("PASS: surface callbacks reject stale windows and restart a finished render thread")
print("PASS: EGL window setup and dimensions are checked before rendering")
print("PASS: terrain uploads reject incomplete triangle lists and restore GL bindings")

for item in [
    "enum class TerrainSectionDrawMode",
    "inline constexpr TerrainSectionDrawMode terrain_section_draw_mode(",
    "if (fade_code != 0 || has_visible_lods)",
    "is_opaque(source[first])",
    "is_opaque(source[first + i]) != opaque",
    "is_valid(source[first + i])",
    "inspect_terrain_partition",
    "vertices_per_quad",
    "opaque_prefix_vertices",
    "if (seen_cutout)",
    "opaque->assign(source, source + count)",
    "*opaque_prefix_vertices += vertices_per_quad",
    "cutout->insert(cutout->end(), source + opaque_count, source + count)",
    "end <= opaque_count",
    "first >= opaque_count",
    "return false;",
]:
    if item not in terrain_partition:
        raise SystemExit(f"FAIL: native terrain partition helper missing {item}")
for item in [
    "inspect_terrain_partition(horizon_grouped, 8, 4",
    "horizon_grouped_ok && opaque_prefix == 4",
    "inspect_terrain_partition(horizon_interleaved, 12, 4",
    "!horizon_grouped_ok && opaque_prefix == 4",
    "partition_terrain_solid(grouped, 12",
    "partition_terrain_ranges(ranges, 2, 12, 6, true",
    "partition_terrain_ranges(ranges, 2, 12, 12, false",
    "partition_terrain_ranges(crossing, 1, 12, 6, true",
    "partition_terrain_ranges(partial_quad, 1, 12, 6, true",
    "partition_terrain_solid(interleaved, 18",
    "assert(!partitioned)",
    "partition_terrain_solid(mixed_quad, 6",
    "partition_terrain_solid(cutout_only, 6",
    "terrain_section_draw_mode(false, 0, false)",
    "terrain_section_draw_mode(true, 0, false)",
    "terrain_section_draw_mode(true, 1, false)",
    "terrain_section_draw_mode(true, 130, false)",
    "terrain_section_draw_mode(true, 0, true)",
]:
    if item not in terrain_partition_test:
        raise SystemExit(f"FAIL: terrain partition regression test missing {item}")
for item in [
    "fn solid_parts_are_grouped(sides: &Sides) -> bool",
    "sides.every(Part::Opaque",
    "sides.every(Part::Cutout",
    "packed.push(u32::MAX)",
    "packed.push(u32::from(partitioned))",
    "sides.visible_part_from(eye, eye[1], Part::Opaque",
    "sides.visible_part_from(eye, eye[1], Part::Cutout",
    "pub opaque: Vec<Gles2TerrainVertex>",
    "pub cutout: Vec<Gles2TerrainVertex>",
    "pub partitioned: bool",
    "fn converts_safe_grouped_quads_into_distinct_opaque_and_cutout_batches()",
    "fn preserves_legacy_order_when_cutout_overlap_makes_partition_unsafe()",
]:
    if item not in terrain_adapter_patch:
        raise SystemExit(f"FAIL: Horizon CPU terrain partition contract missing {item}")
if terrain_adapter_patch.count("drop(append);") != 2:
    raise SystemExit("FAIL: Rust range builders must release their mutable packing closures before checking overflow")
if ".and_then(|count| count.checked_add(2))" not in android_build_patch:
    raise SystemExit("FAIL: Rust staging budget must include the two-word terrain partition header")
frame_distance = "let frame_section_distance = gles2_fog_culled_section_distance("
solid_frame_draw = "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?;"
translucent_frame_draw = "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;"
frame_distance_at = android_build_patch.find(frame_distance)
solid_frame_draw_at = android_build_patch.find(solid_frame_draw)
translucent_frame_draw_at = android_build_patch.find(translucent_frame_draw)
if not (0 <= frame_distance_at < solid_frame_draw_at < translucent_frame_draw_at):
    raise SystemExit("FAIL: Rust frame path must calculate one fog/detail-cull distance and pass it to solid then translucent draws")
for item in [
    "first_count_pairs[0] != UINT32_MAX",
    "const bool allow_partition = first_count_pairs[1] == 1u",
    "Pinned mesher marked solid terrain partitionable but its opaque/cutout quads are not grouped",
    "pack_partitioned_ranges(source_ranges, source_range_count",
]:
    if item not in adapter_source:
        raise SystemExit(f"FAIL: native terrain upload partition handshake missing {item}")
has_visible_lods_at = sections_body.find("const bool has_visible_lods = std::any_of(")
lod_fallback_at = sections_body.find(
    "} else {\n            // Match gfx.rs [Part::Opaque, Part::Cutout, Part::All].",
    has_visible_lods_at,
)
split_phases = sections_body[lod_fallback_at:] if lod_fallback_at >= 0 else ""
opaque_draw = split_phases.find("draw_batch(section, opaque_program_")
cutout_draw = split_phases.find("draw_batch(section, solid_program_")
translucent_draw = split_phases.find("if (draw_translucent)")
if not (0 <= has_visible_lods_at < lod_fallback_at and 0 <= opaque_draw < cutout_draw < translucent_draw):
    raise SystemExit("FAIL: terrain draw dispatch must submit opaque, cutout, then translucent batches")
for item in [
    "const bool has_visible_lods = std::any_of(",
    "if (has_visible_lods)",
    "terrain_section_draw_mode(",
    "TerrainSectionDrawMode::SplitOpaqueCutout",
    "TerrainSectionDrawMode::CombinedOpaqueCutout",
    "TerrainSectionDrawMode::LegacyAll",
    "// Match gfx.rs [Part::Opaque, Part::Cutout, Part::All].",
    "section.fade_code, true",
    "section.fade_code, false",
]:
    if item not in sections_body:
        raise SystemExit(f"FAIL: native terrain phase fallback missing {item}")
for item in [
    "existing->second.uploaded_at",
    "existing->second.lod_shown_at",
    "lods_.empty() ? uploaded_at",
    "lods_.empty() ? Gles2LodFade::TimePoint{} : uploaded_at",
    "Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now)",
    "entry.second.lod_shown_at != Gles2LodFade::TimePoint{}",
]:
    if item not in source:
        raise SystemExit(f"FAIL: Horizon section fade-in/reupload contract missing {item}")
if "opaque_fragment.erase(cutout_test_at, cutout_test.size())" not in source:
    raise SystemExit("FAIL: opaque terrain shader must omit the cutout alpha discard")
for item in [
    "glEnable(GL_CULL_FACE);",
    "glCullFace(GL_BACK);",
    "glFrontFace(GL_CCW);",
    "glDepthFunc(GL_GEQUAL);",
    "glDepthMask(GL_TRUE);",
    "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,",
]:
    if item not in sections_body:
        raise SystemExit(f"FAIL: native terrain pass state missing {item}")
for item in [
    "static GROUPED: AtomicBool = AtomicBool::new(cfg!(all(target_os = \"android\", not(test))))",
    "if !GROUPED.load(Ordering::Relaxed)",
    "if !partition_safe_with_buckets(solid, &buckets)",
    "sort_parts_with_buckets(solid, true, buckets)",
    "true => b + 7 * usize::from(cutout)",
    "split: true",
]:
    if item not in pinned_sides:
        raise SystemExit(f"FAIL: pinned Horizon mesher grouping contract changed: {item}")
for item in [
    '"Terrain opaque"',
    '"Terrain cutout"',
    '"fs_opaque"',
    '"fs_solid"',
    '"Terrain translucent"',
    '"fs_translucent"',
    "Some(wgpu::Face::Back)",
    "Some(alpha_blend)",
    "let alpha_blend = wgpu::BlendState::ALPHA_BLENDING;",
    "visible_lods.is_empty()",
    "for part in [Part::Opaque, Part::Cutout, Part::All]",
    "section.sides.can_partition()",
]:
    if item not in pinned_gfx:
        raise SystemExit(f"FAIL: pinned WGPU terrain pipeline reference missing {item}")
print("PASS: opaque/cutout CPU partition, side-range remapping and unsafe-order fallback")
print("PASS: native opaque -> cutout -> translucent dispatch matches pinned WGPU cull/depth/blend state")

terrain_patch = Path("patches/horizon-078/gles2-terrain-adapter.py")
if not terrain_patch.is_file():
    raise SystemExit("FAIL: Horizon GLES2 terrain adapter patch is missing")
terrain_source = terrain_patch.read_text(encoding="utf-8")
animation_tracker_start = terrain_source.index("pub struct Gles2SpriteAnimationTracker")
animation_tracker_end = terrain_source.index("#[derive(Clone, Copy, Debug, PartialEq)]", animation_tracker_start)
animation_tracker = terrain_source[animation_tracker_start:animation_tracker_end]
for item in [
    "pub fn animation_blend_changed(last: Option<&FrameBlend>, current: &FrameBlend) -> bool",
    "last != Some(current)",
    "animation_blend_changed(self.last_blends.get(&animation.layer), &blend)",
    "self.pending_blends.clear()",
    "self.last_blends.clear()",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: animation change tracking contract is missing {item}")
for item in [
    "generation: u64",
    "pub fn generation(&self) -> u64",
    "pub fn advance_generation(&mut self, generation: u64)",
    "generation <= self.generation",
    "self.clear()",
    "pub fn enqueue_for_generation(",
    "generation != self.generation",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: generation-safe GLES2 upload queue is missing {item}")
if "queue_generation_discards_old_window_work_and_rejects_stale_producers" not in terrain_source:
    raise SystemExit("FAIL: upload queue generation regression test is missing")
for item in [
    "queue.advance_generation(1).unwrap()",
    "queue.enqueue_for_generation(0, test_payload((2, 0, 2), 1))",
    "queue.enqueue_for_generation(1, test_payload((3, 0, 3), 1))",
    "assert!(queue.advance_generation(1).is_err())",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: generation regression test does not cover {item}")
print("PASS: GLES2 upload queue invalidates old-window work and rejects stale generations")

if "animation_blend_change_detection_covers_first_upload_and_all_fields" not in terrain_source:
    raise SystemExit("FAIL: animation blend detection regression tests are missing")
for item in [
    "assert!(animation_blend_changed(None, &first)",
    "assert!(!animation_blend_changed(Some(&first), &first)",
    "FrameBlend { millis: 1, ..first }",
    "FrameBlend { frame: 1, next: 0, millis: 0 }",
    "FrameBlend { next: 2, ..first }",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: animation blend test does not cover {item}")
print("PASS: animation tracker distinguishes first upload, unchanged blend, interpolation and frame changes")

sort_start = terrain_source.index("pub fn sort_translucent_back_to_front(")
sort_end = terrain_source.index("#[cfg(test)]", sort_start)
sort_body = terrain_source[sort_start:sort_end]
convert_start = terrain_source.index("pub fn convert_vertex_with_uv_step(")
convert_end = terrain_source.index("/// Convert an ordinary 16x16 section mesh", convert_start)
convert_body = terrain_source[convert_start:convert_end]
for item in [
    "vertex.pos.iter().any(|value| !value.is_finite())",
    "let uv = vertex.uv.map(|value| f32::from(value) * uv_step);",
    "uv.iter().any(|value| !value.is_finite())",
    "fn rejects_non_finite_horizon_positions_and_overflowed_uvs()",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: Horizon CPU adapter must reject non-finite geometry: missing {item}")
if "        uv,\n" not in convert_body:
    raise SystemExit("FAIL: converted terrain vertex must use the validated UV array")
print("PASS: Horizon CPU adapter rejects non-finite positions and UV overflow")

if "quads.sort_unstable_by(" not in sort_body:
    raise SystemExit("FAIL: translucent quad sorting must avoid the stable sort's hidden scratch allocation")
if "left.0.cmp(&right.0)" not in sort_body:
    raise SystemExit("FAIL: translucent sorting must preserve deterministic source order for equal distances")
if "quads.sort_by(" in sort_body:
    raise SystemExit("FAIL: translucent sorting regressed to allocation-prone stable sorting")
if "fn translucent_sort_keeps_original_order_for_equal_distances()" not in terrain_source:
    raise SystemExit("FAIL: translucent equal-distance ordering regression test is missing")
print("PASS: translucent sorting is allocation-conscious and deterministic for equal-distance quads")

for item in [
    "#include <cmath>",
    "const auto finite_floats = [](const float* values, std::size_t count)",
    "const auto finite_doubles = [](const double* values, std::size_t count)",
    "std::isfinite(value)",
    "!finite_floats(mvp, 16)",
    "!finite_doubles(camera_position, 3)",
    "!finite_floats(fog_color, 4)",
    "!finite_floats(fog_range, 4)",
    "!std::isfinite(max_section_distance)",
    "Terrain draw parameters must contain only finite values",
]:
    if item not in source:
        raise SystemExit(f"FAIL: renderer must reject non-finite frame parameters: missing {item}")
print("PASS: GLES2 terrain draw rejects NaN and infinity in matrices, camera, fog and distance")

for item in [
    "gles2_hud_runs_cover_vertices(frame.runs, frame.run_count, frame.vertex_count)",
    "HUD draw runs must be ordered, non-overlapping and cover the complete vertex stream",
]:
    if item not in hud_source:
        raise SystemExit(f"FAIL: native HUD must validate complete ordered run coverage: missing {item}")
for item in [
    "inline bool gles2_hud_runs_cover_vertices(",
    "first != next_vertex",
    "count > vertex_count - first",
    "first % 3 != 0 || count % 3 != 0",
    "return next_vertex == vertex_count;",
]:
    if item not in hud_runs:
        raise SystemExit(f"FAIL: HUD run coverage validator is incomplete: missing {item}")
for item in [
    "gles2_hud_runs_cover_vertices(complete_hud_runs, 2, 12)",
    "gles2_hud_runs_cover_vertices(gapped_hud_runs, 2, 12)",
    "gles2_hud_runs_cover_vertices(overlapping_hud_runs, 2, 9)",
    "gles2_hud_runs_cover_vertices(incomplete_hud_runs, 1, 9)",
]:
    if item not in (repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_lod_fade_test.cpp").read_text(encoding="utf-8"):
        raise SystemExit(f"FAIL: native HUD run regression fixture is missing: {item}")
print("PASS: native HUD rejects gaps, overlaps and incomplete triangle-run coverage before GL state changes")

lightmap_start = source.index("bool Gles2TerrainRenderer::update_lightmap(")
lightmap_end = source.index("void Gles2TerrainRenderer::draw_buffer_range(", lightmap_start)
lightmap_body = source[lightmap_start:lightmap_end]
if lightmap_body.find("clear_gl_errors();") > lightmap_body.find("glTexSubImage2D("):
    raise SystemExit("FAIL: lightmap update must clear stale GL errors before uploading")
if "glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 16, 16" not in lightmap_body:
    raise SystemExit("FAIL: lightmap update no longer uploads the full 16x16 texture")
if "TextureUploadState upload_state(GL_TEXTURE1);" not in lightmap_body:
    raise SystemExit("FAIL: lightmap upload must preserve prior GLES2 texture state")
if "glBindTexture(GL_TEXTURE_2D, 0);" in lightmap_body or "glActiveTexture(GL_TEXTURE0);" in lightmap_body:
    raise SystemExit("FAIL: lightmap upload must not reset shared GL state to assumed defaults")
if "glEnable(static_cast<GLenum>(0xdead));" not in native_host:
    raise SystemExit("FAIL: native smoke test must seed a stale GL error before a valid lightmap update")
if "renderer.update_lightmap(lightmap.data(), lightmap.size())" not in native_host:
    raise SystemExit("FAIL: native smoke test must verify a valid lightmap update after stale GL error")
print("PASS: lightmap upload clears stale GL errors and native smoke test exercises recovery")

for item in [
    "self.geometry.opaque.capacity()",
    "self.geometry.cutout.capacity()",
    "self.geometry.solid.capacity()",
    "self.geometry.translucent.capacity()",
    "self.block_entities.capacity()",
    "self.lights.capacity()",
    "self.sprite_layers.capacity()",
    "std::mem::size_of::<Gles2SectionPayload>()",
    "pub const MAX_PENDING_SECTIONS: usize = 512;",
    "self.pending.len() >= MAX_PENDING_SECTIONS",
    "queue_caps_distinct_pending_sections_and_still_coalesces_at_capacity",
    "payload_budget_includes_inline_payload_and_vector_descriptors",
    "payload_budget_counts_reserved_capacity_not_only_live_vertices",
    "packed.try_reserve_exact(capacity)",
]:
    if item not in terrain_source:
        raise SystemExit(f"FAIL: GLES2 queue budget must account for reserved CPU payload memory: missing {item}")
if "payload logical bytes, not allocator capacity" in terrain_source:
    raise SystemExit("FAIL: GLES2 queue documentation must not claim capacity is excluded from its budget")
print("PASS: bounded GLES2 CPU queue budgets reserved vector capacity and caps distinct pending sections")


resize_callback = native_host.index("static void on_window_resized(")
resize_callback_end = native_host.index("static void on_window_destroyed(", resize_callback)
resize_body = native_host[resize_callback:resize_callback_end]
for item in [
    "engine->window != window",
    "engine->surface_width.store(ANativeWindow_getWidth(window))",
    "engine->surface_height.store(ANativeWindow_getHeight(window))",
]:
    if item not in resize_body:
        raise SystemExit(f"FAIL: native window resize callback missing {item}")
if "activity->callbacks->onNativeWindowResized = on_window_resized;" not in native_host:
    raise SystemExit("FAIL: NativeActivity must register its window resize callback")
render_start = native_host.index("static void render_loop(")
render_end = native_host.index("static void stop_renderer(", render_start)
render_body = native_host[render_start:render_end]
for item in [
    "engine->surface_width.load()",
    "engine->surface_height.load()",
    "eglQuerySurface(display, surface, EGL_WIDTH, &resized_width)",
    "eglQuerySurface(display, surface, EGL_HEIGHT, &resized_height)",
    "glViewport(0, 0, width, height)",
]:
    if item not in render_body:
        raise SystemExit(f"FAIL: GLES2 render loop must refresh resized EGL dimensions: missing {item}")
print("PASS: NativeActivity resize callback refreshes the EGL viewport dimensions")


lod_api = [
    "bool upload_lod(",
    "void remove_lod(",
    "void clear_lods();",
    "std::size_t lod_count() const",
    "std::map<std::array<std::int32_t, 3>, SectionBuffers> lods_;",
]
lod_impl = [
    "bool Gles2TerrainRenderer::upload_lod(",
    "kMaximumResidentLods = 256",
    "key[2] > 22",
    "opaque_count % 3 != 0 || cutout_count % 3 != 0",
    "translucent_count % 3 != 0",
    "GLES2 temporary plus resident VBO budget exceeded for LOD",
    "GLES2 LOD VBO replacement peak exceeds the 48 MiB old+new budget",
    "resident_bytes_ = resident_bytes_ - previous_bytes + replacement_bytes",
    "void Gles2TerrainRenderer::remove_lod(",
    "void Gles2TerrainRenderer::clear_lods()",
]
for item in lod_api:
    if item not in header:
        raise SystemExit(f"FAIL: separate far-LOD residency API missing {item}")
for item in lod_impl:
    if item not in source:
        raise SystemExit(f"FAIL: separate far-LOD residency implementation missing {item}")
if "lods_.clear();" not in source[source.index("void Gles2TerrainRenderer::abandon_context()"):]:
    raise SystemExit("FAIL: EGL context abandonment must discard stale far-LOD buffer names")
if "clear_lods();" not in source[source.index("void Gles2TerrainRenderer::release()"):]:
    raise SystemExit("FAIL: renderer teardown must release far-LOD buffers before EGL teardown")
if "resident_bytes_ += entry.second.byte_size;" not in source[source.index("void Gles2TerrainRenderer::clear_sections()"):]:
    raise SystemExit("FAIL: clearing near sections must retain accurate shared far-LOD GPU accounting")
print("PASS: far LOD tiles have separate bounded residency, atomic VBO replacement and shared GPU budget")
print("PASS: LOD eviction, clear, EGL abandonment and renderer teardown maintain buffer accounting")

# Frame::view_proj contains projection, bob/spin and camera rotation, but no
# camera translation. Horizon's section/LOD keys remain world-space, so both
# clip-space transforms and AABB tests must subtract the frame camera.
# Keep absolute origins for stable section identity; shader fog derives both
# distance metrics from the same camera-relative world position.
for item in [
    "vec4 clip = u_mvp * vec4(world_position - u_camera_position, 1.0);",
    "clip.z = 2.0 * clip.z - clip.w;",
    "gl_Position = clip;",
    "void Gles2TerrainRenderer::draw_sections(const float* mvp, const double camera_position[3],",
    "const double world_origin[3] = {",
    "static_cast<double>(entry.first[0]) * kSectionSize",
    "static_cast<double>(entry.first[1]) * kSectionSize",
    "static_cast<double>(entry.first[2]) * kSectionSize",
    "gles2_camera_relative_origin(world_origin, camera_position, relative_origin)",
    "const float relative_camera[3] = {0.0f, 0.0f, 0.0f};",
    "double distance_squared",
    "gles2_aabb_intersects_clip(mvp, relative_origin, entry.second.bounds)",
    "vec3 camera_relative_position = world_position - u_camera_position;",
    "v_fog_distance = vec2(",
    "length(camera_relative_position),",
    "max(length(camera_relative_position.xz), abs(camera_relative_position.y)));",
]:
    if item not in source:
        raise SystemExit(f"FAIL: terrain/LOD must use camera-relative clip coordinates: missing {item}")
if source.count("gles2_aabb_intersects_clip(mvp, relative_origin, entry.second.bounds)") != 2:
    raise SystemExit("FAIL: both near sections and far LOD tiles must cull in camera-relative space")
if source.count("gles2_camera_relative_origin(world_origin, camera_position, relative_origin)") != 2:
    raise SystemExit("FAIL: both near sections and far LOD tiles must validate f64 subtraction before narrowing to f32")
if "gl_Position = u_mvp * vec4(world_position, 1.0);" in source:
    raise SystemExit("FAIL: absolute world-space terrain origin is still sent to a camera-relative view-projection matrix")
for item in [
    "inline bool gles2_camera_relative_origin(",
    "const double relative = world_origin[axis] - camera_position[axis];",
    "std::abs(relative) > static_cast<double>(std::numeric_limits<float>::max())",
    "relative_origin[axis] = static_cast<float>(relative);",
]:
    if item not in mesh_bounds:
        raise SystemExit(f"FAIL: checked f64 camera-relative origin helper is incomplete: missing {item}")
if "LOD camera-relative origin is outside the finite GLES2 coordinate range" not in source:
    raise SystemExit("FAIL: LOD must reject camera-relative origins that cannot be represented by GLES2 floats")
if "const double large_world_origin[3] = {1600000000.0, 64.0, 1600000000.0}" not in native_host or "large_relative_origin[0] != 16.0f" not in native_host:
    raise SystemExit("FAIL: native smoke test must prove a 16-block offset survives large-world f64 subtraction")
if "const double camera_position[3]" not in bridge_header or "const double camera_position[3]" not in bridge_source:
    raise SystemExit("FAIL: native C ABI must preserve the Frame camera as f64 until world-origin subtraction")
if "camera: *const f64" not in android_build_patch or "camera: &[f64; 3]" not in android_build_patch:
    raise SystemExit("FAIL: Rust FFI and Runtime must preserve the Frame camera as f64")
if source.count("relative_camera, fog_color") != 3:
    raise SystemExit("FAIL: terrain solid/translucent draws must use camera-relative fog distance after f64 subtraction")
if "static_cast<float>(entry.first[0]) * kSectionSize" in source or "static_cast<float>(entry.first[1]) * kSectionSize" in source or "static_cast<float>(entry.first[2]) * kSectionSize" in source:
    raise SystemExit("FAIL: absolute section coordinates are narrowed to f32 before camera subtraction")
print("PASS: near terrain and far LOD transform/cull relative to the live camera while preserving camera-relative spherical/cylindrical fog metrics")

# Match WGPU's component-specific ALPHA_BLENDING factors for ordinary entity
# materials. GLES2 glBlendFunc applies one factor pair to both RGB and alpha;
# that is not equivalent because WGPU uses One for the source alpha component.
entity_draw_start = source.find("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_draw_end = source.find("bool Gles2TerrainRenderer::clear_depth_for_hand()", entity_draw_start)
if min(entity_draw_start, entity_draw_end) < 0:
    raise SystemExit("FAIL: could not isolate native entity material draw state")
entity_draw = source[entity_draw_start:entity_draw_end]
additive_branch = entity_draw.find("if (additive) {")
additive_blend = entity_draw.find("glBlendFunc(GL_SRC_ALPHA, GL_ONE);", additive_branch)
ordinary_branch = entity_draw.find("} else {", additive_blend)
ordinary_blend = entity_draw.find(
    "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,", ordinary_branch
)
ordinary_alpha = entity_draw.find("GL_ONE, GL_ONE_MINUS_SRC_ALPHA);", ordinary_blend)
if min(additive_branch, additive_blend, ordinary_branch, ordinary_blend, ordinary_alpha) < 0 or not (
    additive_branch < additive_blend < ordinary_branch < ordinary_blend < ordinary_alpha
):
    raise SystemExit("FAIL: ordinary entity alpha blending must match WGPU ALPHA_BLENDING while additive remains SRC_ALPHA/ONE")
if "let alpha_blend = wgpu::BlendState::ALPHA_BLENDING;" not in pinned_gfx:
    raise SystemExit("FAIL: pinned WGPU ordinary entity pipeline no longer uses ALPHA_BLENDING; re-audit native factors")
additive_start = pinned_gfx.find("let additive_descriptor = wgpu::RenderPipelineDescriptor")
additive_end = pinned_gfx.find("let additive_pipeline =", additive_start)
if min(additive_start, additive_end) < 0:
    raise SystemExit("FAIL: pinned WGPU additive entity pipeline could not be isolated")
additive_pipeline = pinned_gfx[additive_start:additive_end]
if additive_pipeline.count("src_factor: wgpu::BlendFactor::SrcAlpha") != 2 or additive_pipeline.count("dst_factor: wgpu::BlendFactor::One") != 2:
    raise SystemExit("FAIL: pinned WGPU additive colour and alpha factors changed; re-audit GLES2 additive blend")
if 'entry_point: Some("fs_celestial")' not in additive_pipeline:
    raise SystemExit("FAIL: pinned WGPU additive entity pipeline no longer uses fs_celestial; re-audit GLES2 additive shader mode")
if "fn fs_celestial(in: Out)" not in pinned_entity_shader or "return textureSample(atlas, atlas_sampler, in.uv) * in.color * in.light_color;" not in pinned_entity_shader:
    raise SystemExit("FAIL: pinned WGPU fs_celestial sample/colour/light contract changed; re-audit GLES2 additive shader")
if "const float celestial_mode = celestial ? 1.0f : (additive ? 2.0f : 0.0f);" not in entity_draw:
    raise SystemExit("FAIL: every native additive entity batch must select the fs_celestial-equivalent shader mode")
if not re.search(
    r"if\s*\(u_celestial\s*>\s*1\.5\)\s*\{.*?gl_FragColor\s*=\s*texel\s*\*\s*v_color\s*\*\s*vec4\(light,\s*1\.0\)",
    source,
    re.S,
):
    raise SystemExit("FAIL: GLES2 additive mode must return texture * vertex colour * light before alpha cutoff and fog")
for marker in (
    "glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);",
    "glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);",
    "glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_),",
):
    if marker not in source:
        raise SystemExit("FAIL: TerrainDrawBindings must preserve/restore separate RGB and alpha blend factors: " + marker)
print("PASS: ordinary entity RGB/alpha factors match WGPU ALPHA_BLENDING; every additive entity batch matches WGPU fs_celestial and SRC_ALPHA/ONE; GL state restoration remains exact")

