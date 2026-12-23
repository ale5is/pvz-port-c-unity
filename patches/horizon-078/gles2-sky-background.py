#!/usr/bin/env python3
"""Install exact vanilla skybox and dark-disc GLES2 passes after native build."""
import argparse
from pathlib import Path
import shutil

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
native = root / "crates/horizon-android/gles2-native"
runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
native_rs = root / "crates/horizon-android/gles2_native.rs"
build_rs = root / "crates/horizon-android/build.rs"
bridge_h = native / "horizon_gles2_bridge.h"
bridge_cpp = native / "horizon_gles2_bridge.cpp"
if not all(p.exists() for p in (native, runtime, native_rs, build_rs, bridge_h, bridge_cpp)):
    raise SystemExit("Run gles2-native-build.py first; generated GLES2 backend is incomplete")

def once(source, old, new, label):
    if new in source:
        if source.count(new) != 1:
            raise SystemExit(f"{label}: duplicate installed block")
        return source
    if source.count(old) != 1:
        raise SystemExit(f"{label}: expected one insertion anchor, found {source.count(old)}")
    return source.replace(old, new, 1)

def merge_sky_header(current: str) -> str:
    if "bool initialize_title_panorama();" not in current:
        anchor = "    bool initialize();\n"
        if current.count(anchor) != 1:
            raise SystemExit("Production sky header has an unknown initialize API")
        current = current.replace(anchor, anchor + (
            "    bool initialize_title_panorama();\n"
            "    bool set_title_panorama(std::uint32_t size, const std::uint8_t* rgba, std::size_t length);\n"
            "    bool draw_title_panorama(const float view_proj[16]);\n"
        ), 1)
    if "GLuint panorama_program_ = 0;" not in current:
        anchor = "    GLint dark_disc_ = -1;\n"
        if current.count(anchor) != 1:
            raise SystemExit("Production sky header has an unknown resource layout")
        current = current.replace(anchor, anchor + (
            "    GLuint panorama_program_ = 0;\n"
            "    GLuint panorama_vertex_buffer_ = 0;\n"
            "    GLuint panorama_texture_ = 0;\n"
            "    GLint panorama_view_proj_ = -1;\n"
            "    GLint panorama_sampler_ = -1;\n"
            "    bool panorama_ready_ = false;\n"
        ), 1)
    return current


def merge_sky_cpp(current: str, template: str) -> str:
    if "#include <limits>" not in current:
        anchor = "#include <cstdio>\n"
        if current.count(anchor) != 1:
            raise SystemExit("Production sky cpp has an unknown include layout")
        current = current.replace(anchor, anchor + "#include <limits>\n", 1)
    if "constexpr char kPanoramaVertexShader[]" not in current:
        begin = template.index("constexpr char kPanoramaVertexShader[]")
        end = template.index("// sunrise_weight_full", begin)
        block = template[begin:end]
        anchor = "// sunrise_weight_full"
        if current.count(anchor) != 1:
            raise SystemExit("Production sky cpp has an unknown shader insertion anchor")
        current = current.replace(anchor, block + anchor, 1)
    if "bool Gles2SkyBackground::initialize_title_panorama()" not in current:
        begin = template.index("bool Gles2SkyBackground::initialize_title_panorama()")
        end = template.index("void Gles2SkyBackground::abandon_context()", begin)
        methods = template[begin:end]
        anchor = "void Gles2SkyBackground::abandon_context()"
        if current.count(anchor) != 1:
            raise SystemExit("Production sky cpp has an unknown context-release anchor")
        current = current.replace(anchor, methods + anchor, 1)

    abandon_start = current.index("void Gles2SkyBackground::abandon_context()")
    abandon_end = current.index("void Gles2SkyBackground::release()", abandon_start)
    abandon = current[abandon_start:abandon_end]
    if "panorama_program_ = 0;" not in abandon:
        anchor = "    vertex_buffer_ = 0;\n"
        if abandon.count(anchor) != 1:
            raise SystemExit("Production sky abandon_context has an unknown resource layout")
        abandon = abandon.replace(anchor, anchor + (
            "    panorama_program_ = 0;\n"
            "    panorama_vertex_buffer_ = 0;\n"
            "    panorama_texture_ = 0;\n"
            "    panorama_view_proj_ = -1;\n"
            "    panorama_sampler_ = -1;\n"
            "    panorama_ready_ = false;\n"
        ), 1)
        current = current[:abandon_start] + abandon + current[abandon_end:]

    release_start = current.index("void Gles2SkyBackground::release()")
    release_end = current.index("}  // namespace pavo", release_start)
    release = current[release_start:release_end]
    if "if (panorama_texture_) glDeleteTextures" not in release:
        anchor = "    if (program_) glDeleteProgram(program_);\n"
        if release.count(anchor) != 1:
            raise SystemExit("Production sky release has an unknown resource layout")
        release = release.replace(anchor, anchor + (
            "    if (panorama_vertex_buffer_) glDeleteBuffers(1, &panorama_vertex_buffer_);\n"
            "    if (panorama_texture_) glDeleteTextures(1, &panorama_texture_);\n"
            "    if (panorama_program_) glDeleteProgram(panorama_program_);\n"
        ), 1)
        anchor = "    program_ = 0;\n"
        if release.count(anchor) != 1:
            raise SystemExit("Production sky release reset block is unknown")
        release = release.replace(anchor, anchor + (
            "    panorama_vertex_buffer_ = 0;\n"
            "    panorama_texture_ = 0;\n"
            "    panorama_program_ = 0;\n"
            "    panorama_view_proj_ = -1;\n"
            "    panorama_sampler_ = -1;\n"
            "    panorama_ready_ = false;\n"
        ), 1)
        current = current[:release_start] + release + current[release_end:]
    return current


