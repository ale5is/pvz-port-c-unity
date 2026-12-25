#!/usr/bin/env python3
"""Verify exact upstream star geometry and generated GLES2 Frame v1 wiring."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def require(condition, message):
    if not condition:
        raise SystemExit("GLES2 stars check failed: " + message)


def check_sources(upstream):
    stars_rs = (upstream / "crates/horizon-client-render/src/gfx/stars.rs").read_text(encoding="utf-8")
    stars_wgsl = (upstream / "crates/horizon-client-render/src/gfx/stars.wgsl").read_text(encoding="utf-8")
    gfx = (upstream / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
    abi = (HERE / "renderer-frame-v1-abi.py").read_text(encoding="utf-8")
    cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2-stars-renderer.cpp").read_text(encoding="utf-8")
    header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2-stars-renderer.h").read_text(encoding="utf-8")
    patcher = (HERE / "gles2-stars.py").read_text(encoding="utf-8")

    for marker in (
        "LegacyRandom::new(10842)", "for _ in 0..1500", "random.next_float() * 2.0 - 1.0",
        "let center = Vec3::new(x, y, z).normalize() * 100.0",
        "out.extend([quad[0], quad[1], quad[2], quad[0], quad[2], quad[3]])",
        "brightness.clamp(0.0, 1.0)", "depth_compare: Some(wgpu::CompareFunction::Always)",
        "depth_write_enabled: Some(false)", "src_factor: wgpu::BlendFactor::SrcAlpha",
        "dst_factor: wgpu::BlendFactor::One", "cull_mode: None",
    ):
        require(marker in stars_rs, "upstream stars.rs contract changed or missing: " + marker)
    for marker in (
        "clip_from_sky: mat4x4<f32>", "color: vec4<f32>",
        "stars.clip_from_sky * vec4(position, 1.0)", "return stars.color",
    ):
        require(marker in stars_wgsl, "upstream stars.wgsl contract changed or missing: " + marker)
    require("self.stars.prepare(" in gfx and "jittered * rotation" in gfx,
            "Frame stars matrix must remain jittered projection * sky rotation")
    require('Some("lightning bolt pass")' not in patcher,
            "stars installer must not restore the obsolete lightning fail-closed gate")
    require("push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 53, star_count, &star_bytes[..star_count as usize * 68])?;" in abi
            and '"OPTIONAL_STARS_V1": 68' in abi,
            "Frame v1 field 53 must remain the optional 68-byte matrix/brightness record")
    for marker in (
        "u_clip_from_sky", "u_color", "glDepthFunc(GL_ALWAYS)", "glDepthMask(GL_FALSE)",
        "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)",
        "glDisable(GL_CULL_FACE)", "glDisable(GL_SCISSOR_TEST)", "glDisable(GL_STENCIL_TEST)",
        "glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)", "GL_COLOR_WRITEMASK",
        "glBufferData(GL_ARRAY_BUFFER", "abandon_context()",
        "std::this_thread::get_id()", "radius < 99.9f || radius > 100.1f",
    ):
        require(marker in cpp, "native star renderer missing contract: " + marker)
    require("Gles2StarsRenderer" in header,
            "native stars renderer class is missing")
    for marker in (
        "frame_v1_field_bytes(field, 53, 68)", "decode_frame_v1_stars",
        "pub fn gles2_star_triangles()", "gles2_star_triangles()",
        "glam::Mat4::from_cols_array(&native_mvp) * glam::Mat4::from_cols_array(&rotation)",
        "self.renderer.prepare_stars(&self.star_vertices)?",
        "self.renderer.draw_stars(&matrix, brightness)?", "pavo_gles2_prepare_stars",
        "pavo_gles2_draw_stars", "stars_renderer.prepare", "stars_renderer.draw",
        "stars draw before dark disc",
    ):
        require(marker in patcher, "Frame v1 stars patcher missing: " + marker)
    for marker in (
        "decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)",
        "decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)",
        "frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
    ):
        require(marker in patcher, "Frame v1 stars visibility must use decoded fields: " + marker)
    require("frame.skybox" not in patcher and "frame.underwater" not in patcher
            and "frame.sky_blocked" not in patcher and "frame.end_sky" not in patcher,
            "stars patcher must not inject direct Frame access after Frame v1 validation")


def make_fixture(root):
    native = root / "crates/horizon-android/gles2-native"
    native.mkdir(parents=True)
    (root / "crates/horizon-client/src/android").mkdir(parents=True)
    (root / "crates/horizon-client-render/src").mkdir(parents=True)
    (root / "crates/horizon-android").mkdir(exist_ok=True)
    cpp = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
    bridge_header = (cpp / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
    bridge_header = bridge_header.replace('#include "gles2-stars-renderer.h"\n', "")
    bridge_header = bridge_header.replace(
        "int pavo_gles2_prepare_stars(PavoGles2Handle* handle, const float* xyz, std::size_t vertex_count);\n"
        "int pavo_gles2_draw_stars(PavoGles2Handle* handle, const float clip_from_sky[16], float brightness);\n", "")
    (native / "horizon_gles2_bridge.h").write_text(bridge_header, encoding="utf-8")
    bridge_cpp = (cpp / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
    bridge_cpp = bridge_cpp.replace(
        '#include "gles2_weather_renderer.h"\n',
        '#include "gles2_weather_renderer.h"\n#include "gles2-sky-background.h"\n', 1)
    bridge_cpp = bridge_cpp.replace(
        "    pavo::Gles2WeatherRenderer weather_renderer;\n",
        "    pavo::Gles2WeatherRenderer weather_renderer;\n    pavo::Gles2SkyBackground sky_background;\n", 1)
    bridge_cpp = bridge_cpp.replace(
        "    handle->weather_renderer.release();\n",
        "    handle->weather_renderer.release();\n    handle->sky_background.release();\n", 1)
    bridge_cpp = bridge_cpp.replace(
        "    handle->weather_renderer.abandon_context();\n",
        "    handle->weather_renderer.abandon_context();\n    handle->sky_background.abandon_context();\n", 1)
    (native / "horizon_gles2_bridge.cpp").write_text(bridge_cpp, encoding="utf-8")
    (root / "crates/horizon-android/build.rs").write_text(
        '        "gles2_weather_renderer.cpp",\n'
        '        .file(native.join("gles2_weather_renderer.cpp"))\n'
        '        "gles2-sky-background.cpp",\n'
        '        .file(native.join("gles2-sky-background.cpp"))\n', encoding="utf-8")
    (root / "crates/horizon-client-render/src/gfx.rs").write_text("mod stars;\n", encoding="utf-8")
    (root / "crates/horizon-android/gles2_native.rs").write_text('''
unsafe extern "C" {
    fn pavo_gles2_draw_weather(
        handle: *mut c_void, mvp: *const f32, fog_color: *const f32, fog_range: *const f32,
    ) -> i32;
}
impl Backend {
    pub(crate) fn draw_weather(&mut self) -> Result<(), String> {
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
    /// Drop HUD GL objects when the loading atlas is replaced.
}
fn frame_v1_field_bytes<'a>(field: &'a NativeFrameFieldViewV1, expected_id: u32, expected_stride: u32) -> Result<&'a [u8], String> { todo!() }
pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}
''', encoding="utf-8")
    (root / "crates/horizon-client/src/android/gles2_egl.rs").write_text('''
struct Runtime {
    lightning_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>,
}
impl Runtime {
    fn new() -> Self {
        Self {
            cached_assets: None, entity_scratch: Vec::new(), glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),
            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),
            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),
            cloud_texture: (0, 0, Vec::new()),
            end_sky_cache: None,
        }
    }
    fn render() {
        let frame_celestial = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)?;
        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;
        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;
        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;
        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;
        self.renderer.prepare_weather(&self.weather_scratch)?;
        self.begin_frame(generation, frame_clear)?;
        // Horizon draws the dark disc after celestial bodies and night stars.
        if draw_dark_disc {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov, &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color, &sky_sunrise_fan, sky_fog_end, cloud_fog_end, true)?;
        }
        // Match Horizon's entity ordering around the opaque and translucent terrain passes.
        self.draw_sections(generation, &native_mvp)?;
    }
}
''', encoding="utf-8")


def check_fixture():
    with tempfile.TemporaryDirectory(prefix="gles2-stars-fixture-") as temp:
        fixture = Path(temp)
        make_fixture(fixture)
        command = [sys.executable, str(HERE / "gles2-stars.py"), str(fixture)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "stars patcher rejected fixture: " + first.stdout + first.stderr)
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "stars patcher is not idempotent: " + second.stdout + second.stderr)
        runtime = (fixture / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
        for marker in (
            "let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;",
            "let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;",
        ):
            require(runtime.count(marker) == 1,
                    "stars patcher must reuse the existing sky decoder exactly once: " + marker)
        native = (fixture / "crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
        build = (fixture / "crates/horizon-android/build.rs").read_text(encoding="utf-8")
        sky = runtime.index("self.begin_frame(generation, frame_clear)?")
        stars_prepare = runtime.index("self.renderer.prepare_stars(&self.star_vertices)?")
        stars_draw = runtime.index("self.renderer.draw_stars(&matrix, brightness)?")
        dark_disc = runtime.index("self.renderer.draw_sky_background(", stars_draw)
        terrain = runtime.index("self.draw_sections(")
        require(stars_prepare < sky < stars_draw < dark_disc < terrain,
                "star VBO must be prepared before clear; stars must draw after clear, before dark disc and terrain")
        for marker in (
            "decode_frame_v1_stars(native_frame_fields.field(53)?)?",
            "glam::Mat4::from_cols_array(&native_mvp) * glam::Mat4::from_cols_array(&rotation)",
            "decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)",
            "decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)",
            "frame_stars.is_some() && frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
            "if frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
        ):
            require(marker in runtime, "generated Runtime missing stars visibility/Frame gate: " + marker)
        prepare_at = runtime.index("self.renderer.prepare_stars(&self.star_vertices)?")
        prepare_if = runtime.rfind("if ", 0, prepare_at)
        prepare_block = runtime[prepare_if:prepare_at]
        require("frame." not in prepare_block,
                "stars preparation must use decoded Frame v1 values after bind: " + prepare_block.strip())
        draw_at = runtime.index("self.renderer.draw_stars(&matrix, brightness)?")
        draw_if = runtime.rfind("if ", 0, draw_at)
        draw_block = runtime[draw_if:draw_at]
        require("frame." not in draw_block,
                "stars draw must use decoded Frame v1 values after bind: " + draw_block.strip())
        for marker in ("fn pavo_gles2_prepare_stars", "fn pavo_gles2_draw_stars", "decode_frame_v1_stars"):
            require(marker in native, "generated Rust native module missing " + marker)
        require('native.join("gles2-stars-renderer.cpp")' in build,
                "Cargo native build omits the stars renderer")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, default=ROOT / "upstream/horizon-078")
    args = parser.parse_args()
    check_sources(args.upstream.resolve())
    check_fixture()
    print("GLES2 Frame v1 stars source, fixture, idempotence and pass-order checks passed.")


if __name__ == "__main__":
    main()
