#!/usr/bin/env python3
"""Wire the native GLES2 cube-map panorama through Loading and Game Frame.title."""
from __future__ import annotations
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
native = root / "crates/horizon-android/gles2-native"
header = native / "horizon_gles2_bridge.h"
bridge = native / "horizon_gles2_bridge.cpp"
native_rs = root / "crates/horizon-android/gles2_native.rs"
build_rs = root / "crates/horizon-android/build.rs"
runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
game = root / "crates/horizon-client/src/game.rs"
if not all(path.is_file() for path in (header, bridge, native_rs, build_rs, runtime, game)):
    raise SystemExit("Run GLES2 native build, sky-background and Loading patchers before title-panorama integration")


def once(text: str, old: str, new: str, label: str) -> str:
    installed = text.count(new)
    if installed == 1:
        return text
    if installed > 1:
        raise SystemExit(f"{label}: duplicate installed block ({installed})")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one pristine/installed anchor, found {count}")
    return text.replace(old, new, 1)


def in_method(source: str, signature: str, next_signature: str, transform, label: str) -> str:
    start = source.find(signature)
    end = source.find(next_signature, start + len(signature)) if start >= 0 else -1
    if start < 0 or end < 0:
        raise SystemExit(f"{label}: could not isolate method")
    method = transform(source[start:end])
    return source[:start] + method + source[end:]

# C ABI: one owner handle, six contiguous RGBA cube faces, one column-major matrix.
h = header.read_text(encoding="utf-8")
panorama_declarations = """int pavo_gles2_initialize_title_panorama(PavoGles2Handle* handle);
int pavo_gles2_set_title_panorama(PavoGles2Handle* handle, std::uint32_t size,
    const std::uint8_t* rgba, std::size_t length);
int pavo_gles2_draw_title_panorama(PavoGles2Handle* handle, const float view_proj[16]);
"""
h = once(h, "int pavo_gles2_draw_sections(\n", panorama_declarations + "int pavo_gles2_draw_sections(\n", "title panorama C ABI declarations")
header.write_text(h, encoding="utf-8")

cpp = bridge.read_text(encoding="utf-8")
panorama_api = r'''extern "C" int pavo_gles2_initialize_title_panorama(PavoGles2Handle* handle) {
    if (!handle) { set_error(handle, "Invalid GLES2 title panorama handle"); return 0; }
    if (!handle->sky_background.initialize_title_panorama()) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_title_panorama(
    PavoGles2Handle* handle, std::uint32_t size, const std::uint8_t* rgba, std::size_t length) {
    if (!handle || !rgba || size == 0) {
        set_error(handle, "Invalid GLES2 title panorama upload input"); return 0;
    }
    if (!handle->sky_background.set_title_panorama(size, rgba, length)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_title_panorama(PavoGles2Handle* handle, const float view_proj[16]) {
    if (!handle || !view_proj) {
        set_error(handle, "Invalid GLES2 title panorama draw input"); return 0;
    }
    if (!handle->sky_background.draw_title_panorama(view_proj)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

'''
cpp = once(cpp, 'extern "C" int pavo_gles2_draw_sections(\n', panorama_api + 'extern "C" int pavo_gles2_draw_sections(\n', "title panorama C++ bridge")
bridge.write_text(cpp, encoding="utf-8")

rs = native_rs.read_text(encoding="utf-8")
ffi = """    fn pavo_gles2_initialize_title_panorama(handle: *mut c_void) -> i32;
    fn pavo_gles2_set_title_panorama(
        handle: *mut c_void, size: u32, rgba: *const u8, length: usize,
    ) -> i32;
    fn pavo_gles2_draw_title_panorama(handle: *mut c_void, view_proj: *const f32) -> i32;
"""
rs = once(rs, "    fn pavo_gles2_draw_sections(\n", ffi + "    fn pavo_gles2_draw_sections(\n", "title panorama Rust FFI")
methods = """    pub(crate) fn ensure_title_panorama_initialized(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_title_panorama(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_title_panorama(&mut self, size: u32, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_set_title_panorama(handle, size, rgba.as_ptr(), rgba.len())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_title_panorama(&mut self, view_proj: &[f32; 16]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_title_panorama(handle, view_proj.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

"""
rs = once(rs, "    pub(crate) fn draw_sections(\n", methods + "    pub(crate) fn draw_sections(\n", "title panorama Backend methods")
native_rs.write_text(rs, encoding="utf-8")

