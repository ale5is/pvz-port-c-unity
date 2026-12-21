#!/usr/bin/env python3
"""Check Android OpenGL does not transfer wgpu context to the renderer worker."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_event_thread_renderer.py <horizon-source-root>")
game = (Path(sys.argv[1]) / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")

start = game.index("fn prepare_renderer(&mut self)")
end = game.index("    fn resumed(", start)
prepare = game[start:end]
guard = """        if gl {
            // GraphicsApi::OpenGl here is wgpu's GL backend, not the native
            // GLES2 runtime. Do not silently continue into build_renderer(),
            // which would create another wgpu renderer and reproduce the
            // unsupported Android 5 path. Fail closed until Loading::finish
            // transfers an event-thread-owned native GLES2 Runtime into Game.
            return Err("Android wgpu GL renderer replacement is disabled; native GLES2 owns the event-thread EGL context".into());
        }"""
if prepare.count(guard) != 1:
    raise SystemExit("FAIL: expected exactly one Android OpenGL event-thread guard")
wait_candidates = [p for p in (prepare.find("let _ = previous.wait_idle();"), prepare.find("previous.wait_idle();")) if p >= 0]
if not wait_candidates:
    raise SystemExit("FAIL: renderer wait call was not found")
if prepare.index(guard) > min(wait_candidates):
    raise SystemExit("FAIL: OpenGL guard appears after the wgpu wait/context handoff")
context_handoff = prepare.find("let context = previous.background_context();")
worker = prepare.find(".spawn(move ||")
constructor = prepare.find("Renderer::new_with_context(")
if min(context_handoff, worker, constructor) < 0:
    raise SystemExit("FAIL: non-GL WGPU replacement path is incomplete")
if not (prepare.index(guard) < context_handoff < worker < constructor):
    raise SystemExit("FAIL: OpenGL fail-closed guard must precede WGPU context transfer and worker creation")
if 'name("Renderer preparation".into())' in prepare and prepare.index(guard) > prepare.index('name("Renderer preparation".into())'):
    raise SystemExit("FAIL: OpenGL guard is too late to prevent renderer worker creation")

finish_start = game.index("    fn finish(", end)
finish_end = game.index("    fn ", finish_start + 8)
finish = game[finish_start:finish_end]
release = finish.find("renderer.release_surface();")
build = finish.find("build_renderer(")
if release < 0 or build < 0 or release > build:
    raise SystemExit("FAIL: finish must release the old surface before event-thread replacement")
print("PASS Android OpenGL skips background renderer/context transfer")
print("PASS replacement construction remains in event-thread Loading::finish")
print("PASS old surface is released before replacement construction")
