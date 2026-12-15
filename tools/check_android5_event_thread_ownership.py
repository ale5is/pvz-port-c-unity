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

if "game.renderer = Some(renderer);" not in finish or "game.renderer = Some(Box::new(renderer));" in finish:
    blockers.append("Loading-to-Game WGPU fallback must retain the concrete Renderer owner until service migration is complete")
game_owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game)
if not game_owner:
    blockers.append("Cannot isolate Game renderer owner for event-thread affinity audit")
else:
    if "renderer: Option<Renderer>" not in game_owner.group(2):
        blockers.append("Game must retain its concrete WGPU renderer while WGPU-only service consumers remain")
    if "renderer: Option<Box<dyn GameRendererBackend + 'a>>" in game_owner.group(2):
        blockers.append("Game object slot was enabled before WGPU-only service consumers were migrated")
loading_owner = section(game, "struct Loading {", "impl Loading", "Loading owner")
if "renderer: Option<Renderer>" not in loading_owner:
    blockers.append("Loading must retain its separate concrete WGPU fallback renderer")
if "gles2: Option<super::gles2_egl::Runtime>" not in loading_owner:
    blockers.append("Loading must retain the thread-affine GLES2 Runtime until a complete Game handoff")

guard_index = finish.find("Game still lacks the complete native Frame pass graph and event-thread backend handoff")
handoff_index = finish.find("game.renderer = Some(renderer);")
consume_index = finish.find("self.options.take()")
if guard_index < 0:
    blockers.append("Loading::finish no longer fails closed while GLES2 Game rendering is incomplete")
elif handoff_index < 0 or guard_index > handoff_index:
    blockers.append("Loading::finish guard must run before any Game renderer handoff")
elif consume_index >= 0 and guard_index > consume_index:
    blockers.append("Loading::finish guard must run before consuming Loading state")
if "self.gles2.take()" in finish:
    blockers.append("Thread-affine GLES2 Runtime must remain in Loading until the complete Game handoff is implemented")
if "GameRendererBackend + Send" in game:
    blockers.append("Game renderer object incorrectly requires Send and cannot own the EGL thread-affine Runtime")
if "game::loading_renderer(" not in launcher_open or "renderer.set_loading_ui(" not in launcher_open:
    blockers.append("Launcher loading renderer setup changed; re-audit event-thread ownership")

if blockers:
    print("BLOCKED: GLES2 event-thread ownership contract is not proven.")
    for blocker in blockers:
        print(" - " + blocker)
    raise SystemExit(2)

print("PASS: GLES2 backend is !Send/!Sync, checks its owner thread, and the Runtime stays in Loading behind the fail-closed Game handoff.")
print("NOTE: Game remains WGPU-concrete until its cross-module WGPU-only services are migrated; this is not proof of a live GLES2 renderer.")
