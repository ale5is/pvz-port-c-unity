#!/usr/bin/env python3
"""Fail closed if GLES2 creation or use can escape Android's event thread."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_event_thread_ownership.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: missing required source: {relative}")
    return path.read_text(encoding="utf-8")

game = read("crates/horizon-client/src/game.rs")
launcher = read("crates/horizon-client/src/android/launcher.rs")
native = read("crates/horizon-android/gles2_native.rs")
egl = read("crates/horizon-client/src/android/gles2_egl.rs")

def section(source: str, start: str, end: str, label: str) -> str:
    first = source.find(start)
    last = source.find(end, first + len(start))
    if first < 0 or last < 0:
        raise SystemExit(f"BLOCKED: cannot isolate {label}")
    return source[first:last]

prepare = section(game, "fn prepare_renderer(&mut self)", "fn resumed(", "Loading::prepare_renderer")
finish = section(game, "fn finish(&mut self, loaded: Loaded)", "/// The application:", "Loading::finish")
launcher_open = section(launcher, "fn open(&mut self", "fn request_back(", "Launcher::open")

blockers = []
spawn = prepare.find(".spawn(move ||")
guard = re.search(
    r'#\[cfg\(target_os = "android"\)\]\s*if self\.gles2\.is_some\(\)\s*\{\s*return Ok\(\(\)\);',
    prepare,
    re.S,
)
renderer_constructor = prepare.find("Renderer::new_with_context(")
if spawn < 0:
    blockers.append("Renderer preparation worker boundary disappeared; review thread ownership manually")
elif not guard or guard.start() > spawn or guard.start() > renderer_constructor:
    blockers.append("Native GLES2 ownership guard does not return before the WGPU replacement worker")
legacy_gl_guard = prepare.find("Android 5 native GLES2 renderer is not connected to Loading/Game yet")
if legacy_gl_guard >= 0 and (not guard or guard.start() > legacy_gl_guard):
    blockers.append("Legacy wgpu-GL rejection guard can run before the native GLES2 event-thread ownership guard")
if renderer_constructor < 0:
    blockers.append("Expected non-GLES WGPU replacement worker construction was not found")
if "Some(context)" not in prepare:
    blockers.append("Expected WGPU-only background context handoff changed; re-audit before enabling GLES2")

if "pub(crate) struct Backend" not in native or "owner: ThreadId" not in native:
    blockers.append("Native GLES2 backend no longer records its owner thread")
if "_not_send_or_sync: PhantomData<*mut ()>" not in native:
    blockers.append("Native GLES2 backend lost its !Send/!Sync compile-time thread-affinity marker")
if "fn check_owner(&self)" not in native or "thread::current().id() != self.owner" not in native:
    blockers.append("Native GLES2 FFI calls are not guarded by an owner-thread check")
if "pub(crate) struct Runtime" not in egl or "renderer: super::gles2_native::Backend" not in egl:
    blockers.append("EGL Runtime no longer owns the thread-affine native backend")

if "game.renderer = Some(renderer);" not in finish:
    blockers.append("Loading-to-Game WGPU fallback handoff point changed; re-audit owner transfer")
if "renderer: Option<Renderer>" not in game:
    blockers.append("Game must retain concrete WGPU state until the complete GLES2 Game backend is implemented")
if "renderer: Option<Box<dyn GameRendererBackend + 'a>>" in game:
    blockers.append("Partial renderer trait object would hide WGPU-specific state still used by Game")
if "Game still lacks the complete native Frame pass graph and event-thread backend handoff" not in finish:
    blockers.append("Loading::finish no longer fails closed while GLES2 Game rendering is incomplete")
if "GameRendererBackend + Send" in game:
    blockers.append("Game renderer object incorrectly requires Send and cannot own the EGL thread-affine Runtime")
if "game::loading_renderer(" not in launcher_open or "renderer.set_loading_ui(" not in launcher_open:
    blockers.append("Launcher loading renderer setup changed; re-audit event-thread ownership")

if blockers:
    print("BLOCKED: GLES2 event-thread ownership contract is not proven.")
    for blocker in blockers:
        print(" - " + blocker)
    raise SystemExit(2)

print("PASS: GLES2 backend is !Send/!Sync, checks its owner thread, and the unsupported wgpu GL path fails closed before the worker.")
print("NOTE: this is an ownership safety audit, not proof of a live GLES2 renderer.")
