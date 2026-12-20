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

if ("game.renderer = Some(renderer);" not in finish
        or "let renderer: Box<dyn GameRendererBackend>" not in finish
        or "self.gles2.take()" not in finish):
    blockers.append("Loading must retain the staged thread-affine Runtime transfer in the boxed Game path")
game_owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game)
if not game_owner:
    blockers.append("Cannot isolate Game renderer owner for event-thread affinity audit")
else:
    if "renderer: Option<Box<dyn GameRendererBackend>>" not in game_owner.group(2):
        blockers.append("Game must own the boxed polymorphic renderer backend")
    if "GameRendererBackend + Send" in game_owner.group(2):
        blockers.append("Game renderer object incorrectly requires Send and cannot own the EGL thread-affine Runtime")
loading_owner = section(game, "struct Loading {", "impl Loading", "Loading owner")
if "renderer: Option<Renderer>" not in loading_owner:
    blockers.append("Loading must retain its separate concrete WGPU fallback renderer")
if "gles2: Option<super::gles2_egl::Runtime>" not in loading_owner:
    blockers.append("Loading must retain the thread-affine GLES2 Runtime until finish transfers it")

runtime_take_index = finish.find("self.gles2.take()")
handoff_index = finish.find("game.renderer = Some(renderer);")
consume_index = finish.find("self.options.take()")
guard_index = finish.find("Game still lacks the complete native Frame pass graph")
if (runtime_take_index < 0 or handoff_index < 0 or consume_index < 0 or guard_index < 0
        or guard_index > runtime_take_index or guard_index > consume_index or runtime_take_index > handoff_index):
    blockers.append("Loading::finish must keep the EGL Runtime transfer behind the fail-closed Frame-graph guard")
if ("renderer.wait_idle();" not in finish or "renderer.suspend_surface();" not in finish
        or "RenderBackend::recreate_surface(previous)" not in finish
        or "drop(self.prepared_renderer.take())" not in finish
        or "drop(backend);" not in finish
        or finish.find("drop(backend);") > finish.find("Box::new(build_wgpu_renderer!())")):
    blockers.append("GLES2 handoff must drain/release WGPU, drop failed EGL ownership, and only then create WGPU fallback")
if "GameRendererBackend + Send" in game:
    blockers.append("Game renderer object incorrectly requires Send and cannot own the EGL thread-affine Runtime")
if "game::loading_renderer(" not in launcher_open or "renderer.set_loading_ui(" not in launcher_open:
    blockers.append("Launcher loading renderer setup changed; re-audit event-thread ownership")

if blockers:
    print("BLOCKED: GLES2 event-thread ownership contract is not proven.")
    for blocker in blockers:
        print(" - " + blocker)
    raise SystemExit(2)

print("PASS: GLES2 backend is !Send/!Sync, checks its owner thread, and Loading retains the fail-closed guard before the staged boxed-Game Runtime transfer.")
print("NOTE: This source audit does not prove a successful Android ARMv7 build or Mali-450 device run.")
