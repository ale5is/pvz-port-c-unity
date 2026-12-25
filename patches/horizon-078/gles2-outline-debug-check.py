#!/usr/bin/env python3
"""Source-level contract checker for the Frame v1 GLES2 outline/debug passes."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
PATCHES = ROOT / "patches/horizon-078"
CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
UPSTREAM = ROOT / "upstream/horizon-078/crates/horizon-client-render/src"


def read(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"Missing required source: {path}")
    return path.read_text(encoding="utf-8")


def require(source: str, needle: str, label: str) -> None:
    if needle not in source:
        raise SystemExit(f"Disconnected or incorrect {label}: missing {needle!r}")


def ordered(source: str, needles: list[str], label: str) -> None:
    cursor = -1
    for needle in needles:
        found = source.find(needle, cursor + 1)
        if found < 0:
            raise SystemExit(f"Incorrect {label}: {needle!r} is missing or out of order")
        cursor = found


schema = json.loads(read(PATCHES / "android5-frame-v1-wire-schema.json"))
fields = {field["id"]: field for field in schema["fields"]}
expected_types = {29: "SLICE_F64X6", 30: "BOOL32", 31: "BOOL32",
                  32: "SLICE_F32X8", 33: "SLICE_F32X8", 34: "SLICE_F32X8"}
for field_id, value_type in expected_types.items():
    if fields[field_id]["value_type"] != value_type:
        raise SystemExit(f"Frame v1 field {field_id} no longer has {value_type}")
for field_id in (32, 33, 34):
    spans = schema["finite_validation"]["fields"][str(field_id)]
    expected = [{"offset": 0, "width": 24, "kind": "f32"},
                {"offset": 28, "width": 4, "kind": "f32"}]
    if spans.get("element_stride") != 32 or spans.get("spans") != expected:
        raise SystemExit(f"Frame v1 field {field_id} finite validation must skip packed ARGB bytes [24,28)")
abi_header = read(CPP / "horizon_gles2_frame_v1.h")
for field_id in (32, 33, 34):
    require(abi_header, f"{{{field_id}u, 0u, 24u, 4u}}", f"native Frame v1 field {field_id} endpoint finite span")
    require(abi_header, f"{{{field_id}u, 28u, 4u, 4u}}", f"native Frame v1 field {field_id} width finite span")
abi_generator = read(PATCHES / "renderer-frame-v1-abi.py")
require(abi_generator, 'finite_entries = schema.get("finite_validation", {}).get("fields", {})', "schema-derived Rust finite-span generation")

wgsl = read(UPSTREAM / "terrain.wgsl")
for expression, label in (
    ("let position = select(start, end, vertex >= 2u);", "line endpoint selection"),
    ("let normal = normalize(end - start);", "outline normal"),
    ("let view_shrink = 1.0 - 1.0 / 256.0;", "perspective view shrink"),
    ("globals.outline_params.w", "outline projection layering"),
    ("let screen = globals.outline_params.xy;", "framebuffer-space width"),
    ("vec2(-direction.y, direction.x) * width / screen", "pixel-width expansion"),
    ("if offset.x < 0.0 { offset = -offset; }", "line offset orientation"),
    ("if vertex % 2u != 0u { offset = -offset; }", "alternating quad edges"),
    ("out.color = argb.zyxw;", "little-endian ARGB swizzle"),
    ("return apply_fog(in.color, in.spherical, in.cylindrical);", "line fog"),
):
    require(wgsl, expression, label)
for entry in ("fn outline_clip(", "@vertex fn vs_line(", "@vertex fn vs_debug_line(",
              "@fragment fn fs_line(", "@fragment fn fs_debug_line("):
    require(wgsl, entry, "vanilla line shader entry point")

gfx = read(UPSTREAM / "gfx.rs")
for expression, label in (
    ("2.5f32.max(width as f32 / 1920.0 * 2.5)", "vanilla outline width"),
    ("1.0 - 1.0 / 4096.0", "outline layer scale"),
    ("stroke(0xff00_0000, 7.0)", "high-contrast black stroke"),
    ("stroke(0xff57_ffe1, width)", "high-contrast teal stroke"),
    ("stroke(0x6600_0000, width)", "ordinary translucent black stroke"),
    ("const MAX_OUTLINE_EDGES: u64 = 256;", "outline edge cap"),
    ("wgpu::CompareFunction::GreaterEqual", "reversed-Z depth compare"),
):
    require(gfx, expression, label)
ordered(gfx, [
    "pass.set_pipeline(&self.lines_secondary);",
    "pass.set_pipeline(&self.lines);",
], "high-contrast outline stroke order")
ordered(gfx, [
    "if outline_edges > 0 && !frame.outline_after_terrain",
    "if debug_depth > 0",
    "if debug_top > 0",
    "if outline_edges > 0 && frame.outline_after_terrain",
], "outline/debug/translucent pass ordering")
ordered(gfx, [
    "if translucent_particle_quads > 0 && !oit_on",
    "if outline_edges > 0 && frame.outline_after_terrain",
], "deferred outline after translucent particles")
require(gfx, "let crosshair_globals = Globals {", "crosshair globals")
require(gfx, "hand_projection * view", "crosshair hand projection without bob")
require(gfx, "fog_color: [0.0; 4]", "crosshair no-fog configuration")
ordered(gfx, [
    "// GameRenderer.render3dHud: the debug crosshair after the hand and",
    "if crosshair > 0 {",
    "pass.set_pipeline(&self.debug_lines_on_top);",
    "self.hud.draw_range(",
], "crosshair-after-world-before-HUD ordering")

line_h = read(CPP / "gles2-line-renderer.h")
line_cpp = read(CPP / "gles2-line-renderer.cpp")
for expression, label in (
    ("constexpr float corners[6] = {0.0f, 1.0f, 2.0f, 2.0f, 1.0f, 3.0f};", "TriangleStrip to triangle-list expansion"),
    ("glDrawArrays(GL_TRIANGLES", "portable triangle drawing"),
    ("glDepthFunc(GL_GEQUAL);", "reversed-Z GLES2 depth compare"),
    ("glDepthMask(depth_write ? GL_TRUE : GL_FALSE);", "per-pass depth writes"),
    ("glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);", "line color writes"),
    ("glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);", "WGPU alpha blend factors"),
    ("a_argb.bgra", "GLES2 little-endian ARGB swizzle"),
    ("linear_fog(v_spherical", "spherical/cylindrical fog"),
    ("1.0 - 1.0 / 256.0", "line shader view shrink"),
    ("staging_.capacity() < line_count * 54u", "pre-clear CPU triangle reservation"),
    ("staging_.reserve(line_count * 54u)", "bounded triangle staging"),
    ("kMaxLineRecords = 16'384", "native per-pass allocation limit"),
):
    require(line_cpp, expression, label)
if "GL_LINES" in line_cpp or "glLineWidth" in line_cpp or "glLineWidth" in line_h:
    raise SystemExit("GLES2 line renderer must not rely on GL_LINES or nonportable wide lines")
require(line_h, "bool reserve(std::size_t line_count);", "pre-clear line reservation API")

bridge_h = read(CPP / "horizon_gles2_bridge.h")
bridge_cpp = read(CPP / "horizon_gles2_bridge.cpp")
cmake = read(CPP / "CMakeLists.txt")
for symbol in ("pavo_gles2_initialize_lines", "pavo_gles2_reserve_lines", "pavo_gles2_draw_lines"):
    require(bridge_h, symbol, f"C++ bridge declaration {symbol}")
    require(bridge_cpp, f'extern "C" int {symbol}', f"C++ bridge implementation {symbol}")
for lifecycle in ("line_renderer.release()", "line_renderer.abandon_context()"):
    require(bridge_cpp, lifecycle, f"line renderer lifecycle {lifecycle}")
require(cmake, "gles2-line-renderer.cpp", "prototype CMake source list")

# The same world-frame transaction now includes the camera-relative hand after
# see-through text. Its depth clear must be full-surface reversed-Z and restore
# the scissor, depth write mask and clear value before the entity draw.
terrain_h = read(CPP / "gles2_terrain_renderer.h")
terrain_cpp = read(CPP / "gles2_terrain_renderer.cpp")
for expression, label in (
    ("bool clear_depth_for_hand();", "first-person depth-clear API"),
):
    require(terrain_h, expression, label)
for expression, label in (
    ("bool Gles2TerrainRenderer::clear_depth_for_hand()", "first-person depth-clear implementation"),
    ("glDisable(GL_SCISSOR_TEST)", "full-surface first-person depth clear"),
    ("glDepthMask(GL_TRUE)", "writable first-person depth clear"),
    ("glClearDepthf(0.0f)", "reversed-Z first-person depth value"),
    ("glClear(GL_DEPTH_BUFFER_BIT)", "depth-only first-person clear"),
    ("glClearDepthf(previous_depth_clear)", "depth clear value restoration"),
    ("glDepthMask(previous_depth_mask)", "depth write-mask restoration"),
):
    require(terrain_cpp, expression, label)
require(bridge_h, "pavo_gles2_clear_depth_for_hand", "first-person depth-clear bridge declaration")
require(bridge_cpp, 'extern "C" int pavo_gles2_clear_depth_for_hand', "first-person depth-clear bridge implementation")

# End sky and End flash share Horizon's celestial shader/blend/depth contract.
for expression, label in (
    ("bool celestial = false", "celestial batch mode API"),
    ("uniform float u_celestial;", "celestial shader selector"),
    ("vec4 celestial_color = texel * v_color * vec4(light, 1.0);", "vanilla celestial texture/light equation"),
    ("vec3 added = celestial_color.rgb * celestial_color.a;", "premultiplied celestial addition"),
    ("float mark = 1.0 - 0.7 * (4.0 - effective_tier) / 4.0;", "celestial HDR tier mark"),
    ("glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ZERO, GL_ONE_MINUS_SRC_ALPHA);", "celestial additive RGB and destination-alpha blend"),
    ("glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);", "celestial always-pass depth test"),
    ("!translucent_item && !celestial", "celestial depth-write disable"),
    ("celestial_mode, false, nullptr, 1.0f,", "celestial uniform propagation and default section visibility"),
):
    require(terrain_h + terrain_cpp, expression, label)
require(bridge_h, "pavo_gles2_draw_celestial_batch", "celestial C ABI declaration")
require(bridge_cpp, 'extern "C" int pavo_gles2_draw_celestial_batch', "celestial C ABI implementation")
require(terrain_cpp, "std::fabs(overlay - 2.0f) > 0.001f", "celestial batches require the vanilla unlit overlay")
require(terrain_cpp, "vertices[i].light[0] != 0 || vertices[i].light[1] != 0", "celestial batches reject nonzero packed light")
vertex_start = terrain_cpp.find('const char* kVertexShader = R"GLSL(')
fragment_start = terrain_cpp.find('const char* kTranslucentFragmentShader = R"GLSL(', vertex_start)
if vertex_start < 0 or fragment_start <= vertex_start:
    raise SystemExit("Could not isolate the GLES2 entity vertex shader")
celestial_vertex_shader = terrain_cpp[vertex_start:fragment_start]
if "u_celestial" in celestial_vertex_shader or "gl_Position = vec4(clip.xy, 0.0, clip.w)" in celestial_vertex_shader:
    raise SystemExit("Celestial vertices must use the same vs_entity transform as the pinned WGPU pipeline")
celestial_start = gfx.find("let celestial_descriptor = wgpu::RenderPipelineDescriptor {")
celestial_end = gfx.find("let celestial_pipeline = device.create_render_pipeline(&celestial_descriptor);", celestial_start)
if celestial_start < 0 or celestial_end <= celestial_start:
    raise SystemExit("Could not isolate the pinned WGPU celestial pipeline descriptor")
require(gfx[celestial_start:celestial_end], 'entry_point: Some("vs_entity")', "upstream celestial vertex entry point")
require(gfx[celestial_start:celestial_end], 'entry_point: Some("fs_sky_celestial")', "upstream celestial fragment entry point")

native_build = read(PATCHES / "gles2-native-build.py")
frame_abi_patcher = read(PATCHES / "renderer-frame-v1-abi.py")
require(frame_abi_patcher, "layer: 2,", "End sky uses the vanilla unlit celestial overlay")
require(frame_abi_patcher, "light: 0,", "End sky does not sample the lightmap")
require(frame_abi_patcher, "assert_eq!(vertices[0].layer, 2);", "End sky overlay regression assertion")
require(frame_abi_patcher, "assert_eq!(vertices[0].light, 0);", "End sky lightmap bypass regression assertion")
require(frame_abi_patcher, "vertex.layer == 2 && vertex.light == 0", "all End sky vertices use the unlit overlay")
require(frame_abi_patcher, "end_sky_mesh_matches_upstream_full_vertex_snapshots", "three pinned upstream full-mesh SHA-256 snapshots")
for symbol in (
    "decode_frame_v1_f64x6_records", "decode_frame_v1_line_records",
    "pavo_gles2_initialize_lines", "pavo_gles2_reserve_lines", "pavo_gles2_draw_lines",
    "self.renderer.ensure_lines_initialized(line_capacity)",
):
    require(native_build, symbol, f"Rust/Runtime connection {symbol}")
for field_id in (29, 30, 31, 32, 33, 34):
    require(native_build, f"native_frame_fields.field({field_id})?", f"Frame v1 field {field_id} consumer")
for draw in (
    "self.renderer.draw_lines(\n                    &outline_secondary",
    "self.renderer.draw_lines(\n                &outline_primary",
    "self.renderer.draw_lines(\n            &frame_debug_lines",
    "self.renderer.draw_lines(\n            &frame_debug_lines_on_top",
    "self.renderer.draw_lines(\n            &frame_debug_crosshair",
):
    require(native_build, draw, "runtime GLES2 line draw call")
require(native_build, "pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;", "bounded Frame v1 field-40 outline budget")
require(native_build, "decode_frame_v1_entity_outline_vertices_into(", "direct four-vertex Frame v1 field-40 decoder")
require(native_build, "native_frame_fields.field(40)?, &mut self.glowing_scratch", "Frame v1 field-40 native outline decode")
require(native_build, "self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;", "pre-clear field-40 outline resource/VBO preparation")
require(native_build, "self.renderer.draw_entity_outline(&native_mvp)?;", "post-hand field-40 outline composite")
require(native_build, "!super::gles2_native::entity_quad_metadata_is_valid(frame.hand)", "hand quad metadata preflight")
require(native_build, "!super::gles2_native::hand_layers_supported(frame.hand)", "unsupported hand material preflight")
require(native_build, "hand_materials_accept_vanilla_hurt_white_flash_and_glint_overlays", "hand material regression tests")
require(native_build, "native_frame_fields.field(54)?.element_count > 0", "Frame v1 native hand field dispatch")
require(native_build, "NativeFrameEntityPassV1::Hand", "Frame v1 native hand material pass")
require(native_build, "let hand_mvp = (hand_projection * frame_bob * frame_view.view).to_cols_array();", "vanilla hand projection with bob")
require(native_build, "self.renderer.clear_depth_for_hand()?;", "reversed-Z hand depth clear")
require(native_build, "pub(crate) fn celestial_layers_supported(", "End flash layer preflight")
require(native_build, "&& vertex.light == 0", "End flash uses the vanilla zero-light vertex payload")
require(native_build, "let invalid_light = horizon_client_render::mesher::Vertex { light: 0x0f0f, ..valid };", "End flash nonzero-light rejection fixture")
require(native_build, "pub(crate) fn end_sky_uv_supported(", "End sky atlas UV preflight")
require(native_build, "celestial_materials_accept_only_sky_body_overlay_and_known_tiers", "End flash tier/OIT/normal regression tests")
require(native_build, "end_sky_atlas_uv_must_be_a_finite_normalized_rectangle", "End sky UV regression tests")
require(native_build, "native_frame_fields.field(52)?.element_count > 0", "End flash Frame v1 field 52 presence gate")
require(native_build, "self.prepare_end_sky(uv)?;", "pre-clear End sky mesh preparation")
require(native_build, "vertex.layer != 2 || vertex.light != 0 || vertex.normal != [0; 4]", "End sky source mesh material preflight")
require(native_build, "frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty()", "End flash requires a resident End sky sprite")
require(native_build, "self.end_sky_cache = None;", "release stale End sky CPU mesh when its sprite is absent")
preflight_start = native_build.find("let unsupported = if frame.title")
preflight_end = native_build.find("if let Some(pass) = unsupported", preflight_start)
if preflight_start < 0 or preflight_end < 0:
    raise SystemExit("Could not isolate the Frame preflight before the native field decoders")
preflight = native_build[preflight_start:preflight_end]
if "frame_end_sky" in preflight:
    raise SystemExit("Frame preflight references a decoded local before its declaration")
require(native_build, "NativeFrameEntityPassV1::Celestial", "native End flash celestial pass")
require(native_build, "self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)", "End sky dome celestial pass")
require(native_build, "if let Some(uv) = frame_end_sky_sprite", "optional End sky sprite gate")
require(native_build, "self.prepare_end_sky(uv)?;", "End sky pre-clear mesh preparation")
require(native_build, "frame.dark_disc", "dark-disc fail-closed gate")
stars_patcher = read(PATCHES / "gles2-stars.py")
require(stars_patcher,
        "if frame_stars.is_some() && frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
        "vanilla stars pass visibility gate")
for marker, label in (
    ("decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)", "Frame v1 sky-blocked decoder"),
    ("decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)", "Frame v1 skybox decoder"),
):
    require(stars_patcher, marker, label)
for stale in ("frame.skybox", "frame.underwater", "frame.sky_blocked", "frame.end_sky"):
    if stale in stars_patcher:
        raise SystemExit(f"Stars patcher must not use pre-bind Frame visibility field {stale}")
require(stars_patcher, "self.renderer.draw_stars(&matrix, brightness)?", "vanilla stars pass draw")
require(native_build, "if !frame_underwater && !frame_sky_blocked\n            && native_frame_fields.field(52)?.element_count > 0", "underwater and sky-blocked frames suppress celestial bodies")
require(native_build, "if frame_end_sky && !frame_underwater && !frame_sky_blocked", "underwater and sky-blocked frames suppress the End sky dome")
ordered(native_build, [
    "self.prepare_end_sky(uv)?;",
    "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
    "self.begin_frame(generation, frame_clear)?;",
    "self.draw_end_sky(uv, &native_mvp)?;",
    "NativeFrameEntityPassV1::Celestial",
    "self.draw_sections(generation, &native_mvp",
], "End sky/flash pass order")
ordered(native_build, [
    "NativeFrameEntityPassV1::Default",
    "NativeFrameEntityPassV1::Text",
    "NativeFrameEntityPassV1::TranslucentItem",
    "NativeFrameEntityPassV1::CrumblingOpaque",
    "NativeFrameEntityPassV1::Shadow",
    "NativeFrameEntityPassV1::WaterMask",
    "NativeFrameEntityPassV1::EnergySwirl",
    "NativeFrameEntityPassV1::Additive",
    "NativeFrameEntityPassV1::TranslucentParticle",
    "NativeFrameEntityPassV1::CrumblingTranslucent",
    "NativeFrameEntityPassV1::SeeThrough",
    "NativeFrameEntityPassV1::Hand",
], "Native Frame entity material pass order")
require(native_build, "pub(crate) fn clear_depth_for_hand(", "Rust first-person depth-clear FFI")
require(native_build, "!frame.screen.is_empty() || !frame.post_effects.effects.is_empty()", "screen/post fail-closed guard")
require(native_build, "horizon_client_render::gfx::outline_vertices(\n            &frame_outline[..outline_edges], glam::DVec3::from_array(frame_camera)", "camera-relative outline conversion")
require(native_build, "frame_outline_after_terrain", "outline-after-translucent selector")
require(native_build, "frame_outline_high_contrast", "high-contrast selector")
require(native_build, "if lines.is_empty() { return Ok(()); }", "empty line slices do not require GL initialization")
require(native_build, "const MAX_DEBUG_LINE_RECORDS: usize = 16_384;", "Frame debug line allocation limit")
require(native_build, "count > MAX_DEBUG_LINE_RECORDS", "oversized debug line frame rejected before clear")
require(native_build, "frame_outline.len().min(256)", "upstream outline edge cap")
require(native_build, "native_frame_fields.field(55)", "crosshair hand-FOV Frame v1 decode")
require(native_build, "hand_projection * frame_view.view", "crosshair matrix without bob or spin")
require(native_build, "1.0 - 1.0 / 4096.0, true, true, false, true", "secondary outline flags")
require(native_build, "1.0 - 1.0 / 4096.0, true, true, true, true", "primary outline flags")
require(native_build, "1.0, false, true, false, true", "depth-tested debug line flags")
require(native_build, "1.0, false, false, false, true", "debug on-top flags")
require(native_build, "1.0, false, false, false, false", "crosshair no-depth/no-fog flags")
if line_cpp.index("if (line_count == 0) return true;") > line_cpp.index("if (!program_ || !vbo_"):
    raise SystemExit("empty native line draws must return before requiring GL objects")
ordered(native_build, [
    "if !frame_outline_after_terrain && !outline_primary.is_empty()",
    "&frame_debug_lines, &native_mvp",
    "&frame_debug_lines_on_top, &native_mvp",
    "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;",
    "if frame_outline_after_terrain && !outline_primary.is_empty()",
    "&frame_debug_crosshair, &crosshair_mvp",
    "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
], "Runtime pass order")
ordered(native_build, [
    "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;",
    "NativeFrameEntityPassV1::TranslucentParticle",
    "if frame_outline_after_terrain && !outline_primary.is_empty()",
    "// Match LevelRenderer.executeSeeThrough",
    "if native_frame_fields.field(54)?.element_count > 0",
    "self.renderer.clear_depth_for_hand()?;",
    "NativeFrameEntityPassV1::Hand",
    "self.renderer.draw_entity_outline(&native_mvp)?;",
    "&frame_debug_crosshair, &crosshair_mvp",
], "Runtime deferred outline after translucent particles")
ordered(native_build, [
    "self.renderer.ensure_hud_initialized(&frame_hud)?;",
    "self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;",
    "self.begin_frame(generation, frame_clear)?;",
], "field-40 outline allocation/upload before the frame clear")
ordered(native_build, [
    "native_frame_fields.field(55)",
    "let hand_projection = glam::Mat4::from_cols_array(",
    "let crosshair_mvp = (hand_projection * frame_view.view).to_cols_array();",
], "crosshair hand-FOV decode and projection")

build_list = native_build[native_build.find('for name in ('):native_build.find('):', native_build.find('for name in ('))]
require(build_list, '"gles2-line-renderer.cpp"', "native source copy list")
require(native_build, '.file(native.join("gles2-line-renderer.cpp"))', "Android C++ build source")

print("GLES2 Frame v1 glowing outline/debug, first-person hand, End sky/flash source, ABI, FFI, shader/blend/depth formulas and Runtime pass-order checks passed.")
