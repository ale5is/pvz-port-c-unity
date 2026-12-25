#!/usr/bin/env python3
"""Source-contract gate for the vanilla Frame v1 rain/snow GLES2 pass."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


REPO_FILES = (
    "patches/horizon-078/android5-frame-v1-wire-schema.json",
    "patches/horizon-078/android5-migration-source-map.json",
    "patches/horizon-078/android5-patcher-map.json",
    "patches/horizon-078/gles2-native-build.py",
    "patches/horizon-078/renderer-gles2-game-backend.py",
    "patches/horizon-078/renderer-frame-v1-abi.py",
    "patches/horizon-078/gles2-weather-pass-check.py",
    "patches/horizon-078/test_gles2_weather_pass.py",
    ".github/workflows/pavohorizon-078-android22-diagnostic.yml",
    "tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp",
    "patches/horizon-078/gles2-hud-adapter.py",
    "patches/horizon-078/gles2-frame-v1-hud-check.py",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
    "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp",
    "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h",
)

UPSTREAM_FILES = (
    "crates/horizon-client-render/src/entity.wgsl",
    "crates/horizon-client-render/src/gfx.rs",
    "crates/horizon-client-render/src/gfx/weather.rs",
    "crates/horizon-client-render/src/hud.rs",
    "crates/horizon-client-render/src/weather.rs",
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/android/gles2_egl.rs",
)


def _read(root: Path, relative: str, errors: list[str]) -> str:
    path = root / relative
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"missing {relative}: {exc}")
        return ""


def _need(errors: list[str], condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def _tokens(errors: list[str], text: str, tokens: tuple[str, ...], label: str) -> None:
    for token in tokens:
        _need(errors, token in text, f"{label} missing `{token}`")


def _ordered(errors: list[str], text: str, tokens: tuple[str, ...], label: str) -> None:
    positions = [text.find(token) for token in tokens]
    _need(errors, all(position >= 0 for position in positions), f"{label} is missing an ordering anchor")
    if all(position >= 0 for position in positions):
        _need(errors, positions == sorted(positions), f"{label} order is incorrect: {tokens}")


def check(repo_root: Path, upstream_root: Path) -> list[str]:
    errors: list[str] = []
    repo = {path: _read(repo_root, path, errors) for path in REPO_FILES}
    upstream = {path: _read(upstream_root, path, errors) for path in UPSTREAM_FILES}
    native_build = repo["patches/horizon-078/gles2-native-build.py"]
    gfx = upstream["crates/horizon-client-render/src/gfx.rs"]
    runtime = upstream["crates/horizon-client/src/android/gles2_egl.rs"]

    schema_path = repo_root / "patches/horizon-078/android5-frame-v1-wire-schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        fields = {entry["id"]: entry for entry in schema["fields"]}
        records = {entry["name"]: entry for entry in schema["record_layouts"]}
        _need(errors, fields.get(42, {}).get("name") == "weather", "Frame v1 field 42 is not weather")
        _need(errors, fields.get(43, {}).get("name") == "weather_time", "Frame v1 field 43 is not weather_time")
        _need(errors, records.get("WeatherVertexV1", {}).get("size") == 80, "WeatherVertexV1 wire stride is not 80 bytes")
        _need(errors, records.get("WeatherTimeV1", {}).get("size") == 16, "WeatherTimeV1 wire stride is not 16 bytes")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"Frame v1 weather schema cannot be parsed: {exc}")

    rust = repo["patches/horizon-078/gles2-native-build.py"]
    game_backend = repo["patches/horizon-078/renderer-gles2-game-backend.py"]
    encoder = repo["patches/horizon-078/renderer-frame-v1-abi.py"]
    frame_header = repo["tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h"]
    _tokens(errors, encoder, (
        "fn encode_weather_vertex(", "v.pos", "v.uv", "v.rect", "v.animation", "v.bases",
        "v.color", "v.light", "v.snow", "fn encode_weather_vertex_into(",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 42, frame.weather.len(), 80, |out|",
        "let mut weather_time_bytes = [0u8; 16]",
        "frame.weather_time.values", "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 43, 1, &weather_time_bytes)",
    ), "Frame v1 weather serializer")
    _tokens(errors, frame_header, (
        "Weather = 42", "WeatherTime = 43", "{42u, 0u, 52u, 4u}", "{43u, 0u, 16u, 4u}",
        "case 42u: // weather",
    ), "native Frame v1 weather validation schema")
    _tokens(errors, rust, (
        "pub(crate) struct Gles2WeatherVertex",
        "size_of::<Gles2WeatherVertex>() == 56",
        "offset_of!(Gles2WeatherVertex, light_color) == 40",
        "light_color: [f32; 4]",
        "decode_frame_v1_weather_vertices_into(",
        "vertices_field: &NativeFrameFieldViewV1",
        "time_field: &NativeFrameFieldViewV1",
        "frame_v1_field_bytes(vertices_field, 42, 80)",
        "frame_v1_field_bytes(time_field, 43, 16)",
        "output.try_reserve_exact(output_count)",
        "MAX_WEATHER_SOURCE_VERTICES: usize = 31 * 31 * 4",
        "let base_u = f64::from_bits(",
        "let base_v = f64::from_bits(",
        "let ticks = time[0] + animation[1]",
        "let t = ticks + time[2]",
        "let step = -t / 32.0",
        "base_u + f64::from(du)",
        "base_v + f64::from(dv)",
        "let fall = -fall_time / 512.0",
        "let fall_time = time[1] + time[2]",
        "let u_time = t * 0.01",
        "let dv = v_time * 0.001",
        "let offset = step * animation[0]",
        "offset % 32.0",
        "dynamic_light::level_at(position, dynamic_lights) * 16.0",
        "weather_vertex_light_color(",
        "lightmap: &[u8; 16 * 16 * 4]",
        "light_color: weather_vertex_light_color(",
        "let frame_lightmap = horizon_client_render::gles2_lightmap::build(",
        "&frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,",
        "&frame_dynamic_lights, &frame_lightmap, frame_hud.atlas_width",
        "pavo_gles2_prepare_weather(",
        "pavo_gles2_draw_weather(",
        "pub(crate) fn prepare_weather(",
        "pub(crate) fn draw_weather(",
        "weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>",
        '"gles2_hud_renderer.cpp"',
        '"gles2_weather_renderer.cpp"',
        '.file(native.join("gles2_hud_renderer.cpp"))',
        '.file(native.join("gles2_weather_renderer.cpp"))',
        "native_frame_fields.field(42)?",
        "native_frame_fields.field(43)?",
        "native_frame_fields.field(44)?",
        "decode_frame_v1_colored_lights_into(",
        "self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;",
        "hud.atlas_rgba.len() != expected_atlas_bytes",
        "self.renderer.prepare_weather(&self.weather_scratch)?",
        "self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "fn pavo_gles2_upload_hud_patches(",
        "pub(crate) fn upload_hud_patches(",
        "pavo_gles2_upload_hud_patches(handle, frame.patches.as_ptr(), frame.patches.len())",
    ), "Rust Frame v1 weather consumer")
    hud_frame_patcher = repo["patches/horizon-078/gles2-frame-v1-hud-check.py"]
    _tokens(errors, hud_frame_patcher, (
        "let mut frame_hud = horizon_client_render::gles2_hud::rebind_frame_v1(frame_hud_batch, frame_hud)?;",
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
    ), "Frame v1 HUD patch preupload before world sampling")
    template_render_start = native_build.find("pub(crate) fn render_terrain_and_hud(")
    template_render_end = native_build.find("pub(crate) fn update_lightmap(", template_render_start)
    template_render_body = native_build[template_render_start:template_render_end] if template_render_start >= 0 and template_render_end > template_render_start else ""
    _ordered(errors, template_render_body, (
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
        "self.renderer.prepare_weather(&self.weather_scratch)?;",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "let framebuffer_size = self.begin_frame",
    ), "Frame v1 glyph/animation atlas patches before shared-atlas sampling and framebuffer clear")
    cmake = repo["tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt"]
    _tokens(errors, cmake, ("gles2_hud_renderer.cpp", "gles2_weather_renderer.cpp"),
            "native CMake HUD/weather compilation sources")
    render_method = rust.find("fn render_terrain_and_hud(")
    render_end = rust.find("fn update_lightmap(", render_method)
    render_body = rust[render_method:render_end] if render_method >= 0 and render_end > render_method else ""
    _tokens(errors, render_body, (
        "if !native_mvp.iter().all(|value| value.is_finite())",
        "!native_fog_color.iter().all(|value| value.is_finite())",
        "!native_fog_range.iter().all(|value| value.is_finite())",
        "GLES2 frame MVP or fog uniforms are non-finite",
    ), "pre-clear Runtime MVP/fog validation")
    runtime_render_start = runtime.find("fn render_terrain_and_hud(")
    runtime_render_end = runtime.find("fn update_lightmap(", runtime_render_start)
    runtime_render_body = runtime[runtime_render_start:runtime_render_end] if runtime_render_start >= 0 and runtime_render_end > runtime_render_start else ""
    _tokens(errors, runtime_render_body, (
        "if !native_mvp.iter().all(|value| value.is_finite())",
        "!native_fog_color.iter().all(|value| value.is_finite())",
        "!native_fog_range.iter().all(|value| value.is_finite())",
        "GLES2 frame MVP or fog uniforms are non-finite",
    ), "generated Runtime pre-clear MVP/fog validation")
    _need(errors, render_method >= 0 and "frame.weather" not in rust[render_method:],
          "Runtime reads Frame.weather directly instead of consuming fields 42/43")
    unsupported_start = rust.find("let unsupported =")
    unsupported_end = rust.find(";", unsupported_start)
    unsupported = rust[unsupported_start:unsupported_end] if unsupported_start >= 0 and unsupported_end > unsupported_start else ""
    _need(errors, "frame.weather" not in unsupported and "weather" not in unsupported,
          "vanilla weather is still rejected by the pre-clear unsupported-feature gate")
    render_start = runtime.find("fn render_terrain_and_hud(")
    preclear_start = runtime.find("self.renderer.ensure_hud_initialized(", render_start)
    preclear_end = runtime.find("let framebuffer_size = self.begin_frame", preclear_start)
    preclear = runtime[preclear_start:preclear_end + len("let framebuffer_size = self.begin_frame")] if preclear_start >= 0 and preclear_end > preclear_start else ""
    _ordered(errors, preclear, ("ensure_hud_initialized(", "prepare_weather(&self.weather_scratch)",
                                "update_lightmap(generation, &frame_lightmap)", "let framebuffer_size = self.begin_frame"),
             "weather atlas/VBO/lightmap preparation before framebuffer clear")
    uniform_validation = runtime.find("GLES2 frame MVP or fog uniforms are non-finite", render_start)
    hud_initialization = runtime.find("ensure_hud_initialized(", render_start)
    _need(errors, uniform_validation >= 0 and hud_initialization > uniform_validation,
          "MVP/fog finite checks must run before GL initialization and framebuffer clear")
    draw_start = rust.find("// Translucent-layer particles are intentionally late")
    draw_end = rust.find("// Match LevelRenderer.executeSeeThrough", draw_start)
    draw_region = rust[draw_start:draw_end] if draw_start >= 0 and draw_end > draw_start else ""
    _ordered(errors, draw_region, ("Translucent-layer particles", "frame_outline_after_terrain", "draw_weather"),
             "weather after translucent particles and deferred outlines")
    _need(errors, "draw_weather" not in rust[rust.find("// Match LevelRenderer.executeSeeThrough"):],
          "weather is drawn after see-through entities")

    _tokens(errors, rust, (
        "cloud_vbo: horizon_client_render::clouds::CloudVboResidency,",
        "cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),",
        "self.cloud_vbo.abandon_context();",
        "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
        "self.cloud_vbo.draw_if_ready(self.context_generation, || {",
    ), "Runtime cloud VBO residency callsites")
    _need(errors, "mod cloud_context_recovery_tests" not in rust,
          "cloud recovery test remains in Android-only gles2_egl.rs")
    _tokens(errors, game_backend, (
        "pub struct CloudVboResidency",
        "pub fn needs_upload(&self, generation: u64) -> bool",
        "pub fn mark_uploaded(&mut self, generation: u64)",
        "pub fn abandon_context(&mut self)",
        "pub fn is_ready(&self, generation: u64) -> bool",
        "pub fn prepare_if_needed(", "if !mesh_rebuilt && !self.needs_upload(generation)",
        "prepare()?;", "self.mark_uploaded(generation);",
        "pub fn draw_if_ready(", "if !self.is_ready(generation)", "draw()",
        "mod cloud_vbo_residency_tests",
        "same_cpu_mesh_is_reuploaded_after_egl_context_loss_and_only_ready_vbo_draws",
        "failed_native_prepare_does_not_mark_vbo_resident",
        "let (rebuilt, _) = mesh.prepare(&input).unwrap();",
        "assert!(rebuilt, \"first frame builds the real GLES2 CPU mesh\");",
        "assert!(!rebuilt, \"the real Gles2Mesh retains its same-key CPU geometry\");",
        "residency.abandon_context();",
        "assert!(residency.needs_upload(8));",
        "prepare_if_needed(8, rebuilt, || {",
        "Err(\"simulated upload failure\".to_owned())",
        "assert!(!residency.is_ready(11));",
        "draw_if_ready(11, || {",
    ), "host-testable clouds module VBO generation residency and real-mesh regression")
    recovery_start = runtime.find("fn ensure_context_current(&mut self)")
    recovery_end = runtime.find("pub(crate) fn initialize(", recovery_start)
    recovery = runtime[recovery_start:recovery_end] if recovery_start >= 0 and recovery_end > recovery_start else ""
    _tokens(errors, recovery, (
        "self.cloud_vbo.abandon_context();", "self.renderer.abandon();",
    ), "cloud VBO context-loss invalidation")
    _need(errors, "self.cloud_mesh = horizon_client_render::clouds::Gles2Mesh::default();" not in recovery,
          "EGL recovery discards the retained CPU cloud mesh")
    _need(errors, "self.cloud_texture = (0, 0, Vec::new());" not in recovery,
          "EGL recovery discards the retained cloud source bitmap")
    resume_start = runtime.find("pub(crate) fn resume(&mut self, generation:")
    resume_end = runtime.find("pub(crate) fn is_initialized(", resume_start)
    resume = runtime[resume_start:resume_end] if resume_start >= 0 and resume_end > resume_start else ""
    _tokens(errors, resume, ("self.cloud_vbo.abandon_context();",), "resume cloud VBO invalidation")
    _need(errors, "self.cloud_texture = (0, 0, Vec::new());" not in resume,
          "resume discards the retained cloud source bitmap")
    cloud_prepare_start = runtime.find("let cloud_draw = if let Some(clouds)", render_start)
    cloud_end = runtime.find("let framebuffer_size = self.begin_frame(generation, frame_clear)?;", cloud_prepare_start)
    cloud_prepare = runtime[render_start:cloud_end] if render_start >= 0 and cloud_end > cloud_prepare_start else ""
    preparation_boundary = cloud_prepare.find(
        "// Detect and restore a lost EGL context before deciding whether the\n"
        "        // unchanged cloud key still has a resident VBO."
    )
    context_check = cloud_prepare.find("self.ensure_context_current()?;", preparation_boundary)
    animation_update = cloud_prepare.find("self.update_sprite_animations(frame_ticks)?;")
    hud_prepare = cloud_prepare.find("self.renderer.ensure_hud_initialized(")
    _need(errors, preparation_boundary >= 0 and context_check > preparation_boundary and hud_prepare > context_check
          and (animation_update < 0 or context_check < animation_update < hud_prepare),
          "EGL context must be checked before sprite-animation and cloud/HUD GPU preparation")
    _ordered(errors, cloud_prepare, (
        "self.ensure_context_current()?;", "self.renderer.ensure_hud_initialized(",
        "let cloud_draw = if let Some(clouds)", "self.cloud_mesh.prepare(&input)?",
        "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
        "self.renderer.prepare_clouds(&self.cloud_mesh.vertices)", "})?;",
    ), "EGL recovery before same-key cloud VBO upload")
    draw_cloud_start = runtime.find("if let Some((uniform, white_uv)) = cloud_draw", render_start)
    draw_cloud_end = runtime.find("if !self.weather_scratch.is_empty()", draw_cloud_start)
    cloud_draw_body = runtime[draw_cloud_start:draw_cloud_end] if draw_cloud_start >= 0 and draw_cloud_end > draw_cloud_start else ""
    _tokens(errors, cloud_draw_body, (
        "self.cloud_vbo.draw_if_ready(self.context_generation, || {",
        "self.renderer.draw_clouds(",
    ), "cloud draw requires current-generation VBO")
    _tokens(errors, game_backend, (
        "pub struct Gles2Mesh", "if self.key.as_ref() == Some(&key)",
        "This key tracks CPU geometry only.", "EGL generation owning the native VBO",
        "Ok((false, uniform))", "self.key = Some(key)",
    ), "same-key CPU cloud mesh cache")

    cpp_header = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.h"]
    cpp = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp"]
    bridge_h = repo["tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h"]
    bridge = repo["tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp"]
    _tokens(errors, cpp_header, (
        "struct Gles2WeatherVertex", "sizeof(Gles2WeatherVertex) == 56",
        "offsetof(Gles2WeatherVertex, light_color) == 40", "float light_color[4]",
        "class Gles2WeatherRenderer", "bool prepare(", "bool draw(", "void release();", "void abandon_context()",
    ), "native weather renderer header")
    _tokens(errors, cpp, (
        "#version 100", "attribute vec3 a_position", "attribute vec2 a_uv", "attribute vec4 a_rect",
        "weather_texel", "fract(v_uv)", "floor(v_rect.xy * u_atlas_size + vec2(0.5))",
        "texture2D(u_atlas, atlas_uv)", "if (color.a < 0.1) discard",
        "attribute vec4 a_light_color", "varying highp vec4 v_light_color",
        "color *= v_light_color;", "glVertexAttribPointer(4, 4, GL_FLOAT",
        "max(linear_fog(v_spherical", "linear_fog(v_cylindrical", "fog * u_fog_color.a",
        "GL_GEQUAL", "glDepthMask(GL_FALSE)", "GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA",
        "glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD)", "glDisable(GL_CULL_FACE)",
        "glDisable(GL_STENCIL_TEST)", "glDisable(GL_POLYGON_OFFSET_FILL)",
        "glDrawElements(GL_TRIANGLES, index_count_, GL_UNSIGNED_SHORT, nullptr)",
        "indices[at + 0] = base", "indices[at + 3] = base", "indices[at + 4] = static_cast<GLushort>(base + 2)",
        "void Gles2WeatherRenderer::release()", "void Gles2WeatherRenderer::abandon_context()",
        "glBufferData(GL_ARRAY_BUFFER", "glBufferSubData(GL_ARRAY_BUFFER",
    ), "native weather GLSL/state/lifecycle")
    _need(errors, "texture2D(u_lightmap" not in cpp,
          "weather fragment shader still samples the lightmap instead of interpolating the CPU vertex sample")
    cloud_abandon_start = cpp.find("void Gles2CloudRenderer::abandon_context()")
    cloud_abandon_end = cpp.find("void Gles2CloudRenderer::release()", cloud_abandon_start)
    cloud_abandon = cpp[cloud_abandon_start:cloud_abandon_end] if cloud_abandon_start >= 0 and cloud_abandon_end > cloud_abandon_start else ""
    _tokens(errors, cloud_abandon, ("vertex_buffer_ = index_buffer_ = 0;", "vertex_count_ = 0;",
                                    "quad_count_ = 0;", "batch_index_count_ = 0;"),
           "native cloud VBO abandon")
    draw_body = cpp[cpp.find("bool Gles2WeatherRenderer::draw"):cpp.find("void Gles2WeatherRenderer::abandon_context")]
    _need(errors, "glBufferData" not in draw_body and "glBufferSubData" not in draw_body,
          "weather draw allocates/uploads after the back buffer clear instead of using the pre-reserved batch")
    _tokens(errors, bridge_h, ("PavoGles2WeatherVertex", "pavo_gles2_prepare_weather(", "pavo_gles2_draw_weather(",
                             "pavo_gles2_upload_hud_patches("),
           "weather C ABI declarations")
    _tokens(errors, bridge, (
        "pavo::Gles2WeatherRenderer weather_renderer", "pavo_gles2_prepare_weather(",
        "pavo_gles2_draw_weather(", "handle->weather_renderer.release()",
        "handle->weather_renderer.abandon_context()", "shared_entity_atlas_texture()",
        "shared_entity_atlas_width()", "shared_entity_atlas_height()", "handle->renderer.lightmap_texture()",
        "extern \"C\" int pavo_gles2_upload_hud_patches(",
        "handle->hud_renderer.upload_patches(patches, patch_count)",
    ), "weather C ABI implementation/lifecycle")
    entity_bridge_start = bridge.find('extern "C" int pavo_gles2_draw_entity_batch(')
    entity_bridge_end = bridge.find('extern "C" int pavo_gles2_update_lightmap(', entity_bridge_start)
    entity_bridge = bridge[entity_bridge_start:entity_bridge_end] if entity_bridge_start >= 0 and entity_bridge_end > entity_bridge_start else ""
    _tokens(errors, entity_bridge, (
        "handle->hud_renderer.shared_entity_atlas_texture()",
        "handle->hud_renderer.shared_entity_atlas_width()",
        "handle->hud_renderer.shared_entity_atlas_height()",
        "handle->renderer.draw_entity_batch(",
    ), "entity draw shared-atlas handoff")
    entity_draw_start = entity_bridge.find("if (!handle->renderer.draw_entity_batch(")
    entity_draw_end = entity_bridge.find(")) {", entity_draw_start)
    entity_draw_call = entity_bridge[entity_draw_start:entity_draw_end] if entity_draw_start >= 0 and entity_draw_end > entity_draw_start else ""
    _tokens(errors, entity_draw_call, (
        "handle->hud_renderer.shared_entity_atlas_texture()",
        "handle->hud_renderer.shared_entity_atlas_width()",
        "handle->hud_renderer.shared_entity_atlas_height()",
    ), "entity draw shared-atlas arguments")

    hud_h = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.h"]
    hud_cpp = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp"]
    terrain_h = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h"]
    terrain_cpp = repo["tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp"]
    _tokens(errors, hud_h, ("shared_entity_atlas_texture() const { return atlas_texture_; }",
                            "shared_entity_atlas_width() const { return atlas_width_; }",
                            "shared_entity_atlas_height() const { return atlas_height_; }"), "shared entity atlas owner")
    _tokens(errors, hud_cpp, ("Gles2HudRenderer::initialize(const std::uint8_t* atlas_rgba",
                              "int width, int height, GLint wrap, GLint filter",
                              "glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter)",
                              "glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter)",
                              "upload_texture(&atlas_texture_, atlas_rgba, atlas_width, atlas_height, GL_CLAMP_TO_EDGE, GL_NEAREST)",
                              "upload_texture(&glint_texture_, glint_rgba, glint_width, glint_height, GL_REPEAT, GL_LINEAR)"),
           "actual shared entity atlas upload/filter")
    _tokens(errors, hud_h, ("bool upload_patches(const Gles2HudPatch* patches, std::size_t patch_count);"),
            "shared HudAtlas patch upload API")
    _tokens(errors, hud_cpp, (
        "bool Gles2HudRenderer::upload_patches(const Gles2HudPatch* patches, std::size_t patch_count)",
        "Validate the complete patch list before the first texture write",
        "HudTextureUploadState upload_state(GL_TEXTURE0)",
        "glTexSubImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(patch.x)",
    ), "shared HudAtlas patch upload implementation")
    _tokens(errors, gfx, (
        'let atlas_sampler = device.create_sampler(&wgpu::SamplerDescriptor {',
        'label: Some("Atlas")', "..Default::default()",
    ), "upstream nearest-default shared entity atlas sampler")
    _tokens(errors, terrain_h, ("GLuint lightmap_texture() const { return lightmap_texture_; }",), "lightmap owner")
    _tokens(errors, terrain_h, (
        "GLuint entity_atlas_texture, int entity_atlas_width, int entity_atlas_height",
        "GLuint atlas_override = 0", "int atlas_width_override = 0, int atlas_height_override = 0,\n                      float celestial_mode = 0.0f, bool crumbling = false",
    ), "entity renderer atlas override API")
    _tokens(errors, terrain_cpp, (
        "GLuint atlas_override, int atlas_width_override", "int atlas_height_override, float celestial_mode,\n                                             bool crumbling, const float crumbling_sprite_size[2],\n                                             float section_visibility,\n                                             const float end_portal_sprites[8],\n                                             float shader_game_time",
        "atlas_override ? atlas_override : atlas_texture_", "entity_atlas_texture, int entity_atlas_width, int entity_atlas_height",
        "entity_atlas_texture, entity_atlas_width, entity_atlas_height",
        "if (u_direct_uv > 0.5)", "atlas_uv = v_uv;",
    ), "entity renderer shared atlas sampling")
    _need(errors, terrain_cpp.count("if (u_direct_uv > 0.5)") >= 3,
          "all terrain shader variants must bypass terrain atlas rectangles for direct-UV entity sampling")
    _need(errors, "vec2 atlas_uv = mix(terrain_uv, v_uv, step(0.5, u_direct_uv));" not in terrain_cpp,
          "direct-UV entity shader still evaluates terrain atlas coordinates from normal data")
    _tokens(errors, terrain_cpp, ("upload_texture(&lightmap_texture_, lightmap_rgba, lightmap_width, lightmap_height, GL_LINEAR)",
                                  "glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, rgba)"),
           "existing linear 16x16 lightmap upload/update")

    game = upstream["crates/horizon-client/src/game.rs"]
    hud = upstream["crates/horizon-client-render/src/hud.rs"]
    gfx = upstream["crates/horizon-client-render/src/gfx.rs"]
    weather_rs = upstream["crates/horizon-client-render/src/weather.rs"]
    weather_gfx = upstream["crates/horizon-client-render/src/gfx/weather.rs"]
    entity_wgsl = upstream["crates/horizon-client-render/src/entity.wgsl"]
    _tokens(errors, game, (
        "let atlas = &self.gui.atlas", 'atlas.sprites.get("environment/rain")',
        'atlas.sprites.get("environment/snow")', "self.settings.weather_radius.clamp(0, 15)",
        "weather::vertices(",
    ), "Game weather resource/geometry source")
    _tokens(errors, hud, ('"environment"', '"entity"'), "HudAtlas entity/environment pack")
    _tokens(errors, gfx, (
        "hud_atlas: (&[u8], u32, u32)", "let (atlas_pixels, atlas_width, atlas_height) = hud_atlas",
        'label: Some("Shared atlas")', "hud.atlas_texture = Some(atlas.clone())",
        "resource: wgpu::BindingResource::TextureView(&atlas_view)",
        "self.weather\n                    .draw(&mut pass, &self.entity_group, native_weather)",
    ), "upstream shared entity atlas identity")
    _tokens(errors, weather_rs, (
        "pub struct Vertex", "pub rect: [f32; 4]", "pub animation: [f32; 4]",
        "pub bases: [u32; 4]", "pub color: u32", "pub light: u32", "pub snow: u32",
        "pub struct Time", "pub values: [f32; 4]", "(ticks & 131_071) as f32", "(ticks & 511) as f32",
    ), "upstream weather wire source")
    vanilla_pipeline_start = weather_gfx.find("label: Some(\"Weather\")")
    vanilla_pipeline_end = weather_gfx.find("let uniform =", vanilla_pipeline_start)
    vanilla_pipeline = weather_gfx[vanilla_pipeline_start:vanilla_pipeline_end]
    _tokens(errors, vanilla_pipeline, (
        "depth_stencil: Some(depth_stencil())", "BlendState::ALPHA_BLENDING",
    ), "upstream vanilla weather pipeline state")
    depth_state_start = weather_gfx.find("fn depth_stencil()")
    depth_state = weather_gfx[depth_state_start:] if depth_state_start >= 0 else ""
    _tokens(errors, depth_state, (
        "depth_write_enabled: Some(false)", "depth_compare: Some(wgpu::CompareFunction::GreaterEqual)",
    ), "upstream vanilla weather depth policy")
    native_pipeline_start = weather_gfx.find("label: Some(\"Native shader pack weather\")")
    native_pipeline = weather_gfx[native_pipeline_start:] if native_pipeline_start >= 0 else ""
    _tokens(errors, native_pipeline, (
        "src_factor: wgpu::BlendFactor::Zero", "dst_factor: wgpu::BlendFactor::One",
    ), "upstream native-pack weather alpha-preservation policy")
    _tokens(errors, entity_wgsl, (
        "fn weather_phase(", "let ticks = time.x + animation.y", "let offset = step * animation.x",
        "offset % 32.0", "let u_time = t * 0.01", "let du = u_time * animation.z",
        "let dv = v_time * 0.001", "weather_double_plus_float(bases.xy, du)",
        "weather_double_plus_float(bases.zw, dv)", "fn weather_texel(",
        "floor(fract(uv) * vec2<f32>(extent))", "fn weather_color(",
        "if color.a < 0.1 { discard; }", "color *= in.light_color",
        "max(linear_fog(in.spherical", "linear_fog(in.cylindrical",
    ), "upstream weather shader equations")
    _ordered(errors, gfx, ("if cloud_quads > 0", "self.weather\n                    .draw", "LevelRenderer: the world border", "executeSeeThrough"),
             "upstream weather pass order")

    adapter = repo["patches/horizon-078/gles2-native-build.py"]
    hud_adapter = _read(repo_root, "patches/horizon-078/gles2-hud-adapter.py", errors)
    _tokens(errors, hud_adapter, ("atlas_rgba: &atlas.pixels", "atlas_width: atlas.width", "atlas_height: atlas.height"),
           "Frame HUD atlas byte handoff")
    _tokens(errors, repo["tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt"],
            ("gles2_weather_renderer.cpp",), "native CMake source list")
    _tokens(errors, adapter, ("gles2_weather_renderer.h", "gles2_weather_renderer.cpp", ".file(native.join(\"gles2_weather_renderer.cpp\"))"),
           "Android cdylib build source list")

    source_map = repo["patches/horizon-078/android5-migration-source-map.json"]
    patcher_map = repo["patches/horizon-078/android5-patcher-map.json"]
    workflow = repo[".github/workflows/pavohorizon-078-android22-diagnostic.yml"]
    _tokens(errors, source_map, ("frame-wire-weather", "frame-wire-weather-time", "rust-weather-ffi",
                                 "cpp-weather-ffi", "weather-80-to-56", "gles2_weather_renderer.cpp"),
           "weather source-map entries")
    _tokens(errors, patcher_map, ("gles2-weather-pass-check.py", "test_gles2_weather_pass.py"),
           "weather patcher-map entries")
    _tokens(errors, workflow, ("gles2-weather-pass-check.py", "test_gles2_weather_pass.py"),
           "static diagnostic workflow weather checks")
    try:
        json.loads(source_map)
        json.loads(patcher_map)
    except ValueError as exc:
        errors.append(f"weather source/patcher map JSON is invalid: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--upstream-root", type=Path)
    args = parser.parse_args()
    upstream_root = args.upstream_root or args.repo_root / "upstream/horizon-078"
    errors = check(args.repo_root.resolve(), upstream_root.resolve())
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: Frame v1 rain/snow decode, shared entity atlas, GLES2 shader/state, pre-clear reservation, ordering and lifecycle are connected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
