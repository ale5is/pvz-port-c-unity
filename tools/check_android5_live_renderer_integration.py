#!/usr/bin/env python3
"""Fail closed until native GLES2 owns and draws real Horizon frames."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_live_renderer_integration.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: required source is missing: {relative}")
    return path.read_text(encoding="utf-8")

game = read("crates/horizon-client/src/game.rs")
launcher = read("crates/horizon-client/src/android/launcher.rs")
launcher_pages = read("crates/horizon-client/src/android/launcher_pages.rs")
android_main = read("crates/horizon-client/src/android_main.rs")
frame = read("crates/horizon-client-render/src/frame.rs")
egl = read("crates/horizon-client/src/android/gles2_egl.rs")
blockers = []
native_build = read("patches/horizon-078/gles2-native-build.py")

if "hud_ready: bool" not in native_build or "if !self.initialized && !self.hud_ready" not in native_build:
    blockers.append("Native GLES2 runtime cannot present HUD-only launcher frames before terrain assets load")
if "self.hud_ready = true" not in native_build:
    blockers.append("Native GLES2 HUD submission does not unlock EGL presentation")
if "self.hud_ready = false;\n        // EGL back buffers are undefined" not in native_build:
    blockers.append("Native GLES2 HUD draw does not invalidate the previous frame before rendering")
if "self.egl.begin_frame([0.0, 0.0, 0.0, 1.0])" not in native_build:
    blockers.append("HUD-only EGL presentation does not clear undefined swapchain contents before drawing")
if "GLES2 context changed before presentation; redraw the HUD on the restored context" not in native_build:
    blockers.append("HUD-only EGL presentation can swap a frame invalidated by context recovery")
if "renderer: Option<Renderer>" in game:
    blockers.append("Game still owns a concrete wgpu Renderer")
if "renderer: Option<Renderer>" in launcher and "gles2: Option<super::gles2_egl::Runtime>" not in launcher:
    blockers.append("Launcher has no native GLES2 renderer alongside its WGPU fallback")
if "game::loading_renderer(" in launcher:
    if "if self.catalog.config.renderer == crate::catalog::RendererMode::OpenGl" not in launcher or "super::gles2_egl::Runtime::new(&window)" not in launcher:
        blockers.append("Launcher OpenGL selection does not initialize native EGL/GLES2")
if "renderer.resume(generation, window)" not in launcher or "renderer.suspend(generation)" not in launcher:
    blockers.append("Launcher does not preserve native EGL ownership across Android suspend/resume")
if "pub(crate) mod gles2_egl;" not in android_main:
    blockers.append("Android entry does not expose the native EGL runtime")
if "pub(crate) struct Runtime" not in egl or "pub(crate) fn new(window: &Window)" not in egl:
    blockers.append("Native EGL Runtime is not available to the Android renderer owner")
if "renderer.render(&frame)" in game or "RenderBackend::render_frame(renderer, &frame)" in game:
    blockers.append("Game frame submission still dispatches to the wgpu-only renderer")
# A bare substring also matches comments and method definitions. Require
# member-call syntax so a declaration or TODO cannot satisfy the live-path gate.
game_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", game, flags=re.S)
launcher_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", launcher, flags=re.S)
launcher_pages_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", launcher_pages, flags=re.S)
if not re.search(r"\.\s*draw_sections\s*\(", game_code):
    blockers.append("No Game call site submits streamed terrain to GLES2")
if not re.search(r"\.\s*draw_hud\s*\(", game_code):
    blockers.append("No Game call site submits the live HUD to GLES2")
if not re.search(r"\.\s*draw_pages\s*\(", launcher_pages_code):
    blockers.append("Launcher page builder does not submit HUD through the selected backend")
if "r.present(generation)" not in launcher_pages_code:
    blockers.append("Launcher GLES2 HUD submission does not present the EGL frame")
if "fn launcher_framebuffer_size(&self) -> [u32; 2]" not in launcher_pages_code:
    blockers.append("Launcher touch and activation paths lack backend-neutral framebuffer dimensions")
if "let (Some(r), Some(gui)) = (&self.renderer, &self.gui)" in launcher_pages_code:
    blockers.append("Launcher activation still requires a WGPU renderer and blocks GLES2 input")
if "let [rw, rh] = self.launcher_framebuffer_size();" not in launcher_pages_code or "let [width, height] = self.launcher_framebuffer_size();" not in launcher_pages_code:
    blockers.append("Launcher touch editor or activation still reads WGPU-only framebuffer dimensions")
required_passes = ("sky", "fog", "entities", "weather", "dynamic_lights", "clouds", "lightning", "hand", "outline", "post_effects", "hud")
missing = [name for name in required_passes if name not in frame]
if missing:
    blockers.append("Pinned Frame contract lacks expected pass inputs: " + ", ".join(missing))
for marker in ("pub(crate) fn draw_sections(", "pub(crate) fn draw_hud(", "pub(crate) fn present("):
    if marker not in egl:
        blockers.append("Native GLES2 runtime is missing " + marker)

# Game is not the only owner in the loading-to-world transition. The
# Android Loading state still creates and draws a concrete wgpu renderer, then
# transfers it to Game::renderer in finish(). Keep this explicit boundary in
# the gate so adding a few GLES2 calls to Game cannot accidentally make the
# diagnostic build appear playable while Loading still owns the surface.
loading_start = game_code.find("struct Loading {")
loading_impl = game_code.find("impl Loading", loading_start)
if loading_start < 0 or loading_impl < 0:
    blockers.append("Cannot isolate Android Loading renderer ownership")
else:
    loading_decl = game_code[loading_start:loading_impl]
    if re.search(r"\\brenderer\\s*:\\s*Option<Renderer>", loading_decl):
        blockers.append("Android Loading still owns a concrete WGPU Renderer")
    if "gles2" not in loading_decl.lower():
        blockers.append("Android Loading has no native GLES2 runtime owner")

prepare_start = game_code.find("fn prepare_renderer(&mut self)")
prepare_end = game_code.find("fn resumed(", prepare_start)
if prepare_start < 0 or prepare_end < 0:
    blockers.append("Cannot isolate Loading::prepare_renderer")
else:
    prepare_code = game_code[prepare_start:prepare_end]
    if "Android 5 native GLES2 renderer is not connected to Loading/Game yet" in prepare_code:
        blockers.append("Loading::prepare_renderer deliberately rejects native GLES2 world startup")
    if "Renderer::new_with_context(" in prepare_code:
        blockers.append("Loading::prepare_renderer still constructs the replacement renderer through WGPU")

finish_start = game_code.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game_code.find("/// The application:", finish_start)
if finish_start < 0 or finish_end < 0:
    blockers.append("Cannot isolate Loading::finish handoff")
else:
    finish_code = game_code[finish_start:finish_end]
    if "game.renderer = Some(renderer);" in finish_code:
        blockers.append("Loading::finish transfers a WGPU renderer into Game instead of a native GLES2 backend")
    if "game.gles2" not in finish_code:
        blockers.append("Loading::finish does not transfer a native GLES2 runtime into Game")

if blockers:
    print("BLOCKED: Android 5 GLES2 is not yet a playable Horizon renderer.")
    for item in blockers:
        print(" - " + item)
    print("No compilation or APK packaging is permitted until every blocker is resolved.")
    raise SystemExit(2)
print("PASS: static live-renderer integration gate.")
print("NOTE: actual Android 5.1/Mali-450 gameplay validation is still required.")
