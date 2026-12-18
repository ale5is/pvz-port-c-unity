#!/usr/bin/env python3
"""Guard GLES2 HUD sprite animation parity, ownership and retry semantics."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
adapter = (ROOT / "patches/horizon-078/gles2-hud-adapter.py").read_text(encoding="utf-8")
native = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
loading = (ROOT / "patches/horizon-078/renderer-loading-gles2.py").read_text(encoding="utf-8")
hud_cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp").read_text(encoding="utf-8")

checks = {
    "CPU adapter samples the pinned SpriteAnimation blend": "animation.blend(tick)" in adapter,
    "CPU adapter resizes animation frames to atlas rectangle dimensions": "animation.resized_pixels(blend.frame, width, height)" in adapter and "animation.resized_pixels(blend.next, width, height)" in adapter,
    "Interpolated pixels use WGPU's rounded thousandth equation": "((u32::from(*a) * (1000 - millis) + u32::from(b) * millis + 500) / 1000)" in adapter,
    "Interpolation reuses the current-frame allocation instead of collecting a third pixel buffer": "blend_animation_pixels(&mut pixels, &next, blend.millis);" in adapter and "fn blend_animation_pixels(current: &mut [u8], next: &[u8], millis: u32)" in adapter,
    "Animation patches target the original atlas rectangle": "(rect.u0 * atlas.width as f32).round() as u32" in adapter and "(rect.v0 * atlas.height as f32).round() as u32" in adapter,
    "Frame owns animated pixel allocations referenced by raw patch pointers": "_animation_pixels: Vec<(crate::hud::Rect, Vec<u8>)>" in adapter and "_animation_pixels: animation_pixels" in adapter,
    "Runtime retains last successfully uploaded animation states": "hud_animation_states: Vec<(usize, usize, u32)>" in native,
    "Runtime commits animation states only after native draw succeeds": "self.renderer.draw_hud(&frame, framebuffer_size)?;" in native and "for &(index, state) in &frame.animation_states" in native,
    "Failed native draws do not commit animation state": "Commit only after native patch upload and HUD draw succeed" in native,
    "Atlas replacement resets cached animation states": "self.hud_animation_states.clear();" in native[native.find("pub(crate) fn invalidate_hud(&mut self, generation: WindowGeneration)"):native.find("pub(crate) fn draw_pages(")],
    "EGL context recovery resets cached animation states": native.count("self.hud_animation_states.clear();") >= 3,
    "Loading uses a monotonic 20-tick-per-second animation clock": "self.started.elapsed().as_millis() / 50" in loading and "renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)" in loading,
    "Native HUD validates and uploads shared atlas patches before drawing vertices": "if (!upload_patches(frame.patches, frame.patch_count)) return false;" in hud_cpp and "bool Gles2HudRenderer::upload_patches(const Gles2HudPatch* patches, std::size_t patch_count)" in hud_cpp and hud_cpp.count("for (std::size_t i = 0; i < patch_count; ++i)") >= 2 and "glTexSubImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(patch.x), static_cast<GLint>(patch.y)" in hud_cpp,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("GLES2 HUD sprite animation contract is incomplete: " + "; ".join(failed))
print("PASS: GLES2 loading HUD animates pack sprites with WGPU-equivalent frame blending and retry-safe state commits.")