# Runtime owns the CPU faces (shared with UiResources) and remembers which EGL
# context contains their cube texture. The CPU copy survives suspend/context loss.
rt = runtime.read_text(encoding="utf-8")
# Option is the sentinel: EGL generation zero is valid in some host fixtures.
if "title_panorama_context_generation: u64" in rt:
    rt = rt.replace("title_panorama_context_generation: u64", "title_panorama_context_generation: Option<u64>", 1)
if "title_panorama_context_generation: 0" in rt:
    rt = rt.replace("title_panorama_context_generation: 0", "title_panorama_context_generation: None", 1)
rt = rt.replace("self.title_panorama_context_generation = 0;", "self.title_panorama_context_generation = None;")
rt = rt.replace("self.title_panorama_context_generation == self.context_generation", "self.title_panorama_context_generation == Some(self.context_generation)")
rt = rt.replace("self.title_panorama_context_generation = self.context_generation;", "self.title_panorama_context_generation = Some(self.context_generation);")
rt = rt.replace("self.title_panorama_context_generation = generation;", "self.title_panorama_context_generation = Some(generation);")
rt = once(rt, "    hud_ready: bool,\n", "    hud_ready: bool,\n    title_panorama: Option<Arc<horizon_client::gfx::panorama::Faces>>,\n    title_panorama_context_generation: Option<u64>,\n", "Runtime panorama recovery fields")
runtime_panorama_init = "title_panorama: None, title_panorama_context_generation: None,"
if runtime_panorama_init not in rt:
    anchors = (
        "surface_attached: true, initialized: false, hud_ready: false,\n",
        "surface_attached: true, initialized: false, lightmap_valid: false, hud_ready: false,\n",
    )
    matches = [anchor for anchor in anchors if rt.count(anchor) == 1]
    if len(matches) != 1:
        raise SystemExit("Runtime panorama initialization: expected one known constructor anchor")
    anchor = matches[0]
    rt = rt.replace(anchor, anchor + "            " + runtime_panorama_init + "\n", 1)
elif rt.count(runtime_panorama_init) != 1:
    raise SystemExit("Runtime panorama initialization is duplicated")

projection_helper = """fn title_panorama_view_proj(width: u32, height: u32, yaw: f32, pitch: f32) -> Result<[f32; 16], String> {
    if width == 0 || height == 0 || !yaw.is_finite() || !pitch.is_finite() {
        return Err("Invalid GLES2 title panorama viewport or rotation".to_owned());
    }
    let aspect = width as f32 / height as f32;
    let matrix = glam::Mat4::perspective_rh(85.0f32.to_radians(), aspect, 0.05, 10.0)
        * glam::Mat4::from_rotation_x(std::f32::consts::PI)
        * glam::Mat4::from_rotation_x(pitch.to_radians())
        * glam::Mat4::from_rotation_y(yaw.to_radians());
    let columns = matrix.to_cols_array();
    if !columns.iter().all(|value| value.is_finite()) {
        return Err("GLES2 title panorama projection contains non-finite values".to_owned());
    }
    Ok(columns)
}

"""
rt = once(rt, "impl Runtime {\n    pub(crate) fn new(window: &Window) -> Result<Self, String> {", projection_helper + "impl Runtime {\n    pub(crate) fn new(window: &Window) -> Result<Self, String> {", "vanilla title panorama projection")

panorama_methods = """    /// Retain and upload the exact six-face menu cube on the EGL owner thread.
    pub(crate) fn set_title_panorama(
        &mut self,
        faces: Arc<horizon_client::gfx::panorama::Faces>,
    ) -> Result<(), String> {
        let side = usize::try_from(faces.size)
            .map_err(|_| "Title panorama face size exceeds usize".to_owned())?;
        let expected = side.checked_mul(side).and_then(|pixels| pixels.checked_mul(24))
            .ok_or_else(|| "Title panorama six-face RGBA byte count overflow".to_owned())?;
        if side == 0 || side > 256 || faces.pixels.len() != expected {
            return Err("Android GLES2 title panorama must contain six equal RGBA faces no larger than 256×256".to_owned());
        }
        self.ensure_context_current()?;
        self.title_panorama = Some(faces);
        self.title_panorama_context_generation = None;
        self.ensure_title_panorama_current()
    }

    /// Upload retained CPU faces once per EGL context generation.
    fn ensure_title_panorama_current(&mut self) -> Result<(), String> {
        self.ensure_context_current()?;
        let Some(faces) = self.title_panorama.as_ref() else {
            return Err("GLES2 title Frame requested before the six panorama faces were installed".to_owned());
        };
        if self.title_panorama_context_generation == Some(self.context_generation) {
            return Ok(());
        }
        self.renderer.ensure_title_panorama_initialized()?;
        self.renderer.set_title_panorama(faces.size, &faces.pixels)?;
        self.title_panorama_context_generation = Some(self.context_generation);
        Ok(())
    }

"""
rt = once(rt, "    pub(crate) fn window_generation(&self) -> WindowGeneration {\n", panorama_methods + "    pub(crate) fn window_generation(&self) -> WindowGeneration {\n", "Runtime title panorama methods")