for name in ("gles2-sky-background.h", "gles2-sky-background.cpp"):
    src = Path(__file__).with_name(name)
    dst = native / name
    template = src.read_text(encoding="utf-8")
    if not dst.exists():
        shutil.copyfile(src, dst)
        continue
    current = dst.read_text(encoding="utf-8")
    merged = merge_sky_header(current) if name.endswith(".h") else merge_sky_cpp(current, template)
    if merged != current:
        dst.write_text(merged, encoding="utf-8")

h = bridge_h.read_text(encoding="utf-8")
h = once(h, "int pavo_gles2_draw_sections(\n", """int pavo_gles2_initialize_sky_background(PavoGles2Handle* handle);
int pavo_gles2_draw_sky_background(
    PavoGles2Handle* handle, const float inverse_view[16], float aspect,
    float tan_half_fov, const float fog_color[4], const float sky_color[3],
    const float sunrise[4], const float sunrise_fan[128], float sky_fog_end,
    float cloud_fog_end, int dark_disc);
int pavo_gles2_draw_sections(
""", "bridge declarations")
bridge_h.write_text(h, encoding="utf-8")

cpp = bridge_cpp.read_text(encoding="utf-8")
cpp = once(cpp, '#include "gles2_hud_renderer.h"\n', '#include "gles2_hud_renderer.h"\n#include "gles2-sky-background.h"\n', "bridge include")
cpp = once(cpp, "    pavo::Gles2HudRenderer hud_renderer;\n", "    pavo::Gles2HudRenderer hud_renderer;\n    pavo::Gles2SkyBackground sky_background;\n", "bridge owner")
if "handle->sky_background.release();" not in cpp:
    cpp = once(cpp, "    delete handle;", "    handle->sky_background.release();\n    delete handle;", "bridge release")
if "handle->sky_background.abandon_context();" not in cpp:
    cpp = once(cpp, "    handle->initialized = false;", "    handle->sky_background.abandon_context();\n    handle->initialized = false;", "bridge context loss")
