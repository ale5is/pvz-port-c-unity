#!/usr/bin/env python3
"""Source and generated-fixture checker for the vanilla GLES2 sky passes."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# Explicit device limit: the exact 32-vec4 fan plus matrix and sky/fog uniforms
# requires at least 48 fragment uniform vectors and fragment highp. Devices
# below either GLES2 capability fail during pre-clear shader initialization;
# the checker deliberately rejects any fallback approximation.

def require(condition, message):
    if not condition:
        raise SystemExit("GLES2 sky check failed: " + message)

def check_sources(upstream):
    vendor = json.loads((HERE / "android5-upstream-vendor.json").read_text(encoding="utf-8"))
    require(vendor.get("commit") == "68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29",
            "upstream vendor pin is not Horizon 0.7.8 commit 68a2c4d")
    wgsl = (upstream / "crates/horizon-client-render/src/terrain.wgsl").read_text(encoding="utf-8")
    fan = (upstream / "crates/horizon-client-render/src/gfx/sunrise_fan.rs").read_text(encoding="utf-8")
    gfx = (upstream / "crates/horizon-client-render/src/gfx.rs").read_text(encoding="utf-8")
    frame = (upstream / "crates/horizon-client-render/src/frame.rs").read_text(encoding="utf-8")
    render_types = (upstream / "crates/horizon-render-types/src/lib.rs").read_text(encoding="utf-8")
    environment = (upstream / "crates/horizon-client-render/src/environment.rs").read_text(encoding="utf-8")
    shader = (HERE / "gles2-sky-background.cpp").read_text(encoding="utf-8")
    helper = (HERE / "gles2-sky-fan-helper.rs").read_text(encoding="utf-8")
    patcher = (HERE / "gles2-sky-background.py").read_text(encoding="utf-8")
    for marker in ("fn disc_distance(", "fn sky_fog(", "fn sunrise_weight_full(", "fn sky_along_ray(", "@fragment fn fs_sky(", "@fragment fn fs_dark_disc("):
        require(marker in wgsl, "pinned terrain.wgsl lost " + marker)
    for marker in ("if d.y * y <= 0.0", "512.0 * cos(sector * 0.5) / cos(delta)",
                   "let end = globals.fog_ends.x",
                   "let f = max(linear_fog(dist.x, 0.0, end), linear_fog(dist.y, end, end))",
                   "let s = apex + k1 - k0", "s * triangle.w > 0.0", "apex * s >= 0.0",
                   "k1 * s >= 0.0", "k0 * s <= 0.0", "mix(color, globals.sunrise.rgb, w * globals.sunrise.a)"):
        require(marker in wgsl, "pinned sky equation changed: " + marker)
    for marker in ("pub fn normals(alpha: f32, sun: Vec3)", "r0.cross(r1)", "r0.cross(apex)", "rotate_x90"):
        require(marker in fan, "pinned sunrise_fan.rs lost " + marker)
    require("inverse_view: view.inverse().to_cols_array_2d()" in gfx, "upstream sky inverse-view contract changed")
    require("sunrise_fan: sunrise_fan::normals(frame.sky.sunrise_color[3], sun)" in gfx,
            "upstream sunrise fan source changed")
    for marker in ("frame.fog.map_or(frame.distance.min(512.0), |f| f.sky_end)",
                   "frame.fog.map_or(2048.0, |f| f.cloud_end)"):
        require(marker in gfx, "upstream sky/cloud fog end mapping changed: " + marker)
    for marker in ("pub sky_blocked: bool", "pub skybox: bool", "pub dark_disc: bool", "pub fog: Option<crate::fog::FogData>"):
        require(marker in frame, "upstream Frame input changed: " + marker)
    for marker in ("pub sky_color: [f32; 3]", "pub sun_angle: f32", "pub sunrise_color: [f32; 4]"):
        require(marker in render_types, "upstream Sky input changed: " + marker)
    require("pub use horizon_render_types::Sky;" in environment,
            "environment module no longer re-exports the backend-neutral Sky value")
    require("fn sky_visible(frame: &Frame) -> bool {\n    !frame.title && frame.skybox && sky_open(frame)" in gfx,
            "upstream sky visibility gate changed")
    sky_draw = gfx.index("if !late_sky && (frame.title || (sky_visible && (frame.skybox || frame.end_sky)))")
    celestial_draw = gfx.index("if celestial_vertices > 0 && !pack_draws_celestial")
    dark_draw = gfx.index("if !frame.title && frame.dark_disc && !pack_draws_sky")
    terrain_draw = gfx.index("match self\n                .flat", dark_draw)
    require(sky_draw < celestial_draw < dark_draw < terrain_draw,
            "upstream vanilla sky/celestial/dark-disc order changed")
    for marker in ("disc_distance(vec3 d, float y)", "sky_fog(vec3 color, vec2 dist)",
                   "float sunrise_weight(vec3 d)", "u_sunrise_fan[32]", "GL_MAX_FRAGMENT_UNIFORM_VECTORS",
                   "#error GLES2 sky background requires fragment highp precision", "gl_FragColor"):
        require(marker in shader, "GLSL implementation missing " + marker)
    require("for (int i = 0; i < 16; ++i)" in shader and "u_sunrise_fan[" in shader,
            "sunrise fan must emit literal-index triangle tests")
    require("const int next = (i + 1) % 16" in shader
            and "std::to_string(16 + next)" in shader and "std::to_string(i)" in shader,
            "C++ source must generate compile-time GLSL fan indices")
    generated_indices = {(i, 16 + ((i + 1) % 16)) for i in range(16)}
    require(len(generated_indices) == 16 and {n for pair in generated_indices for n in pair} == set(range(32)),
            "unrolled fan must reference each of the 32 upstream normals")
    for marker in ("d.y * y <= 0.0", "512.0 * cos(sector * 0.5) / cos(delta)",
                   "linear_fog(dist.x, 0.0, u_sky_fog_end)",
                   "linear_fog(dist.y, u_sky_fog_end, u_cloud_fog_end)",
                   "s * triangle.w > 0.0", "apex * s >= 0.0", "k1 * s >= 0.0", "k0 * s <= 0.0",
                   "mix(color, u_sunrise.rgb, weight * u_sunrise.a)"):
        require(marker in shader, "GLSL sky equation missing " + marker)
    for marker in ("const int next = (i + 1) % 16", "std::to_string(16 + next)",
                   "std::to_string(i)", "fragment_uniforms < 48"):
        require(marker in shader, "unrolled shader or GLES2 capability gate missing " + marker)
    for marker in ("sun.z < 0.0", "a.sin() * 120.0", "a.cos() * 120.0", "r0.cross(r1)", "r0.cross(apex)"):
        require(marker in helper, "CPU sunrise fan helper missing " + marker)
    for marker in ("sky_fog_end = frame_fog_data.map_or(frame_distance.min(512.0), |fog| fog.sky_end)",
                   "cloud_fog_end = frame_fog_data.map_or(2048.0, |fog| fog.cloud_end)",
                   "sky_fog_end: f32, cloud_fog_end: f32",
                   "fan.as_ptr().cast(), sky_fog_end, cloud_fog_end"):
        require(marker in patcher, "sky/cloud fog ends are not carried through FFI: " + marker)
    require('if "handle->sky_background.release();" not in cpp:' in patcher
            and 'cpp = once(cpp, "    delete handle;"' in patcher,
            "sky patcher must add destroy cleanup without depending on the order of other renderer owners")
    require('if "handle->sky_background.abandon_context();" not in cpp:' in patcher
            and 'cpp = once(cpp, "    handle->initialized = false;"' in patcher,
            "sky patcher must add context-loss cleanup without depending on the order of other renderer owners")
    require("ensure_sky_initialized()?" in patcher and "begin_frame(generation, frame_clear)?" in patcher,
            "shader preparation must precede frame clear")
    require("draw_sky_background(" in patcher
            and "skips sky/celestial passes when sky_blocked" in patcher
            and "dark-disc pass after the stars pass" in patcher
            and "dark_disc_gate" in patcher and "if draw_dark_disc" in patcher,
            "sky patcher must submit the dark disc after the stars pass")

def make_fixture(root):
    native = root / "crates/horizon-android/gles2-native"
    native.mkdir(parents=True)
    (root / "crates/horizon-client/src/android").mkdir(parents=True)
    (root / "crates/horizon-android").mkdir(exist_ok=True)
    cpp_source = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
    for name in ("horizon_gles2_bridge.h", "horizon_gles2_bridge.cpp"):
        shutil.copyfile(cpp_source / name, native / name)
    (root / "crates/horizon-android/build.rs").write_text(
        '        "gles2_terrain_renderer.cpp",\n'
        '        "gles2-line-renderer.cpp",\n'
        '        .file(native.join("gles2_terrain_renderer.cpp"))\n'
        '        .file(native.join("gles2-line-renderer.cpp"))\n', encoding="utf-8")
    (root / "crates/horizon-android/gles2_native.rs").write_text(
        'unsafe extern "C" {\n    fn pavo_gles2_draw_sections(\n}\n'
        'impl Backend {\n    pub(crate) fn draw_sections(\n}\n', encoding="utf-8")
    runtime = '''impl Runtime {
    pub(crate) fn render_terrain_and_hud(
        let unsupported = if frame.title {
        } else if frame.dark_disc {
            Some("the dark disc")
        } else {
            None
        };
        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;
        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;
        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;
        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;
        let frame_fog_data = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;
        let resolved_frame_fog = native_frame_fog(frame_fog_data, frame_underwater, frame_environment_fog, frame_water_fog, frame_sky.fog_color, frame_distance);
        let native_fog_color = resolved_frame_fog.color;
        let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked { [0.0, 0.0, 0.0, 1.0] } else { clear };
        let framebuffer_size = self.begin_frame(generation, frame_clear)?;
        if frame_end_sky && !frame_underwater && !frame_sky_blocked {
            self.draw_end_sky(uv, &native_mvp)?;
        }
        if !frame_underwater && !frame_sky_blocked
            && native_frame_fields.field(52)?.element_count > 0
        {
            self.renderer.draw_frame_entity_pass_v1(
                &native_frame_fields, NativeFrameEntityPassV1::Celestial, &native_mvp,
            )?;
        }
        // Match Horizon's entity ordering around the opaque and translucent terrain passes.
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_detail_distance, true, false)?;
    }
}
'''
    (root / "crates/horizon-client/src/android/gles2_egl.rs").write_text(runtime, encoding="utf-8")

def check_fixture():
    with tempfile.TemporaryDirectory(prefix="gles2-sky-fixture-") as temp:
        fixture = Path(temp)
        make_fixture(fixture)
        command = [sys.executable, str(HERE / "gles2-sky-background.py"), str(fixture)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "patcher rejected complete fixture: " + first.stderr)
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "patcher is not idempotent: " + second.stderr)
        runtime = (fixture / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
        native = (fixture / "crates/horizon-android/gles2_native.rs").read_text(encoding="utf-8")
        bridge = (fixture / "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
        build = (fixture / "crates/horizon-android/build.rs").read_text(encoding="utf-8")
        clear = runtime.index("self.begin_frame(generation, frame_clear)?")
        draw = runtime.index("self.renderer.draw_sky_background(")
        celestial = runtime.index("NativeFrameEntityPassV1::Celestial")
        end_sky = runtime.index("self.draw_end_sky(")
        dark_disc = runtime.index("self.renderer.draw_sky_background(", draw + 1)
        terrain = runtime.index("self.draw_sections(")
        prepare = runtime.index("self.renderer.ensure_sky_initialized()?")
        dark_disc_input = runtime.index("let frame_dark_disc =")
        require("Some(\"the dark disc\")" not in runtime
                and dark_disc_input < prepare < clear < draw < end_sky < celestial < dark_disc < terrain,
                "sky background, End sky, celestial bodies and the ordered dark disc must precede terrain")
        invalid = runtime.index("Vanilla GLES2 sky inputs are invalid")
        require(invalid < clear, "invalid sky inputs must fail before the back buffer is cleared")
        for marker in ("decode_frame_v1_bool32(native_frame_fields.field(17)",
                       "decode_frame_v1_bool32(native_frame_fields.field(21)",
                       "decode_frame_v1_bool32(native_frame_fields.field(22)",
                       "decode_frame_v1_bool32(native_frame_fields.field(28)",
                       "let draw_vanilla_sky = frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
                       "let draw_dark_disc = frame_dark_disc",
                       "if frame_end_sky && !frame_underwater && !frame_sky_blocked",
                       "if !frame_underwater && !frame_sky_blocked",
                       "native_frame_fields.field(52)?.element_count > 0",
                       "NativeFrameEntityPassV1::Celestial",
                       "gles2_sunrise_fan_normals", "frame_view.view.inverse()",
                       "let sky_fog_end = frame_fog_data.map_or(frame_distance.min(512.0), |fog| fog.sky_end)",
                       "let cloud_fog_end = frame_fog_data.map_or(2048.0, |fog| fog.cloud_end)",
                       "&sky_sunrise_fan, sky_fog_end, cloud_fog_end, false",
                       "&sky_sunrise_fan, sky_fog_end, cloud_fog_end, true",
                       "if draw_dark_disc"):
            require(marker in runtime, "runtime missing validated sky input " + marker)
        for marker in (
            "let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;",
            "let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;",
        ):
            require(runtime.count(marker) == 1,
                    "sky patcher must preserve exactly one existing base decoder: " + marker)
        for marker in ("pavo_gles2_initialize_sky_background", "pavo_gles2_draw_sky_background"):
            require(marker in native and marker in bridge, "FFI bridge missing " + marker)
        require("handle->line_renderer.release();" in bridge and "handle->weather_renderer.release();" in bridge
                and "handle->sky_background.release();" in bridge,
                "bridge destroy must release line, weather and sky renderers")
        require("handle->line_renderer.abandon_context();" in bridge and "handle->weather_renderer.abandon_context();" in bridge
                and "handle->sky_background.abandon_context();" in bridge,
                "bridge context loss must abandon line, weather and sky renderers")
        for marker in ("sky_fog_end: f32, cloud_fog_end: f32", "cloud_fog_end, i32::from(dark_disc)"):
            require(marker in native, "Rust FFI/method omits cloud fog end: " + marker)
        require('native.join("gles2-sky-background.cpp")' in build,
                "Cargo build does not compile sky renderer")
        for marker in ("float sky_fog_end,", "float cloud_fog_end, int dark_disc",
                       "sky_fog_end, cloud_fog_end, dark_disc != 0"):
            require(marker in bridge, "C++ bridge does not carry both fog ends: " + marker)
        header = (fixture / "crates/horizon-android/gles2-native/horizon_gles2_bridge.h").read_text(encoding="utf-8")
        sky_cpp = (fixture / "crates/horizon-android/gles2-native/gles2-sky-background.cpp").read_text(encoding="utf-8")
        for marker in ("float sky_fog_end,", "float cloud_fog_end, int dark_disc"):
            require(marker in header, "C++ bridge header missing cloud fog end")
        for marker in ("u_cloud_fog_end", "linear_fog(dist.y, u_sky_fog_end, u_cloud_fog_end)",
                       "glUniform1f(cloud_fog_end_, cloud_fog_end)",
                       "glUniform1f(dark_disc_, dark_disc ? 1.0f : 0.0f)"):
            require(marker in sky_cpp, "GLSL renderer missing cloud fog end: " + marker)
        sky_draw_start = sky_cpp.index("bool Gles2SkyBackground::draw(")
        panorama_init_start = sky_cpp.index("bool Gles2SkyBackground::initialize_title_panorama(", sky_draw_start)
        draw_body = sky_cpp[sky_draw_start:panorama_init_start]
        title_draw_start = sky_cpp.index("bool Gles2SkyBackground::draw_title_panorama(", panorama_init_start)
        title_draw_end = sky_cpp.index("void Gles2SkyBackground::abandon_context(", title_draw_start)
        title_draw_body = sky_cpp[title_draw_start:title_draw_end]
        require(draw_body.count("glDrawArrays(") == 1,
                "vanilla sky renderer invocation must draw exactly one pass")
        require(title_draw_body.count("glDrawArrays(") == 1,
                "title panorama renderer invocation must draw exactly one pass")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, default=ROOT / "upstream/horizon-078")
    args = parser.parse_args()
    check_sources(args.upstream.resolve())
    check_fixture()
    print("GLES2 sky source checks and generated fixture/idempotence checks passed.")

if __name__ == "__main__":
    main()