# EGL recovery: replay panorama after a fresh Backend exists and before committing
# the new context generation. Never keep a stale GL texture name as ready.
recovery_anchor = """        // Commit the new generation only after every cached GPU resource has
        // been restored. On failure, the next frame must retry recovery.
        self.context_generation = generation;
"""
recovery_new = """        if let Some(faces) = self.title_panorama.as_ref() {
            let restored = self.renderer.ensure_title_panorama_initialized()
                .and_then(|()| self.renderer.set_title_panorama(faces.size, &faces.pixels));
            if let Err(error) = restored {
                self.renderer.abandon();
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                self.initialized = false;
                self.title_panorama_context_generation = None;
                return Err(error);
            }
            self.title_panorama_context_generation = Some(generation);
        } else {
            self.title_panorama_context_generation = None;
        }
        // Commit the generation only after every cached GPU resource, including
        // the title cube map, has been restored in the new context.
        self.context_generation = generation;
"""
if "let restored = self.renderer.ensure_title_panorama_initialized()" in rt:
    if rt.count("let restored = self.renderer.ensure_title_panorama_initialized()") != 1:
        raise SystemExit("EGL title panorama recovery: duplicate installed block")
else:
    rt = once(rt, recovery_anchor, recovery_new, "EGL title panorama recovery")

# Loading title: optional panorama over the black clear, then the loading HUD.
# Keep the vanilla scroll rotation and fixed 10-degree pitch from loading_frame.
rt = once(rt,
    "        self.draw_pages_at(generation, batch, atlas, framebuffer_size, tick as u64)\n",
    "        self.draw_pages_at(generation, batch, atlas, framebuffer_size, tick as u64, 0.0, 10.0)\n",
    "Launcher GLES2 panorama defaults")

def patch_loading_draw(method: str) -> str:
    method = once(method,
        "        tick: u64,\n    ) -> Result<(), String> {",
        "        tick: u64,\n        panorama_yaw: f32,\n        panorama_pitch: f32,\n    ) -> Result<(), String> {",
        "Loading panorama rotation arguments")
    method = once(method, "        self.ensure_context_current()?;\n        self.frame_context_generation = self.context_generation;\n", "        self.ensure_context_current()?;\n        if self.title_panorama.is_some() { self.ensure_title_panorama_current()?; }\n        self.frame_context_generation = self.context_generation;\n", "Loading panorama preflight")
    method = once(method, "        let framebuffer_size = self.egl.resize()?;\n", "        let framebuffer_size = self.egl.resize()?;\n        if self.title_panorama.is_some() {\n            let view_proj = title_panorama_view_proj(framebuffer_size[0], framebuffer_size[1], panorama_yaw, panorama_pitch)?;\n            self.renderer.draw_title_panorama(&view_proj)?;\n        }\n", "Loading panorama draw")
    legacy_static_draw = """        if self.title_panorama.is_some() {
            let view_proj = title_panorama_view_proj(framebuffer_size[0], framebuffer_size[1], 0.0, 10.0)?;
            self.renderer.draw_title_panorama(&view_proj)?;
        }
"""
    if method.count(legacy_static_draw) > 1:
        raise SystemExit("Loading title panorama contains duplicate legacy static draws")
    method = method.replace(legacy_static_draw, "", 1)
    return method
rt = in_method(rt, "    pub(crate) fn draw_pages_at(\n", "    pub(crate) fn present(", patch_loading_draw, "Loading panorama draw path")

