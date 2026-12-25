#!/usr/bin/env python3
"""Install the vanilla Frame v1 night-stars pass in the GLES2 Runtime."""
import argparse
from pathlib import Path
import shutil

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
repo = Path(__file__).resolve().parents[2]
native = root / "crates/horizon-android/gles2-native"
runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
native_rs = root / "crates/horizon-android/gles2_native.rs"
build_rs = root / "crates/horizon-android/build.rs"
gfx_rs = root / "crates/horizon-client-render/src/gfx.rs"
bridge_h = native / "horizon_gles2_bridge.h"
bridge_cpp = native / "horizon_gles2_bridge.cpp"
required = (native, runtime, native_rs, build_rs, gfx_rs, bridge_h, bridge_cpp)
if not all(path.exists() for path in required):
    raise SystemExit("Run gles2-native-build.py and gles2-sky-background.py before gles2-stars.py")


def once(source, old, new, label):
    if new in source:
        if source.count(new) != 1:
            raise SystemExit(f"{label}: duplicate installed block")
        return source
    if source.count(old) != 1:
        raise SystemExit(f"{label}: expected one insertion anchor, found {source.count(old)}")
    return source.replace(old, new, 1)


cpp_source = repo / "tools/gles2-hud-prototype/app/src/main/cpp"
for name in ("gles2-stars-renderer.h", "gles2-stars-renderer.cpp"):
    source = cpp_source / name
    target = native / name
    if target.exists() and target.read_bytes() != source.read_bytes():
        target.write_bytes(source.read_bytes())
    elif not target.exists():
        shutil.copyfile(source, target)

# The existing stars.rs generator is the pinned vanilla LegacyRandom mesh.
# Export that exact CPU geometry without making the WGPU implementation public.
gfx = gfx_rs.read_text(encoding="utf-8")
gfx = once(gfx, "mod stars;\n", "mod stars;\n\n#[doc(hidden)]\npub fn gles2_star_triangles() -> Vec<[f32; 3]> {\n    stars::star_triangles()\n}\n", "Frame stars geometry export")
gfx_rs.write_text(gfx, encoding="utf-8")

h = bridge_h.read_text(encoding="utf-8")
h = once(h, "int pavo_gles2_draw_weather(PavoGles2Handle* handle, const float mvp[16],\n    const float fog_color[4], const float fog_range[4]);\n", "int pavo_gles2_draw_weather(PavoGles2Handle* handle, const float mvp[16],\n    const float fog_color[4], const float fog_range[4]);\nint pavo_gles2_prepare_stars(PavoGles2Handle* handle, const float* xyz, std::size_t vertex_count);\nint pavo_gles2_draw_stars(PavoGles2Handle* handle, const float clip_from_sky[16], float brightness);\n", "bridge declarations")
bridge_h.write_text(h, encoding="utf-8")

cpp = bridge_cpp.read_text(encoding="utf-8")
cpp = once(cpp, '#include "gles2-sky-background.h"\n', '#include "gles2-sky-background.h"\n#include "gles2-stars-renderer.h"\n', "bridge include")
cpp = once(cpp, "    pavo::Gles2SkyBackground sky_background;\n", "    pavo::Gles2SkyBackground sky_background;\n    pavo::Gles2StarsRenderer stars_renderer;\n", "bridge owner")
if "handle->stars_renderer.release();" not in cpp:
    cpp = once(cpp, "    delete handle;", "    handle->stars_renderer.release();\n    delete handle;", "bridge release")
if "handle->stars_renderer.abandon_context();" not in cpp:
    cpp = once(cpp, "    handle->initialized = false;", "    handle->stars_renderer.abandon_context();\n    handle->initialized = false;", "bridge context loss")
stars_api = r'''extern "C" int pavo_gles2_prepare_stars(
    PavoGles2Handle* handle, const float* xyz, std::size_t vertex_count) {
    if (!handle || !handle->initialized) { set_error(handle, "GLES2 stars require initialized backend"); return 0; }
    if (!handle->stars_renderer.prepare(xyz, vertex_count)) {
        set_error(handle, handle->stars_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_stars(
    PavoGles2Handle* handle, const float clip_from_sky[16], float brightness) {
    if (!handle || !handle->initialized || !clip_from_sky) {
        set_error(handle, "Invalid GLES2 stars frame");
        return 0;
    }
    if (!handle->stars_renderer.draw(clip_from_sky, brightness)) {
        set_error(handle, handle->stars_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

'''
cpp = once(cpp, 'extern "C" int pavo_gles2_hud_initialize(\n', stars_api + 'extern "C" int pavo_gles2_hud_initialize(\n', "bridge stars API")
bridge_cpp.write_text(cpp, encoding="utf-8")

build = build_rs.read_text(encoding="utf-8")
build = once(build, '        "gles2_weather_renderer.cpp",\n', '        "gles2_weather_renderer.cpp",\n        "gles2-stars-renderer.h",\n        "gles2-stars-renderer.cpp",\n', "Cargo rerun list")
build = once(build, '        .file(native.join("gles2_weather_renderer.cpp"))\n', '        .file(native.join("gles2_weather_renderer.cpp"))\n        .file(native.join("gles2-stars-renderer.cpp"))\n', "Cargo C++ source")
build_rs.write_text(build, encoding="utf-8")