sky_api = r'''extern "C" int pavo_gles2_initialize_sky_background(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) { set_error(handle, "GLES2 sky requires initialized backend"); return 0; }
    if (!handle->sky_background.initialize()) { set_error(handle, handle->sky_background.last_error()); return 0; }
    handle->error.clear();
    return 1;
}
extern "C" int pavo_gles2_draw_sky_background(
    PavoGles2Handle* handle, const float inverse_view[16], float aspect,
    float tan_half_fov, const float fog_color[4], const float sky_color[3],
    const float sunrise[4], const float sunrise_fan[128], float sky_fog_end,
    float cloud_fog_end, int dark_disc) {
    if (!handle || !handle->initialized || !inverse_view || !fog_color || !sky_color || !sunrise || !sunrise_fan) {
        set_error(handle, "Invalid GLES2 sky frame"); return 0;
    }
    const auto* fan = reinterpret_cast<const float (*)[4]>(sunrise_fan);
    if (!handle->sky_background.draw(inverse_view, aspect, tan_half_fov, fog_color,
            sky_color, sunrise, fan, sky_fog_end, cloud_fog_end, dark_disc != 0)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

'''
cpp = once(cpp, 'extern "C" int pavo_gles2_draw_sections(\n', sky_api + 'extern "C" int pavo_gles2_draw_sections(\n', "bridge sky API")
bridge_cpp.write_text(cpp, encoding="utf-8")

build = build_rs.read_text(encoding="utf-8")
build = once(build, '        "gles2_terrain_renderer.cpp",\n', '        "gles2_terrain_renderer.cpp",\n        "gles2-sky-background.h",\n        "gles2-sky-background.cpp",\n', "Cargo rerun list")
build = once(build, '        .file(native.join("gles2_terrain_renderer.cpp"))\n', '        .file(native.join("gles2_terrain_renderer.cpp"))\n        .file(native.join("gles2-sky-background.cpp"))\n', "Cargo C++ source")
build_rs.write_text(build, encoding="utf-8")

rs = native_rs.read_text(encoding="utf-8")
rs = once(rs, '    fn pavo_gles2_draw_sections(\n', '''    fn pavo_gles2_initialize_sky_background(handle: *mut c_void) -> i32;
    fn pavo_gles2_draw_sky_background(
        handle: *mut c_void, inverse_view: *const f32, aspect: f32, tan_half_fov: f32,
        fog_color: *const f32, sky_color: *const f32, sunrise: *const f32,
        sunrise_fan: *const f32, sky_fog_end: f32, cloud_fog_end: f32, dark_disc: i32,
    ) -> i32;
    fn pavo_gles2_draw_sections(
''', "Rust FFI")
rs = once(rs, '    pub(crate) fn draw_sections(\n', '''    pub(crate) fn ensure_sky_initialized(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_sky_background(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
    pub(crate) fn draw_sky_background(
        &mut self, inverse_view: &[f32; 16], aspect: f32, tan_half_fov: f32,
        fog_color: &[f32; 4], sky_color: &[f32; 3], sunrise: &[f32; 4],
        fan: &[[f32; 4]; 32], sky_fog_end: f32, cloud_fog_end: f32, dark_disc: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_sky_background(handle, inverse_view.as_ptr(), aspect,
            tan_half_fov, fog_color.as_ptr(), sky_color.as_ptr(), sunrise.as_ptr(),
            fan.as_ptr().cast(), sky_fog_end, cloud_fog_end, i32::from(dark_disc)) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
    pub(crate) fn draw_sections(
''', "Rust sky methods")
native_rs.write_text(rs, encoding="utf-8")

rt = runtime.read_text(encoding="utf-8")
# The background and sunrise pass supports daytime Overworld frames. The
# generated Runtime skips sky/celestial passes when sky_blocked and submits the
# dark-disc pass after the stars pass, matching the upstream order.
if rt.count("let frame_underwater =") == 0:
    rt = once(rt, '        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n',
              '        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;\n        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n', "underwater visibility flag")
elif rt.count("let frame_underwater =") != 1:
    raise SystemExit("underwater visibility flag: expected one decoder, found duplicates")

sky_visibility = (
    "        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;\n",
    "        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;\n",
)
visibility_counts = tuple(rt.count(line) for line in sky_visibility)
if visibility_counts == (0, 0):
    end_sky = '        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n'
    rt = once(rt, end_sky, "".join(sky_visibility) + end_sky, "sky visibility flags")
elif visibility_counts != (1, 1):
    raise SystemExit(f"sky visibility flags: expected one decoder each, found {visibility_counts}")
dark_disc = "        let frame_dark_disc = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(28)?, 28)?;\n"
if rt.count(dark_disc) == 0:
    rt = once(rt, '        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n',
              dark_disc + '        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n', "dark-disc flag")
