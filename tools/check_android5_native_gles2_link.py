#!/usr/bin/env python3
"""Check that Horizon's Android cdylib links the reusable GLES2 backend."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_native_gles2_link.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
native = root / "crates/horizon-android/gles2-native"
required = (
    "gles2_mesh_bounds.h",
    "gles2_lod_fade.h",
    "gles2_section_visibility.h",
    "gles2_terrain_renderer.h",
    "gles2_terrain_renderer.cpp",
    "gles2_hud_renderer.h",
    "gles2_hud_renderer.cpp",
    "gles2_weather_renderer.h",
    "gles2_weather_renderer.cpp",
    "gles2_border_renderer.h",
    "gles2_border_renderer.cpp",
    "gles2_entity_outline_contract.h",
    "gles2_entity_outline_renderer.h",
    "gles2_entity_outline_renderer.cpp",
    "gles2-stars-renderer.h",
    "gles2-stars-renderer.cpp",
    "gles2-line-renderer.h",
    "gles2-line-renderer.cpp",
    "horizon_terrain_adapter.h",
    "horizon_terrain_adapter.cpp",
    "horizon_gles2_bridge.h",
    "horizon_gles2_frame_v1.h",
    "horizon_gles2_bridge.cpp",
    "gles2-sky-background.h",
    "gles2-sky-background.cpp",
    "horizon_egl_owner.h",
    "horizon_egl_owner.cpp",
)
for name in required:
    if not (native / name).is_file():
        raise SystemExit(f"FAIL: missing linked native source {name}")
    prototype_source = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp" / name)
    # Patcher writes may normalize CRLF to LF on Windows. Compare source text,
    # not transport-level line endings, so the check detects stale code only.
    if (name not in {"horizon_gles2_bridge.h", "horizon_gles2_bridge.cpp"}
            and prototype_source.is_file()
            and (native / name).read_text(encoding="utf-8") != prototype_source.read_text(encoding="utf-8")):
        raise SystemExit(f"FAIL: generated native source {name} is stale versus the reviewed GLES2 source")
    print(f"PASS: native source {name}")

frame_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h").read_text(encoding="utf-8")
bridge_header = (native / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
bridge_cpp = (native / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
for marker in ("struct PavoSliceV1", "struct PavoFrameFieldV1", "struct alignas(8) PavoGles2FrameV1", "FrameValidation validate_frame"):
    if marker not in frame_header:
        raise SystemExit(f"FAIL: native Frame v1 ABI header is missing {marker}")
if "pavo_gles2_validate_frame_v1" not in bridge_header or "validate_frame(frame, expected_window_generation)" not in bridge_cpp:
    raise SystemExit("FAIL: Frame v1 validation is not exposed through the linked native bridge")
for symbol in ("pavo_gles2_initialize_lines", "pavo_gles2_reserve_lines", "pavo_gles2_draw_lines", "pavo_gles2_clear_depth_for_hand"):
    if symbol not in bridge_header or symbol not in bridge_cpp:
        raise SystemExit(f"FAIL: GLES2 outline/debug line bridge is missing {symbol}")
for symbol in ("pavo_gles2_draw_celestial_batch", "pavo_gles2_draw_crumbling_batch", "pavo_gles2_prepare_crumbling_atlas"):
    if symbol not in bridge_header or symbol not in bridge_cpp:
        raise SystemExit(f"FAIL: GLES2 world material pass bridge is missing {symbol}")
if "pavo_gles2_atlas_preflight" not in bridge_header or "pavo_gles2_atlas_preflight" not in bridge_cpp:
    raise SystemExit("FAIL: bounded terrain atlas preflight is not exposed through the C++ bridge")
for symbol in ("pavo_gles2_prepare_stars", "pavo_gles2_draw_stars"):
    if symbol not in bridge_header or symbol not in bridge_cpp:
        raise SystemExit(f"FAIL: GLES2 night-stars bridge is missing {symbol}")
for symbol in ("pavo_gles2_prepare_entity_outline", "pavo_gles2_draw_entity_outline"):
    if symbol not in bridge_header or symbol not in bridge_cpp:
        raise SystemExit(f"FAIL: GLES2 field-40 entity-outline bridge is missing {symbol}")
if "pavo_gles2_upload_hud_patches" not in bridge_header or "pavo_gles2_upload_hud_patches" not in bridge_cpp:
    raise SystemExit("FAIL: shared HudAtlas pre-world patch upload is not exposed through the C++ bridge")
print("PASS: Frame v1 descriptor header and validation bridge are part of the Android cdylib source set")

native_terrain = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
for marker in (
    "varying mediump vec2 v_glint_uv;",
    "uniform float u_crumbling;",
    "uniform vec2 u_crumbling_sprite;",
    "CRUMBLING_UV_BEGIN",
    "floor(fract(v_uv) * extent)",
    "glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO)",
    "glPolygonOffset(1.0f, 10.0f)",
    "bool Gles2TerrainRenderer::prepare_crumbling_atlas(",
    "glCopyTexSubImage2D(",
    "GL_FRAMEBUFFER_COMPLETE",
    "crumbling_stage_count_",
    "crumbling_stage_texture_",
    "local.glint_uv[0] = static_cast<float>(stage_index);",
    "vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));",
):
    if marker not in native_terrain:
        raise SystemExit(f"FAIL: native GLES2 crumbling material pass is missing {marker}")
print("PASS: native GLES2 mediump-safe pre-copied crumbling textures, blend and depth-bias path")

build = root / "crates/horizon-android/build.rs"
if not build.is_file():
    raise SystemExit("FAIL: missing horizon-android/build.rs")
text = build.read_text(encoding="utf-8")
for marker in (
    'target != "android"',
    '.cpp(true)',
    '.file(native.join("horizon_gles2_bridge.cpp"))',
    '"horizon_gles2_frame_v1.h",',
    '"gles2_section_visibility.h",',
    'cargo:rustc-link-lib=EGL',
    'cargo:rustc-link-lib=GLESv2',
    '.file(native.join("horizon_egl_owner.cpp"))',
    '.file(native.join("gles2_hud_renderer.cpp"))',
    '.file(native.join("gles2_weather_renderer.cpp"))',
    '.file(native.join("gles2_border_renderer.cpp"))',
    '"gles2_entity_outline_contract.h",',
    '"gles2_entity_outline_renderer.h",',
    '.file(native.join("gles2_entity_outline_renderer.cpp"))',
    '.file(native.join("horizon_terrain_adapter.cpp"))',
    '.file(native.join("gles2-stars-renderer.cpp"))',
    '.file(native.join("gles2-line-renderer.cpp"))',
    '.file(native.join("gles2-sky-background.cpp"))',
):
    if marker not in text:
        raise SystemExit(f"FAIL: Android native build is missing {marker}")
    print(f"PASS: {marker}")
if ('for file in [' not in text or 'native.join(file)' not in text
        or '"horizon_gles2_frame_v1.h",' not in text
        or '"gles2_border_renderer.h",' not in text
        or '"gles2_entity_outline_contract.h",' not in text
        or '"gles2_entity_outline_renderer.h",' not in text):
    raise SystemExit("FAIL: Frame v1 and border headers must trigger incremental native C++ rebuilds")
print("PASS: Frame v1 and world-border headers participate in Cargo native rebuild tracking")

cargo = (root / "crates/horizon-android/Cargo.toml").read_text(encoding="utf-8")
if '[build-dependencies]' not in cargo or 'cc = "1.2"' not in cargo:
    raise SystemExit("FAIL: cc build dependency is not installed")
print("PASS: cc build dependency")

cmake = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt").read_text(encoding="utf-8")
if "gles2-line-renderer.cpp" not in cmake:
    raise SystemExit("FAIL: GLES2 prototype CMake target omits the outline/debug renderer")
print("PASS: GLES2 prototype CMake target includes the outline/debug renderer")
for source in ("gles2_hud_renderer.cpp", "gles2_weather_renderer.cpp", "gles2_border_renderer.cpp", "gles2_entity_outline_renderer.cpp", "gles2-stars-renderer.cpp"):
    if source not in cmake:
        raise SystemExit(f"FAIL: GLES2 prototype CMake target omits {source}")
    print(f"PASS: GLES2 prototype CMake target includes {source}")

rust_ffi = root / "crates/horizon-android/gles2_native.rs"
if not rust_ffi.is_file():
    raise SystemExit("FAIL: missing Rust FFI owner")
ffi_text = rust_ffi.read_text(encoding="utf-8")
weather_header = (native / "gles2_weather_renderer.h").read_text(encoding="utf-8")
for marker in (
    "pub(crate) struct Gles2WeatherVertex {",
    "pub light_color: [f32; 4],",
    "std::mem::size_of::<Gles2WeatherVertex>() == 56",
    "std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40",
    "fn weather_vertex_light_color(",
    "dynamic_light::level_at(position, dynamic_lights)",
    "lightmap: &[u8; 16 * 16 * 4]",
    "light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?",
):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust weather vertex ABI/lightmap decoder is missing {marker}")
if "Frame v1 dynamic block lights are active" in ffi_text:
    raise SystemExit("FAIL: Rust weather decoder still rejects active Frame v1 dynamic lights")
for marker in (
    "struct Gles2WeatherVertex",
    "float light_color[4];",
    "sizeof(Gles2WeatherVertex) == 56",
    "offsetof(Gles2WeatherVertex, light_color) == 40",
):
    if marker not in weather_header:
        raise SystemExit(f"FAIL: C++ weather vertex ABI is missing {marker}")
print("PASS: Rust/C++ weather vertex ABI is 56 bytes and carries per-vertex CPU lightmap samples")
for marker in (
    "fn pavo_gles2_initialize_border(",
    "mips.as_ptr(), mips.len(), width, height, levels",
    "fn pavo_gles2_prepare_border(",
    "fn pavo_gles2_draw_border(",
    "pub(crate) fn initialize_border(",
    "pub(crate) fn prepare_border(",
    "pub(crate) fn draw_border(",
    "fn pavo_gles2_prepare_crumbling_atlas(",
    "pub(crate) fn prepare_crumbling_atlas(",
    "pavo_gles2_prepare_crumbling_atlas(handle, vertices.as_ptr(), vertices.len(), sprite_size.as_ptr())",
):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust FFI is missing the pre-clear crumbling atlas contract: {marker}")
print("PASS: Rust FFI validates and pre-copies destroy-stage sprites before frame clear")
initialize_start = ffi_text.find("pub(crate) fn initialize(")
initialize_end = ffi_text.find("pub(crate) fn upload_section(", initialize_start)
initialize_body = ffi_text[initialize_start:initialize_end] if initialize_start >= 0 and initialize_end > initialize_start else ""
if "let handle = self.check_owner()?;" not in initialize_body or "lines.is_empty()" in initialize_body:
    raise SystemExit("FAIL: GLES2 initialization must always validate the owner and initialize GPU resources; line-batch early return leaked into initialize")
print("PASS: GLES2 initialize cannot be bypassed by an unrelated empty line batch")
for marker in (
    "fn pavo_gles2_frame_v1_read_fields(",
    "fn pavo_gles2_initialize_lines(",
    "fn pavo_gles2_reserve_lines(",
    "fn pavo_gles2_draw_lines(",
    "fn pavo_gles2_upload_hud_patches(",
    "fn pavo_gles2_clear_depth_for_hand(",
    "fn pavo_gles2_draw_celestial_batch(",
    "fn pavo_gles2_draw_crumbling_batch(",
    "fn pavo_gles2_prepare_entity_outline(",
    "fn pavo_gles2_draw_entity_outline(",
    "fn pavo_gles2_atlas_preflight(",
    "pub(crate) struct NativeFrameFieldViews<'frame>",
    "PhantomData<&'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1>",
    "pub(crate) fn field(&self, field_id: u32)",
    "pub(crate) fn validate_frame_v1",
    "pub(crate) fn upload_hud_patches(",
    "pub(crate) fn clear_depth_for_hand(",
    "pub(crate) fn draw_celestial_batch(",
    "pub(crate) fn draw_crumbling_batch(",
    "pub(crate) fn prepare_entity_outline(",
    "pub(crate) fn draw_entity_outline(",
    "pub(crate) fn preflight_atlas(",
    "handle, sprite_pixel_bytes, layers, sprite_size, &mut packed_bytes,",
    "horizon_client_render::gles2_frame_v1::PavoGles2FrameV1",
    "self.check_owner()?",
    "self.active_generation != Some(generation)", "u32::try_from(generation.get())",
    "fn pavo_gles2_initialize_sky_background(",
    "fn pavo_gles2_draw_sky_background(",
):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust native owner is missing Frame v1 validation bridge: {marker}")
    print(f"PASS: Frame v1 native FFI {marker}")
native_patcher = (Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
for marker in (
    "pub(crate) fn hand_layers_supported(",
    "pub(crate) fn celestial_layers_supported(",
    "pub(crate) fn end_sky_uv_supported(",
    "matches!(layer & 0xffff, 0 | 7 | 8 | 32 | 33 | 36)",
    "hand_materials_accept_only_supported_vanilla_entity_and_glint_overlays",
    "celestial_materials_accept_only_sky_body_overlay_and_known_tiers",
    "end_sky_atlas_uv_must_be_a_finite_normalized_rectangle",
    "counts: [usize; 6]",
    "pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;",
    "pub(crate) fn decode_frame_v1_entity_outline_vertices_into(",
    "native.color = color.to_le_bytes();",
):
    if marker not in native_patcher:
        raise SystemExit(f"FAIL: generated GLES2 hand pass is missing {marker}")
    print(f"PASS: generated hand pass {marker}")
if "if self.abandoned {" not in ffi_text or "GLES2 backend handle was abandoned after context loss" not in ffi_text:
    raise SystemExit("FAIL: abandoned GLES2 handle can still pass the FFI owner guard")
for marker in ("fn pavo_gles2_initialize_lines(", "fn pavo_gles2_reserve_lines(", "fn pavo_gles2_draw_lines(", "pub(crate) fn ensure_lines_initialized(", "pub(crate) fn draw_lines("):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust GLES2 line FFI is missing {marker}")

for marker in ('use horizon_render_api::WindowGeneration;', 'unsafe extern "C"', "pub(crate) struct Backend", "active_generation: Option<WindowGeneration>", "self.active_generation = Some(generation);", "Stale GLES2 initialization generation", "pavo_gles2_upload_section", "pavo_gles2_update_lightmap", "copy_section_vertices", "visible_solid_triangle_ranges_packed"):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust GLES2 FFI missing {marker}")
    print(f"PASS: Rust FFI {marker}")

initialize_ffi = ffi_text.split("pub(crate) fn initialize", 1)[1]
for marker in (
    "if layers == 0 || sprite_size <= 0",
    ".checked_mul(sprite_size as usize)",
    ".and_then(|edge| edge.checked_mul(sprite_size as usize))",
    ".and_then(|pixels| pixels.checked_mul(4))",
    "if sprite_pixels.len() != expected_sprite_bytes",
    "Sprite atlas must contain exactly layers × size × size × 4 RGBA bytes",
):
    if marker not in initialize_ffi:
        raise SystemExit(f"FAIL: GLES2 atlas input validation is missing {marker}")
    print(f"PASS: GLES2 atlas input validation {marker}")

egl_rust = root / "crates/horizon-client/src/android/gles2_egl.rs"
if not egl_rust.is_file():
    raise SystemExit("FAIL: missing Rust EGL owner")
egl_text = egl_rust.read_text(encoding="utf-8")
for marker in ("pub(crate) struct Runtime", "pavo_egl_create", "pavo_egl_swap", "pavo_egl_suspend", "pavo_egl_resume", "pavo_egl_context_generation", "pub(crate) fn suspend", "pub(crate) fn resume", "pub(crate) fn clear_sections", "context_generation", "initialized: bool", "RawWindowHandle::AndroidNdk", "glowing_scratch: Vec<super::gles2_native::Gles2EntityVertex>", "self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;", "self.renderer.draw_entity_outline(&native_mvp)?;"):
    if marker not in egl_text:
        raise SystemExit(f"FAIL: Rust EGL owner missing {marker}")
    print(f"PASS: Rust EGL {marker}")

runtime_impl = egl_text.split("impl Runtime {", 1)[1]
runtime_resume = runtime_impl.split("pub(crate) fn resume", 1)[1].split("pub(crate) fn is_initialized", 1)[0]
resume_order = ("let generation = self.egl.resume(window)?;", "let context_changed = generation != self.context_generation;", "if context_changed {", "self.renderer = super::gles2_native::Backend::new()?;", "self.initialized = false;", "if self.initialized {", "return Ok(context_changed);", "let restore = (|| -> Result<(), String> {", "if let Err(error) = restore {", "return Err(error);", "self.initialized = true;", "self.context_generation = generation;")
if ("let replacement = CachedSection {\n            solid, translucent, ranges, sprite_layers, block_entities, visibility,\n            uploaded_at: std::time::Instant::now(),\n        };" not in egl_text
        or "self.renderer.upload_section(key, &replacement.solid, &replacement.translucent, &replacement.ranges)?;" not in egl_text
        or "self.cached_sections.insert(key, replacement);" not in egl_text):
    raise SystemExit("FAIL: terrain staging allocations are not moved into the recovery cache after successful upload")
if "cached_solid.extend_from_slice(solid)" in egl_text or "cached_translucent.extend_from_slice(translucent)" in egl_text:
    raise SystemExit("FAIL: terrain recovery cache duplicates staging buffers")
print("PASS: terrain staging buffers move into recovery cache without duplicate allocations")

for marker in ("cached_assets: Option<CachedAssets>", "cached_sections: std::collections::HashMap", "visibility: u64,", "occlusion: Option<horizon_client_render::gfx::occlusion::Occlusion>", "occlusion_update_valid: bool", "visible_section_keys: Vec<[i32; 3]>", "block_entity_revision: u64,", "block_entity_revision: 0,", "fn next_block_entity_revision(current: u64) -> Result<u64, String>", "fn visit_cached_block_entities<'a>(", "pub(crate) fn block_entity_revision(&self) -> u64", "pub(crate) fn visit_block_entities(", "visit_cached_block_entities(self.cached_sections.values(), visitor);", "self.block_entity_revision = next_block_entity_revision;", "self.block_entity_revision = revision;", "animated_layers: std::collections::HashMap", "sprite_pixels: Arc<[u8]>", "solid: Vec<super::gles2_native::HorizonTerrainVertex>", "translucent: Vec<super::gles2_native::HorizonTerrainVertex>", "ranges: Vec<u32>", "sprite_pixels: Arc::from(cached_sprites)", "let keys: Vec<_> = self.cached_sections.keys()", ".filter(|key| key[0] == x && key[2] == z).copied().collect();", "occlusion.remove_column(x, z);", "for key in keys { self.cached_sections.remove(&key); }", "for (key, section) in &self.cached_sections", "for (layer, pixels) in &assets.animated_layers", "assets.lightmap = replacement", "assets.animated_layers.insert(layer, replacement)", "self.initialized = true;"):
    if marker not in egl_text:
        raise SystemExit(f"FAIL: GLES2 Runtime CPU cache lifecycle is incomplete: {marker}")
    print(f"PASS: context recovery cache {marker}")

remove_column_body = egl_text.split("pub(crate) fn remove_column", 1)[1].split("pub(crate) fn clear_sections", 1)[0]
for marker in (
    "let retain_for_cutout = self.lod_cutout.contains(&(x, z));",
    "let fade_for_lod = !retain_for_cutout",
    "self.lod_retiring_sections.extend(keys);",
    "self.renderer.set_section_lod_retiring(key, true)?;",
    "self.renderer.remove_column(x, z)?;",
    "occlusion.remove_column(x, z);",
    "self.visible_section_keys.retain(|key| key[0] != x || key[2] != z);",
    "for key in keys { self.cached_sections.remove(&key); }",
    "self.recovery_cache_bytes = remaining_bytes;",
):
    if marker not in remove_column_body:
        raise SystemExit(f"FAIL: GLES2 column eviction does not preserve LOD/cache ownership: {marker}")
    print(f"PASS: column eviction preserves LOD/cache ownership {marker}")

clear_sections_body = egl_text.split("pub(crate) fn clear_sections", 1)[1].split("pub(crate) fn draw_sections", 1)[0]
for marker in (
    "occlusion.clear();",
    "self.occlusion_update_valid = false;",
    "self.visible_section_keys.clear();",
    "self.apply_occlusion = false;",
):
    if marker not in clear_sections_body:
        raise SystemExit(f"FAIL: GLES2 clear_sections leaves stale cave-occlusion state: {marker}")

for marker in (
    "decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?",
    "self.prepare_visible_sections(frame_cave_culling)?;",
    "pub(crate) fn update_occlusion(",
    "occlusion.update(glam::DVec3::from_array(camera), (distance / 16.0) as i32 + 2);",
    "if occlusion.contains((key[0], key[1], key[2]))",
    "self.detail_min_y,",
    "visibility: u64,",
    "occlusion.set((key[0], key[1], key[2]), replacement.visibility);",
):
    if marker not in egl_text:
        raise SystemExit(f"FAIL: GLES2 native cave-culling handoff is incomplete: {marker}")

for marker in (
    "world_min_y: i32,",
    "visible_keys: *const [i32; 3]",
    "visible_key_count: usize",
    "apply_visibility: i32",
    "visible_keys: &[[i32; 3]], apply_visibility: bool,",
    "let visible_keys_ptr = if visible_keys.is_empty()",
    "else { visible_keys.as_ptr() }",
    "visible_keys_ptr, visible_keys.len(), i32::from(apply_visibility)",
):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust GLES2 FFI cave-culling handoff is incomplete: {marker}")

if 'Some("the chunk visibility graph and cave-occlusion traversal")' in egl_text:
    raise SystemExit("FAIL: field19 is implemented but the old cave-culling preflight rejection remains")
for marker in (
    "fn update_native_occlusion(",
    "self.update_occlusion(generation, camera, distance)",
):
    if marker not in egl_text:
        raise SystemExit(f"FAIL: NativeTerrainStreamBackend does not forward cave-occlusion updates: {marker}")

for marker in (
    "const std::int32_t (*visible_keys)[3]",
    "std::size_t visible_key_count",
    "bool apply_visibility",
    "std::int32_t world_min_y",
    "pavo::section_key_is_visible(",
    "static_cast<double>(world_min_y) + static_cast<double>(entry.first[1]) * kSectionSize",
):
    if marker not in native_terrain:
        raise SystemExit(f"FAIL: native GLES2 section visibility filter is missing {marker}")
visibility_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_section_visibility.h").read_text(encoding="utf-8")
for marker in ("inline bool section_key_is_visible(", "while (low < high)", "candidate[0] == key[0] && candidate[1] == key[1] && candidate[2] == key[2]"):
    if marker not in visibility_header:
        raise SystemExit(f"FAIL: native visible-key binary search is incomplete: {marker}")
for marker in ("pavo_gles2_draw_sections(", "const std::int32_t (*visible_keys)[3]", "visible_key_count", "apply_visibility", "world_min_y"):
    if marker not in bridge_header or marker not in bridge_cpp:
        raise SystemExit(f"FAIL: cave-occlusion visible-key C ABI is incomplete: {marker}")

resume_positions = [runtime_resume.find(marker) for marker in resume_order]
if any(position < 0 for position in resume_positions) or resume_positions != sorted(resume_positions):
    raise SystemExit("FAIL: Runtime does not invalidate and replace GLES2 resources in context-loss order")
initialize_body = egl_text.split("pub(crate) fn initialize", 1)[1].split("pub(crate) fn suspend", 1)[0]
allocation_markers = ("cached_sprites.try_reserve_exact(sprite_pixels.len())", "cached_lightmap.try_reserve_exact(lightmap.len())", "let cached_assets = CachedAssets")
allocation_positions = [initialize_body.find(marker) for marker in allocation_markers]
native_initialize = initialize_body.find("self.renderer.initialize")
cache_publish = initialize_body.find("self.cached_assets = Some(cached_assets)")
initialized_publish = initialize_body.find("self.initialized = true;")
if any(position < 0 for position in allocation_positions) or native_initialize < 0 or cache_publish < 0 or initialized_publish < 0:
    raise SystemExit("FAIL: GLES2 initialization is missing preallocated recovery data or success publication")
if allocation_positions != sorted(allocation_positions) or allocation_positions[-1] > native_initialize or native_initialize > cache_publish or cache_publish > initialized_publish:
    raise SystemExit("FAIL: recovery cache must be fully allocated before GPU initialization and published only after upload succeeds")
print("PASS: recovery cache allocations precede GPU initialization and publication follows successful upload")

egl_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.h").read_text(encoding="utf-8")
egl_cpp = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp").read_text(encoding="utf-8")
bridge_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h").read_text(encoding="utf-8")
bridge_cpp = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
if "int pavo_gles2_draw_sections(" not in bridge_header or "return 1;" not in bridge_cpp:
    raise SystemExit("FAIL: GLES2 terrain draw status is not propagated through the native bridge")
rust_native_text = (root / "crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
draw_ffi = rust_native_text.split("fn pavo_gles2_draw_sections", 1)[1].split(") -> i32;", 1)[0] + ") -> i32;"
if "-> i32" not in draw_ffi:
    raise SystemExit("FAIL: Rust GLES2 FFI does not receive native draw status")
for marker in ("world_min_y: i32", "visible_keys: *const [i32; 3]", "visible_key_count: usize", "apply_visibility: i32"):
    if marker not in draw_ffi:
        raise SystemExit(f"FAIL: Rust GLES2 draw FFI is missing cave-culling argument {marker}")
if "if ok == 1 { Ok(()) } else { Err(self.native_error()) }" not in rust_native_text:
    raise SystemExit("FAIL: Rust terrain draw wrapper discards native draw errors")
print("PASS: terrain draw status crosses C++ and Rust FFI")

generated_bridge_header = (native / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
generated_bridge_cpp = (native / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
for symbol in ("pavo_gles2_initialize_sky_background", "pavo_gles2_draw_sky_background", "pavo_gles2_draw_celestial_batch"):
    if symbol not in generated_bridge_header or symbol not in generated_bridge_cpp:
        raise SystemExit(f"FAIL: generated sky background bridge is missing {symbol}")
for lifecycle in ("sky_background.release()", "sky_background.abandon_context()"):
    if lifecycle not in generated_bridge_cpp:
        raise SystemExit(f"FAIL: generated sky renderer lifecycle is missing {lifecycle}")
print("PASS: generated sky renderer FFI and context lifecycle")

for marker in ("pavo_egl_context_generation", "pavo_egl_suspend", "pavo_egl_resume"):
    if marker not in egl_header or marker not in egl_cpp:
        raise SystemExit(f"FAIL: native EGL lifecycle is missing {marker}")
    print(f"PASS: native EGL lifecycle {marker}")
generated_egl_cpp = (native / "horizon_egl_owner.cpp").read_text(encoding="utf-8")
generated_suspend_start = generated_egl_cpp.find('extern "C" int pavo_egl_suspend(')
generated_suspend_end = generated_egl_cpp.find('extern "C" int pavo_egl_resume(', generated_suspend_start)
generated_suspend = generated_egl_cpp[generated_suspend_start:generated_suspend_end]
if (generated_suspend_start < 0 or generated_suspend_end < 0
        or generated_suspend.count("glFinish();") != 1
        or generated_suspend.find("glFinish();") > generated_suspend.find("eglMakeCurrent(owner->display, EGL_NO_SURFACE")):
    raise SystemExit("FAIL: generated EGL suspend must drain GLES once before unbind/surface destruction")
if "glFinish()" in generated_egl_cpp[generated_egl_cpp.find('extern "C" int pavo_egl_swap('):generated_egl_cpp.find('extern "C" void pavo_egl_destroy(')]:
    raise SystemExit("FAIL: GLES lifecycle drain must not enter the per-frame swap path")
generated_teardown_start = generated_egl_cpp.find("bool teardown(PavoEglOwner* owner) {")
generated_teardown_end = generated_egl_cpp.find("void discard_failed_creation(", generated_teardown_start)
generated_teardown = generated_egl_cpp[generated_teardown_start:generated_teardown_end]
if (generated_teardown_start < 0 or generated_teardown_end < 0
        or generated_teardown.count("glFinish();") != 1
        or generated_teardown.find("glFinish();") > generated_teardown.find("eglMakeCurrent(owner->display, EGL_NO_SURFACE")
        or "eglGetCurrentContext() == owner->context" not in generated_teardown):
    raise SystemExit("FAIL: generated EGL teardown must drain GL deletes before unbind when the owner context is current")
print("PASS: generated EGL suspend and teardown drain GLES once before unbind; no per-frame glFinish")
if "++owner->context_generation" not in egl_cpp:
    raise SystemExit("FAIL: EGL context generation is not advanced after context recreation")
if "bool recreate_context(PavoEglOwner* owner)" not in egl_cpp or "return recreate_context(owner) ? 1 : 0;" not in egl_cpp:
    raise SystemExit("FAIL: EGL_CONTEXT_LOST cannot recover while the Android surface remains attached")
if "fn ensure_context_current(&mut self) -> Result<(), String>" not in egl_text:
    raise SystemExit("FAIL: Rust runtime does not detect and rebuild resources after in-place EGL context recovery")
begin_frame_body = egl_text.split("pub(crate) fn begin_frame", 1)[1].split("pub(crate) fn upload_horizon_section", 1)[0]
begin_frame_recovery = begin_frame_body.find("self.ensure_context_current()?;")
begin_frame_clear = begin_frame_body.find("self.egl.begin_frame(clear)?;")
if begin_frame_recovery < 0 or begin_frame_clear < 0 or begin_frame_recovery > begin_frame_clear:
    raise SystemExit("FAIL: frame begin bypasses EGL context-generation recovery")
present_body = egl_text.split("pub(crate) fn present", 1)[1].split("/// Draw the currently supported terrain", 1)[0]
present_recovery = present_body.find("self.ensure_context_current()?;")
present_swap = present_body.find("self.egl.present()")
if present_recovery < 0 or present_swap < 0 or present_recovery > present_swap:
    raise SystemExit("FAIL: frame presentation bypasses EGL context-generation recovery")
if "self.renderer.abandon();" not in egl_text or "self.context_generation = generation;" not in egl_text:
    raise SystemExit("FAIL: stale GLES2 objects are not abandoned when EGL context generation changes")
if "bool context_recreated = owner->context == EGL_NO_CONTEXT;" not in egl_cpp:
    raise SystemExit("FAIL: EGL resume cannot recover from a prior failed context recreation")
print("PASS: EGL context-loss generation increment and failed-recreate retry")

print("Native GLES2 library is linked; EGL surface resume and context-generation recovery are exposed. Game call-site integration remains separate.")


android_main = root / "crates/horizon-client/src/android_main.rs"
if not android_main.is_file():
    raise SystemExit("FAIL: missing Android cdylib module root")
android_main_text = android_main.read_text(encoding="utf-8")
for declaration in (
    '#[path = "../../horizon-android/gles2_native.rs"]\npub(crate) mod gles2_native;',
    '#[path = "android/gles2_egl.rs"]\npub(crate) mod gles2_egl;',
):
    if android_main_text.count(declaration) != 1:
        raise SystemExit(f"FAIL: Android cdylib must compile exactly one module declaration: {declaration!r}")
    print(f"PASS: Android cdylib module declaration {declaration.splitlines()[-1]}")

android_manifest = (root / "crates/horizon-android/Cargo.toml").read_text(encoding="utf-8")
if 'raw-window-handle = "0.6"' not in android_manifest:
    raise SystemExit("FAIL: Android crate is missing the raw-window-handle API used by EGL ownership")
print("PASS: raw-window-handle dependency for AndroidNdk surface extraction")

egl_source = (root / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
if "pub(crate) struct Runtime" not in egl_source or "pub(crate) fn new(window: &Window)" not in egl_source:
    raise SystemExit("FAIL: Android EGL runtime is not compiled from its expected module source")
print("PASS: EGL runtime source is present and reachable from the Android cdylib root")

bridge_lod_header = bridge_header
bridge_lod_cpp = bridge_cpp
adapter_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.h").read_text(encoding="utf-8")
adapter_cpp = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.cpp").read_text(encoding="utf-8")
for marker in ("pavo_gles2_upload_lod(", "pavo_gles2_remove_lod(", "pavo_gles2_clear_lods("):
    if marker not in bridge_lod_header or marker not in bridge_lod_cpp:
        raise SystemExit(f"FAIL: native far-LOD bridge is missing {marker}")
for marker in ("bool upload_horizon_lod(", "renderer->upload_lod(key,"):
    if marker not in adapter_header + adapter_cpp:
        raise SystemExit(f"FAIL: Horizon far-LOD CPU adapter is missing {marker}")
if "key[2] > 22" not in adapter_cpp or "key[2] > 22" not in bridge_lod_cpp:
    raise SystemExit("FAIL: Horizon MAX_LEVEL is not validated at the adapter and FFI boundary")
print("PASS: Horizon LOD meshes convert and enter the separate GLES2 residency through the native bridge")

for marker in ("pavo_gles2_upload_lod", "pavo_gles2_remove_lod", "pavo_gles2_clear_lods", "pub(crate) fn upload_lod(", "pub(crate) fn remove_lod(", "pub(crate) fn clear_lods("):
    if marker not in ffi_text:
        raise SystemExit(f"FAIL: Rust native LOD owner is missing {marker}")
for marker in ("struct CachedLod", "cached_lods: std::collections::HashMap<[i32; 3], CachedLod>", "let replacement = CachedLod { solid, translucent, sprite_layers }", "self.renderer.upload_lod(key, &replacement.solid, &replacement.translucent)?;", "self.cached_lods.insert(key, replacement)", "for (key, tile) in &self.cached_lods", "self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;", "pub(crate) fn upload_lod(", "pub(crate) fn remove_lod(", "pub(crate) fn clear_lods("):
    if marker not in egl_text:
        raise SystemExit(f"FAIL: EGL LOD staging/recovery is missing {marker}")
print("PASS: Rust FFI exposes independent LOD upload, removal and clear operations")
print("PASS: EGL owner retains LOD CPU staging and restores far meshes after context recreation")

if "pub(crate) fn upload_lod_mesh(" not in egl_text or "copy_section_vertices(&mesh.solid)" not in egl_text or "copy_section_vertices(&mesh.translucent)" not in egl_text or "self.upload_lod(generation, key, solid, translucent, sprite_layers)" not in egl_text:
    raise SystemExit("FAIL: Horizon SectionMesh cannot yet be staged through the EGL far-LOD path")
print("PASS: Horizon far-tile SectionMesh converts into independent native LOD staging")

renderer_header = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h").read_text(encoding="utf-8")
renderer_cpp = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
for marker in ("Gles2LodFade::TimePoint lod_shown_at", "lod_fade_code", "lod_level"):
    if marker not in renderer_header:
        raise SystemExit(f"FAIL: native LOD fade state declaration missing {marker}")
for marker in ("GL_OES_standard_derivatives", "PAVO_NO_STANDARD_DERIVATIVES", "dFdx(v_local)", "dFdy(v_local)", "u_lod_fade_code", "Gles2LodFade::fade_in", "replacement.lod_shown_at = Gles2LodFade::Clock::now()"):
    if marker not in renderer_cpp:
        raise SystemExit(f"FAIL: native LOD fade shader/runtime path missing {marker}")
print("PASS: GLES2 LOD fade shader, optional-derivative fallback and 600 ms upload-to-draw clock")

renderer_cpp = (Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
for marker in ("std::sort(visible.begin()", "fully orders distinct map keys", "if (a.is_lod != b.is_lod) return a.is_lod", "a.fade_level > b.fade_level"):
    if marker not in renderer_cpp:
        raise SystemExit(f"FAIL: opaque terrain draw ordering does not preserve the LOD fallback: {marker}")
print("PASS: coarse LOD draws before finer LOD and near sections")

lod_remove_body = renderer_cpp.split("void Gles2TerrainRenderer::remove_lod", 1)[1].split("void Gles2TerrainRenderer::clear_lods", 1)[0]
for marker in ("lod_dying = true", "lod_dying_at = Gles2LodFade::Clock::now()"):
    if marker not in lod_remove_body:
        raise SystemExit(f"FAIL: native LOD removal does not begin a timed fade-out: {marker}")
for marker in ("Gles2LodFade::fade_out", "Gles2LodFade::progress", "lod_dying_at", "resident_bytes_ -= it->second.byte_size"):
    if marker not in renderer_cpp:
        raise SystemExit(f"FAIL: native LOD fade-out retirement is incomplete: {marker}")
print("PASS: removed LOD tiles remain resident for a 600 ms fade-out and then release their VBOs")
