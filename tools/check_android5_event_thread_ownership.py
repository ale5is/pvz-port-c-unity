#!/usr/bin/env python3
"""Verify the EGL Runtime stays event-thread-owned through Loading -> Game transfer."""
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

if "game.renderer = renderer;" not in finish or "game.renderer = Some(Box::new(renderer));" in finish:
    blockers.append("Desktop Loading-to-Game fallback must retain the concrete optional WGPU Renderer")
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
    blockers.append("Loading must retain the thread-affine GLES2 Runtime before the Game handoff")

preflight_index = finish.find("Gles2GameBackend::initialize_runtime_world_assets(")
consume_index = finish.find("self.options.take()")
start_game_index = finish.find("start_game(")
runtime_take_index = finish.find("self.gles2.take()")
native_install_index = finish.find("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))")
if not (0 <= preflight_index < consume_index < start_game_index < runtime_take_index < native_install_index):
    blockers.append("Loading must preflight assets, retain Runtime through start_game, then transfer it once to Game")
if finish.count("self.gles2.take()") != 1:
    blockers.append("The event-thread EGL Runtime must be transferred exactly once")
if "game.renderer = None;" not in finish:
    blockers.append("Android Game must not receive a WGPU renderer alongside its GLES2 Runtime")
if '#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());' not in finish:
    blockers.append("Desktop WGPU renderer construction must remain cfg-isolated")
if '#[cfg(not(target_os = "android"))]\n        {' in finish:
    blockers.append("The shared Loading -> Game lifecycle must not remain inside the desktop-only WGPU block")
if "GameRendererBackend + Send" in game:
    blockers.append("Game renderer object incorrectly requires Send and cannot own the EGL thread-affine Runtime")
if "game::loading_renderer(" not in launcher_open or "renderer.set_loading_ui(" not in launcher_open:
    blockers.append("Launcher loading renderer setup changed; re-audit event-thread ownership")

if blockers:
    print("BLOCKED: GLES2 event-thread ownership contract is not proven.")
    for blocker in blockers:
        print(" - " + blocker)
    raise SystemExit(2)

print("PASS: GLES2 backend is !Send/!Sync, checks its owner thread, and Loading transfers its Runtime only after start_game returns on the event thread.")
print("NOTE: This proves source-level ownership and thread-affinity contracts, not Android device rendering or frame-rate performance.")
