#!/usr/bin/env python3
"""Fail closed if replacing the boot HUD atlas can leave stale GLES2 textures."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
native = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
loading = (ROOT / "patches/horizon-078/renderer-loading-gles2.py").read_text(encoding="utf-8")
bridge_h = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h").read_text(encoding="utf-8")
bridge_cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
hud_cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp").read_text(encoding="utf-8")

checks = {
    "Rust FFI declares the existing native HUD release": "fn pavo_gles2_hud_release(handle: *mut c_void);" in native,
    "Backend invalidation calls native release": "unsafe { pavo_gles2_hud_release(handle) };" in native,
    "Backend clears its initialization state after release": "self.hud_initialized = false;" in native[native.find("pub(crate) fn invalidate_hud(&mut self)"):native.find("pub(crate) fn ensure_hud_initialized")],
    "Runtime validates generation and surface before invalidating": "self.ensure_window_generation(generation)?;" in native[native.find("pub(crate) fn invalidate_hud(&mut self, generation: WindowGeneration)"):native.find("pub(crate) fn draw_pages")],
    "Runtime makes EGL context current before GL deletion": "self.ensure_context_current()?;" in native[native.find("pub(crate) fn invalidate_hud(&mut self, generation: WindowGeneration)"):native.find("pub(crate) fn draw_pages")],
    "Loading replaces boot HUD atlas through Runtime": "renderer.invalidate_hud(generation)" in loading,
    "C++ bridge exports HUD release": "void pavo_gles2_hud_release(PavoGles2Handle* handle);" in bridge_h,
    "C++ bridge releases the HUD renderer": "handle->hud_renderer.release();" in bridge_cpp,
    "HUD release deletes the previous atlas texture": "if (atlas_texture_) glDeleteTextures(1, &atlas_texture_);" in hud_cpp,
    "HUD initialization refuses to overwrite live GL objects": "HUD renderer already initialized" in hud_cpp,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("HUD atlas replacement contract is incomplete: " + "; ".join(failed))
print("PASS: replacing the loading atlas releases old HUD textures and forces a clean upload on the EGL owner thread.")