native_rs_text = native_rs.read_text(encoding="utf-8")
native_rs_text = once(native_rs_text, '    fn pavo_gles2_draw_weather(\n', '''    fn pavo_gles2_prepare_stars(handle: *mut c_void, xyz: *const f32, vertex_count: usize) -> i32;
    fn pavo_gles2_draw_stars(handle: *mut c_void, clip_from_sky: *const f32, brightness: f32) -> i32;
    fn pavo_gles2_draw_weather(
''', "Rust stars FFI")
native_rs_text = once(native_rs_text, "    /// Drop HUD GL objects when the loading atlas is replaced.", '''    pub(crate) fn prepare_stars(&mut self, vertices: &[[f32; 3]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_stars(handle, vertices.as_ptr().cast(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_stars(&mut self, matrix: &[f32; 16], brightness: f32) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_stars(handle, matrix.as_ptr(), brightness) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    /// Drop HUD GL objects when the loading atlas is replaced.''', "Rust stars methods")
# Add the decoder next to the other Frame v1 field decoders.
decoder_anchor = '''pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}
'''
decoder = decoder_anchor + '''
pub(crate) fn decode_frame_v1_stars(field: &NativeFrameFieldViewV1) -> Result<Option<([f32; 16], f32)>, String> {
    let bytes = frame_v1_field_bytes(field, 53, 68)?;
    match field.element_count {
        0 => Ok(None),
        1 => {
            let mut matrix = [0.0f32; 16];
            for (index, value) in matrix.iter_mut().enumerate() {
                let offset = index * 4;
                *value = f32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap());
                if !value.is_finite() {
                    return Err("Frame v1 stars matrix contains a non-finite value".to_owned());
                }
            }
            let brightness = f32::from_le_bytes(bytes[64..68].try_into().unwrap());
            if !brightness.is_finite() {
                return Err("Frame v1 stars brightness is non-finite".to_owned());
            }
            Ok(Some((matrix, brightness.clamp(0.0, 1.0))))
        }
        _ => Err("Frame v1 stars field must contain zero or one matrix/brightness record".to_owned()),
    }
}
'''
native_rs_text = once(native_rs_text, decoder_anchor, decoder, "Frame v1 stars decoder")
native_rs.write_text(native_rs_text, encoding="utf-8")

rt = runtime.read_text(encoding="utf-8")
rt = once(rt, "    weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>,\n", "    weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>,\n    /// Pinned vanilla star mesh retained on the CPU for EGL context recreation.\n    star_vertices: Vec<[f32; 3]>,\n", "Runtime star CPU cache")
if "star_vertices: horizon_client_render::gfx::gles2_star_triangles()," not in rt:
	star_init = "cached_assets: None, glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),\n            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),\n            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),\n            cloud_texture: (0, 0, Vec::new()),\n            end_sky_cache: None,\n"
	star_init_with_cache = "cached_assets: None, glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),\n            star_vertices: horizon_client_render::gfx::gles2_star_triangles(),\n            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),\n            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),\n            cloud_texture: (0, 0, Vec::new()),\n            end_sky_cache: None,\n"
	if star_init in rt:
		rt = once(rt, star_init, star_init_with_cache, "Runtime star mesh initialization")
	else:
		rt = once(rt, "cached_assets: None, entity_scratch: Vec::new(), glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),\n            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),\n            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),\n            cloud_texture: (0, 0, Vec::new()),\n            end_sky_cache: None,\n", "cached_assets: None, entity_scratch: Vec::new(), glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),\n            star_vertices: horizon_client_render::gfx::gles2_star_triangles(),\n            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),\n            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),\n            cloud_texture: (0, 0, Vec::new()),\n            end_sky_cache: None,\n", "Runtime star mesh initialization")
rt = once(rt, "        let frame_celestial = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)?;\n", "        let frame_celestial = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)?;\n        let decoded_stars = super::gles2_native::decode_frame_v1_stars(native_frame_fields.field(53)?)?;\n        let frame_stars = if let Some((rotation, brightness)) = decoded_stars {\n            let clip_from_sky = (glam::Mat4::from_cols_array(&native_mvp) * glam::Mat4::from_cols_array(&rotation)).to_cols_array();\n            if !clip_from_sky.iter().all(|value| value.is_finite()) {\n                return Err(\"Frame v1 stars projection produced a non-finite matrix\".to_owned());\n            }\n            Some((clip_from_sky, brightness))\n        } else { None };\n", "Frame v1 stars decode and view-projection composition")
sky_visibility = (
    "        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;\n",
    "        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;\n",
)
visibility_counts = tuple(rt.count(line) for line in sky_visibility)
if visibility_counts == (0, 0):
    end_sky = "        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;\n"
    rt = once(rt, end_sky, end_sky + "".join(sky_visibility), "Frame v1 sky visibility decoders")
elif visibility_counts != (1, 1):
    raise SystemExit(f"Frame v1 sky visibility decoders: expected one each, found {visibility_counts}")
rt = once(rt, "        self.renderer.prepare_weather(&self.weather_scratch)?;\n", "        self.renderer.prepare_weather(&self.weather_scratch)?;\n        if frame_stars.is_some() && frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky {\n            self.renderer.prepare_stars(&self.star_vertices)?;\n        }\n", "pre-clear stars VBO preparation")
dark_disc_anchor = "        // Horizon draws the dark disc after celestial bodies and night stars.\n"
stars_draw = """        if let Some((matrix, brightness)) = frame_stars {
            if frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky {
                self.renderer.draw_stars(&matrix, brightness)?;
            }
        }
"""
rt = once(rt, dark_disc_anchor, stars_draw + dark_disc_anchor, "stars draw before dark disc")
runtime.write_text(rt, encoding="utf-8")

print("Installed Frame v1 vanilla night-stars pass; it draws after celestial bodies and before the dark disc.")