elif rt.count(dark_disc) != 1:
    raise SystemExit("dark-disc flag: expected one decoder, found duplicates")
rt = once(rt, "let frame_clear = if frame_end_sky && !frame_sky_blocked",
          "let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked",
          "underwater End clear")
rt = once(rt, "        if frame_end_sky && !frame_sky_blocked {",
          "        if frame_end_sky && !frame_underwater && !frame_sky_blocked {",
          "underwater End sky visibility")
rt = once(rt, "        if !frame_sky_blocked && !frame_celestial.is_empty() {",
          "        if !frame_underwater && !frame_sky_blocked && !frame_celestial.is_empty() {",
          "underwater celestial visibility")
rt = once(rt, '        let frame_fog_data = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;\n',
          '        let frame_fog_data = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;\n        let sky_fog_end = frame_fog_data.map_or(frame_distance.min(512.0), |fog| fog.sky_end);\n        let cloud_fog_end = frame_fog_data.map_or(2048.0, |fog| fog.cloud_end);\n', "sky fog ends")
pre_draw = """        let native_fog_color = resolved_frame_fog.color;
        let draw_vanilla_sky = frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky;
        let draw_dark_disc = frame_dark_disc;
        let sky_inverse_view = frame_view.view.inverse().to_cols_array();
        let sky_sun_angle = frame_sky.sun_angle.to_radians();
        let sky_sun = glam::Vec3::new(0.0, sky_sun_angle.cos(), -sky_sun_angle.sin());
        let sky_sunrise_fan = gles2_sunrise_fan_normals(frame_sky.sunrise_color[3], sky_sun);
        if draw_vanilla_sky || draw_dark_disc {
            if !sky_inverse_view.iter().all(|v| v.is_finite())
                || !sky_sunrise_fan.iter().flatten().all(|v| v.is_finite())
                || !native_fog_color.iter().all(|v| v.is_finite())
                || !frame_sky.sky_color.iter().all(|v| v.is_finite())
                || !frame_sky.sunrise_color.iter().all(|v| v.is_finite())
                || !sky_fog_end.is_finite() || sky_fog_end < 0.0
                || !cloud_fog_end.is_finite() || cloud_fog_end < 0.0
            { return Err("Vanilla GLES2 sky inputs are invalid".to_owned()); }
            self.renderer.ensure_sky_initialized()?;
        }
"""
rt = once(rt, '        let native_fog_color = resolved_frame_fog.color;\n', pre_draw, "sky pre-clear validation")
sky_draw = """        if draw_vanilla_sky {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov,
                &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color,
                &sky_sunrise_fan, sky_fog_end, cloud_fog_end, false)?;
        }
"""
if sky_draw not in rt:
    rt = once(
        rt,
        '        let framebuffer_size = self.begin_frame(generation, frame_clear)?;\n',
        '        let framebuffer_size = self.begin_frame(generation, frame_clear)?;\n' + sky_draw,
        "sky post-clear draw",
    )
elif rt.count(sky_draw) != 1:
    raise SystemExit("sky post-clear draw is duplicated")
dark_disc_gate = '        } else if frame.dark_disc {\n            Some("the dark disc")\n'
if dark_disc_gate in rt:
    if rt.count(dark_disc_gate) != 1:
        raise SystemExit("dark-disc preflight gate is duplicated")
    rt = rt.replace(dark_disc_gate, "", 1)
elif 'Some("the dark disc")' in rt:
    raise SystemExit("dark-disc preflight gate changed; refusing to remove an unknown branch")
dark_disc_draw = """        // Horizon draws the dark disc after celestial bodies and night stars.
        if draw_dark_disc {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov,
                &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color,
                &sky_sunrise_fan, sky_fog_end, cloud_fog_end, true)?;
        }
"""
dark_disc_anchor = '        // Match Horizon\'s entity ordering around the opaque and translucent terrain passes.\n'
rt = once(rt, dark_disc_anchor, dark_disc_anchor + dark_disc_draw, "ordered dark-disc draw")
runtime.write_text(rt, encoding="utf-8")

print("Installed GLES2 sky background and ordered dark-disc pass; unsupported sky variants remain fail-closed.")
