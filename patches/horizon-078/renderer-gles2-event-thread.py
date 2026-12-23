#!/usr/bin/env python3
"""Keep Android OpenGL renderer replacement on the window/event thread."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
source = game.read_text(encoding="utf-8")
if "let gl = previous" not in source or "let _ = previous.wait_idle();" not in source:
    print("Game renderer handoff not installed yet; deferring event-thread patch")
    raise SystemExit(0)

anchor = """        if gl && (!self.menu.needs_world_renderer() || !self.menu.entry_presented) {
            return Ok(());
        }
        let _ = previous.wait_idle();"""
replacement = """        if gl && (!self.menu.needs_world_renderer() || !self.menu.entry_presented) {
            return Ok(());
        }
        if gl {
            // GraphicsApi::OpenGl here is wgpu's GL backend, not the native
            // GLES2 runtime. Do not silently continue into build_renderer(),
            // which would create another wgpu renderer and reproduce the
            // unsupported Android 5 path. Fail closed until Loading::finish
            // transfers an event-thread-owned native GLES2 Runtime into Game.
            return Err("Android wgpu GL renderer replacement is disabled; native GLES2 owns the event-thread EGL context".into());
        }
        let _ = previous.wait_idle();"""
if source.count(anchor) == 0:
    raise SystemExit("Could not locate the post-HUD-boundary renderer handoff anchor")
if source.count(anchor) != 1:
    raise SystemExit(f"Expected one renderer handoff anchor, found {source.count(anchor)}")
if replacement not in source:
    source = source.replace(anchor, replacement)
if source.count(replacement) != 1:
    raise SystemExit("Android OpenGL event-thread guard was not installed exactly once")
guard_at = source.index("if gl {", source.index("let gl = previous"))
wait_at = source.index("let _ = previous.wait_idle();", source.index("let gl = previous"))
if guard_at > wait_at:
    raise SystemExit("OpenGL guard must run before any background-context handoff")
game.write_text(source, encoding="utf-8")
print("Android OpenGL renderer replacement deferred to Loading::finish on the event thread.")