# Game title: preflight resource/matrix before clear, then draw panorama before
# any world pass and the HUD. All non-title Frame families keep their existing order.
def patch_game_frame(method: str) -> str:
    method = once(method, '        let unsupported = if frame.title {\n            Some("title panorama frames")\n        } else if !frame.hud.inline_profiles.is_empty() {\n', '        let unsupported = if !frame.hud.inline_profiles.is_empty() {\n', "Frame.title fail-closed gate")
    method = once(method, "        let drawable_size = self.egl.resize()?;\n", "        let drawable_size = self.egl.resize()?;\n        let title_view_proj = if frame.title {\n            self.ensure_title_panorama_current()?;\n            Some(title_panorama_view_proj(drawable_size[0], drawable_size[1], frame.yaw, frame.pitch)?)\n        } else { None };\n", "Game title panorama pre-clear validation")
    panorama_draw = """        if let Some(view_proj) = title_view_proj.as_ref() {
            self.renderer.draw_title_panorama(view_proj)?;
        }
"""
    sky_draw = """        if draw_vanilla_sky {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov,
                &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color,
                &sky_sunrise_fan, sky_fog_end, cloud_fog_end, false)?;
        }
"""
    if panorama_draw not in method:
        if method.count(sky_draw) == 1:
            method = method.replace(sky_draw, sky_draw + panorama_draw, 1)
        else:
            method = once(
                method,
                "        let framebuffer_size = self.begin_frame(generation, frame_clear)?;\n",
                "        let framebuffer_size = self.begin_frame(generation, frame_clear)?;\n" + panorama_draw,
                "Game title panorama draw",
            )
    elif method.count(panorama_draw) != 1:
        raise SystemExit("Game title panorama draw is duplicated")
    return method
rt = in_method(rt, "    pub(crate) fn render_terrain_and_hud(\n", "    pub(crate) fn update_lightmap(", patch_game_frame, "Game Frame.title panorama path")
runtime.write_text(rt, encoding="utf-8")

# The Loading owner receives the real menu bundle on its EGL thread. Retain the
# Arc rather than copying 1.5 MiB of Android-reduced face pixels into a second Vec.
gs = game.read_text(encoding="utf-8")
def patch_set_ui(method: str) -> str:
    anchor = """        if let Some(renderer) = &mut self.gles2 {
            let generation = renderer.window_generation();
            if let Err(error) = renderer.invalidate_hud(generation) {
"""
    replacement = """        if let Some(renderer) = &mut self.gles2 {
            if let Err(error) = renderer.set_title_panorama(bundle.panorama.clone()) {
                self.error = Some(Box::new(std::io::Error::other(
                    format!("Could not install the GLES2 title panorama: {error}"),
                )));
                return;
            }
            let generation = renderer.window_generation();
            if let Err(error) = renderer.invalidate_hud(generation) {
"""
    return once(method, anchor, replacement, "Loading::set_ui panorama upload")
gs = in_method(gs, "    fn set_ui(&mut self, mut gui: UiResources, root: PathBuf)", "    fn about_to_wait(", patch_set_ui, "Loading::set_ui panorama upload")

def patch_loading_panorama_rotation(method: str) -> str:
    pristine = """            let animation_tick = (self.started.elapsed().as_millis() / 50) as u64;
            if let Err(error) = renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)
"""
    previous = """            let animation_tick = (self.started.elapsed().as_millis() / 50) as u64;
            let panorama_yaw = self.panorama_rotation.update(
                self.started.elapsed().as_secs_f32(),
                self.settings.file.double("panoramaScrollSpeed") as f32,
            );
            if let Err(error) = renderer.draw_pages_at(
                generation, &batch, atlas, size, animation_tick, panorama_yaw, 10.0,
            )
"""
    current = """            let animation_tick = (self.started.elapsed().as_millis() / 50) as u64;
            let panorama_yaw = frame.yaw;
            if let Err(error) = renderer.draw_pages_at(
                generation, &batch, atlas, size, animation_tick, panorama_yaw, 10.0,
            )
"""
    if method.count(current) == 1:
        return method
    if method.count(previous) == 1:
        return method.replace(previous, current, 1)
    if method.count(pristine) == 1:
        return method.replace(pristine, current, 1)
    raise SystemExit("Loading vanilla panorama scroll: expected one pristine, previous or installed anchor")
gs = in_method(gs, "    fn draw(&mut self)", "    fn finish(&mut self, loaded: Loaded)", patch_loading_panorama_rotation, "Loading panorama rotation")
gs = in_method(gs, "    fn draw(&mut self)", "    fn finish(&mut self, loaded: Loaded)", patch_loading_panorama_rotation, "Loading panorama rotation")
game.write_text(gs, encoding="utf-8")

print("Installed the six-face GLES2 title panorama across FFI, EGL recovery, Loading and Frame.title.")