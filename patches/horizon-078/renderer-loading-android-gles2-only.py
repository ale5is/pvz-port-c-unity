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

loading_impl = source.find("impl Loading {")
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
if resume.find(early_guard) > resume.find(job_anchor):
    raise SystemExit("Android WGPU-owner guard must precede renderer jobs")
if resume.find(unsupported_guard) > resume.find("if use_gles2"):
    raise SystemExit("Android unsupported-mode guard must precede native renderer selection")
if resume.count("loading_renderer(") != 1:
    raise SystemExit("Loading must retain exactly one desktop WGPU construction path")

updated = source[:resume_start] + resume + source[resume_end:]

# Loading::finish still owns the desktop WGPU world-startup path. Keep that
# entire body out of Android compilation until the native Frame graph and the
# event-thread Runtime handoff are complete; an early runtime return alone is
# not sufficient because it still compiles WGPU construction on API 22.
finish_signature = "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {"
finish_start = updated.find(finish_signature, updated.find("impl Loading {"))
finish_end = updated.find("\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate Loading::finish for Android WGPU compile exclusion")
finish = updated[finish_start:finish_end]
old_finish_guard = """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
android_finish_guard = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
desktop_finish_body = """        #[cfg(not(target_os = "android"))]
        {
"""
if android_finish_guard in finish and desktop_finish_body in finish:
    if finish.count(android_finish_guard) != 1 or finish.count(desktop_finish_body) != 1 or old_finish_guard in finish:
        raise SystemExit("Loading::finish Android/desktop cfg guards are duplicated or conflicting")
elif finish.count(old_finish_guard) == 1 and desktop_finish_body not in finish and android_finish_guard not in finish:
    finish = finish.replace(old_finish_guard, android_finish_guard + desktop_finish_body, 1)
    method_close = finish.rfind("\n    }")
    if method_close < 0:
        raise SystemExit("Could not locate Loading::finish method close for desktop-only WGPU body")
    finish = finish[:method_close] + "\n        }" + finish[method_close:]
else:
    raise SystemExit("Loading::finish has neither the pristine fail-closed guard nor the installed Android/desktop cfg form")

desktop_at = finish.find(desktop_finish_body)
for marker in ("self.options.take()", "game.renderer = Some(renderer);"):
    position = finish.find(marker)
    if position < 0 or position < desktop_at:
        raise SystemExit("Desktop-only Loading::finish body does not contain " + marker)
macro_definition_count = finish.count("macro_rules! build_wgpu_renderer")
macro_invocation_count = finish.count("let renderer = build_wgpu_renderer!();")
direct_builder_count = finish.count("build_renderer(")
if (macro_definition_count, macro_invocation_count) == (1, 1):
    if direct_builder_count != 1:
        raise SystemExit("Desktop WGPU macro must retain exactly one concrete renderer factory call")
elif (macro_definition_count, macro_invocation_count, direct_builder_count) != (0, 0, 1):
    raise SystemExit("Loading::finish must retain exactly one pristine or macro-wrapped desktop WGPU factory")
if finish.find(android_finish_guard) > desktop_at or finish.find("\n        }") > finish.rfind("\n    }"):
    raise SystemExit("Loading::finish Android guard or desktop block is not correctly scoped")
if "self.gles2.take()" in finish or "Gles2GameBackend::new(" in finish:
    raise SystemExit("Loading-to-Game GLES2 Runtime transfer must remain deferred until the complete Frame graph")
updated = updated[:finish_start] + finish + updated[finish_end:]

if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Android Loading now rejects WGPU owners/jobs and unsupported modes; desktop WGPU fallback remains cfg-isolated.")
