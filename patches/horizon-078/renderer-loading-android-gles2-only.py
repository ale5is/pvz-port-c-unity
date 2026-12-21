#!/usr/bin/env python3
"""Keep Android Loading strictly on its event-thread GLES2 Runtime."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-loading-android-gles2-only.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")

loading_impl = source.find("impl ApplicationHandler for Loading")
resume_start = source.find("    fn resumed(&mut self, event_loop: &ActiveEventLoop) {", loading_impl)
resume_end = source.find("    fn window_event(", resume_start)
if loading_impl < 0 or resume_start < 0 or resume_end < 0:
    raise SystemExit("Could not isolate Loading::resumed")

resume = source[resume_start:resume_end]
early_guard = """        #[cfg(target_os = "android")]
        if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {
            self.error = Some(std::io::Error::other(
                "Android Loading refuses WGPU renderer owners and background renderer jobs; GLES2 Runtime must own the EGL event thread",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
job_anchor = "        if self.renderer_job_gl && self.renderer_job.is_some() {"
if early_guard in resume:
    if resume.count(early_guard) != 1:
        raise SystemExit("Android Loading WGPU-owner guard is duplicated")
elif "if self.renderer.is_some()" in resume:
    raise SystemExit("Android Loading contains a conflicting partial WGPU-owner guard")
elif resume.count(job_anchor) == 1:
    resume = resume.replace(job_anchor, early_guard + job_anchor, 1)
else:
    raise SystemExit("Could not place the Android WGPU-owner guard after GLES2 resume and before renderer jobs")

desktop_api_anchor = """        #[cfg(not(target_os = "android"))]
        let use_gles2 = false;
"""
unsupported_guard = """        #[cfg(target_os = "android")]
        if !use_gles2 {
            self.error = Some(std::io::Error::other(
                "Android 5 requires visible OpenGL/GLES2; offscreen and non-OpenGL renderer modes are unsupported",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
if unsupported_guard not in resume:
    if resume.count(desktop_api_anchor) != 1:
        raise SystemExit("Could not locate the Android/desktop renderer-selection boundary")
    resume = resume.replace(desktop_api_anchor, desktop_api_anchor + unsupported_guard, 1)
if resume.count(unsupported_guard) != 1:
    raise SystemExit("Android Loading unsupported-mode guard is missing or duplicated")

fallback = "        if !use_gles2 {\n            match loading_renderer("
desktop_fallback = "        #[cfg(not(target_os = \"android\"))]\n        if !use_gles2 {\n            match loading_renderer("
if desktop_fallback not in resume:
    if resume.count(fallback) == 1:
        resume = resume.replace(fallback, desktop_fallback, 1)
    else:
        raise SystemExit("Could not isolate the unique WGPU Loading fallback")
if resume.count(desktop_fallback) != 1:
    raise SystemExit("WGPU Loading fallback must be desktop-only")
if resume.find(early_guard) > resume.find("if let Some(renderer) = &mut self.renderer"):
    raise SystemExit("Android WGPU-owner guard must precede every WGPU surface resume")
if resume.find(unsupported_guard) > resume.find("if use_gles2"):
    raise SystemExit("Android unsupported-mode guard must precede native renderer selection")
if resume.count("loading_renderer(") != 1:
    raise SystemExit("Loading must retain exactly one desktop WGPU construction path")

updated = source[:resume_start] + resume + source[resume_end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Android Loading now rejects WGPU owners/jobs and unsupported modes; desktop WGPU fallback remains cfg-isolated.")
