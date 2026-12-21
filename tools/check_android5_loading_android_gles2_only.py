#!/usr/bin/env python3
"""Verify Android Loading cannot construct or resume a WGPU renderer."""
from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_loading_android_gles2_only.py <horizon-source-root>")

source = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
loading_impl = source.find("impl Loading {")
start = source.find("    fn resumed(&mut self, event_loop: &ActiveEventLoop) {", loading_impl)
end = source.find("    fn window_event(", start)
if loading_impl < 0 or start < 0 or end < 0:
    raise SystemExit("Cannot isolate Loading::resumed")
resume = source[start:end]

early_guard = """        #[cfg(target_os = "android")]
        if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {
            self.error = Some(std::io::Error::other(
                "Android Loading refuses WGPU renderer owners and background renderer jobs; GLES2 Runtime must own the EGL event thread",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
if resume.count(early_guard) != 1:
    raise SystemExit("Android Loading must reject all WGPU renderer owners/jobs before surface resume")
job_resume = resume.find("if self.renderer_job_gl && self.renderer_job.is_some()")
wgpu_resume = resume.find("if let Some(renderer) = &mut self.renderer")
gles_resume = resume.find("if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window)")
if min(job_resume, wgpu_resume, gles_resume) < 0 or not gles_resume < resume.find(early_guard) < job_resume < wgpu_resume:
    raise SystemExit("Android WGPU-owner rejection must follow native EGL resume and precede every WGPU resume/job path")

api_selection = '#[cfg(target_os = "android")]\n        let use_gles2 = !offscreen && matches!('
if api_selection not in resume or "super::gles2_egl::Runtime::new(&window)" not in resume:
    raise SystemExit("Android OpenGL Loading must create EGL/GLES2 on the event thread")
unsupported_guard = """        #[cfg(target_os = "android")]
        if !use_gles2 {
            self.error = Some(std::io::Error::other(
                "Android 5 requires visible OpenGL/GLES2; offscreen and non-OpenGL renderer modes are unsupported",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
if resume.count(unsupported_guard) != 1:
    raise SystemExit("Android offscreen/non-OpenGL configurations must fail closed before renderer construction")
if resume.find(unsupported_guard) > resume.find("if use_gles2"):
    raise SystemExit("Android unsupported-mode guard must precede EGL selection")
desktop_fallback = '#[cfg(not(target_os = "android"))]\n        if !use_gles2 {\n            match loading_renderer('
if resume.count(desktop_fallback) != 1:
    raise SystemExit("WGPU Loading construction must be compiled only for desktop")
unguarded_resume = resume.replace(desktop_fallback, "", 1)
if "        if !use_gles2 {\n            match loading_renderer(" in unguarded_resume:
    raise SystemExit("An unguarded WGPU Loading fallback remains in Android code")
if resume.count("loading_renderer(") != 1:
    raise SystemExit("Desktop WGPU Loading construction must remain present exactly once")

finish_signature = "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {"
finish_start = source.find(finish_signature, loading_impl)
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Cannot isolate Loading::finish")
finish = source[finish_start:finish_end]
android_finish = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
desktop_finish = """        #[cfg(not(target_os = "android"))]
        {
"""
if finish.count(android_finish) != 1:
    raise SystemExit("Loading::finish must fail closed unconditionally on Android before consuming Loaded")
if finish.count(desktop_finish) != 1:
    raise SystemExit("The complete WGPU Loading::finish path must be compiled only for desktop")
desktop_at = finish.find(desktop_finish)
for marker in ("self.options.take()", "game.renderer = Some(renderer);"):
    position = finish.find(marker)
    if position < 0 or position < desktop_at:
        raise SystemExit("Desktop-only Loading::finish block does not contain " + marker)
macro_definition_count = finish.count("macro_rules! build_wgpu_renderer")
macro_invocation_count = finish.count("let renderer = build_wgpu_renderer!();")
direct_builder_count = finish.count("build_renderer(")
if (macro_definition_count, macro_invocation_count) == (1, 1):
    if direct_builder_count != 1:
        raise SystemExit("Desktop WGPU macro must retain exactly one concrete renderer factory call")
elif (macro_definition_count, macro_invocation_count, direct_builder_count) != (0, 0, 1):
    raise SystemExit("Desktop-only Loading::finish must retain one pristine or macro-wrapped WGPU factory")
if finish.find(android_finish) > finish.find("self.options.take()"):
    raise SystemExit("Android Loading::finish guard must run before state is consumed")

print("Android Loading is GLES2-only and fail-closed; desktop WGPU construction remains intact: PASS")
