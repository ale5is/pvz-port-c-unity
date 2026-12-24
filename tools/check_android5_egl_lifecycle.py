#!/usr/bin/env python3
"""Guard Android EGL lifecycle assumptions against the pinned Horizon source."""
import sys
import re
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_egl_lifecycle.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
workspace = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"FAIL: missing upstream source: {relative}")
    return path.read_text(encoding="utf-8")


def require(source: str, label: str, markers: tuple[str, ...]) -> None:
    missing = [marker for marker in markers if marker not in source]
    if missing:
        raise SystemExit(f"FAIL: {label}: missing {missing}")
    print(f"PASS: {label}")


def require_order(source: str, label: str, markers: tuple[str, ...]) -> None:
    positions = [source.find(marker) for marker in markers]
    if any(position < 0 for position in positions):
        missing = [marker for marker, position in zip(markers, positions) if position < 0]
        raise SystemExit(f"FAIL: {label}: missing {missing}")
    if positions != sorted(positions):
        raise SystemExit(f"FAIL: {label}: lifecycle order changed")
    print(f"PASS: {label}")


def method_scope(source: str, signature: str, label: str) -> str:
    start = source.find(signature)
    if start < 0:
        raise SystemExit(f"FAIL: {label}: method signature missing")
    next_method = re.search(r"\n    (?:pub(?:\(super\))? )?fn [A-Za-z_][A-Za-z0-9_]*\(", source[start + len(signature):])
    end = start + len(signature) + next_method.start() + 1 if next_method else len(source)
    return source[start:end]


game = read("crates/horizon-client/src/game.rs")
launcher = read("crates/horizon-client/src/android/launcher.rs")
launcher_pages = read("crates/horizon-client/src/android/launcher_pages.rs")
entry = read("crates/horizon-client/src/android_main.rs")
workflow = (workspace / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")

handoff_step = workflow.find("python3 patches/horizon-078/launcher-gles2-runtime-handoff.py")
lifecycle_check = workflow.find("python3 tools/check_android5_egl_lifecycle.py")
if handoff_step < 0 or lifecycle_check < 0 or handoff_step >= lifecycle_check or workflow.count("python3 tools/check_android5_egl_lifecycle.py") != 1:
    raise SystemExit("FAIL: EGL lifecycle check must run once, after Launcher-to-Loading Runtime handoff patches")
print("PASS: workflow runs the EGL lifecycle check after native Runtime ownership patches")

require(
    entry,
    "Android entry point selects the native GLES2 launcher by default and keeps the probe opt-in",
    (
        "let result = android_event_loop()",
        ".and_then(|events| {",
        'if home.join(".pavo-gles2-probe").is_file() {',
        "let mut probe = gles2_probe::Probe::default();",
        "events.run_app(&mut probe).map_err(Into::into)",
        "let mut launcher = launcher::Launcher::new(home.clone());",
        "events.run_app(&mut launcher).map_err(Into::into)",
    ),
)
entry_run_start = entry.find("let result = android_event_loop()")
entry_run = entry[entry_run_start:] if entry_run_start >= 0 else ""
require_order(
    entry_run,
    "Android diagnostic probe remains private and normal startup runs the GLES2 launcher",
    (
        'if home.join(".pavo-gles2-probe").is_file() {',
        "let mut probe = gles2_probe::Probe::default();",
        "events.run_app(&mut probe).map_err(Into::into)",
        "} else {",
        "let mut launcher = launcher::Launcher::new(home.clone());",
        "events.run_app(&mut launcher).map_err(Into::into)",
    ),
)
if entry_run.count("events.run_app(&mut probe)") != 1 or entry_run.count("events.run_app(&mut launcher)") != 1:
    raise SystemExit("FAIL: Android entry point must keep exactly one opt-in probe loop and one normal Launcher loop")
require_order(
    launcher,
    "Launcher constructs its loading renderer before publishing ownership",
    (
        "game::loading_renderer(",
        "renderer.set_loading_ui(&gui.atlas, gui.panorama.as_ref())?",
        "self.renderer = Some(renderer);",
    ),
)
require(
    launcher,
    "Launcher resume reattaches the existing GLES2 Runtime before using the WGPU fallback",
    (
        "if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window)",
        "renderer.resume(generation, window).map_err(std::io::Error::other)?;",
        "if let (Some(renderer), Some(window)) = (&mut self.renderer, &self.window)",
        "horizon_render_api::RenderBackend::recreate_surface(renderer)?;",
        "let size = window.inner_size();",
        "horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);",
    ),
)
launcher_suspended = method_scope(
    launcher,
    "    fn suspended(&mut self, events: &ActiveEventLoop)",
    "Launcher::suspended",
)
if not (0 <= launcher_suspended.find("self.surface_lost = true;") < launcher_suspended.find("if let Some(game) = &mut self.game")):
    raise SystemExit("FAIL: Launcher must latch surface_lost before delegating suspension to Game")
launcher_suspend_start = launcher_suspended.find("let suspend_error = if let Some(renderer) = &mut self.gles2")
launcher_wgpu_suspend = launcher_suspended.find("horizon_render_api::RenderBackend::suspend_surface(renderer);")
if launcher_suspend_start < 0 or launcher_wgpu_suspend < 0 or launcher_wgpu_suspend < launcher_suspend_start:
    raise SystemExit("FAIL: Launcher must keep WGPU suspend after native GLES2 failure handling")
launcher_suspend_block = launcher_suspended[launcher_suspend_start:launcher_wgpu_suspend]
require_order(
    launcher_suspend_block,
    "Launcher propagates GLES2 suspend failure and exits before WGPU suspension",
    (
        "let suspend_error = if let Some(renderer) = &mut self.gles2",
        "renderer.suspend(generation).err()",
        "if let Some(error) = suspend_error",
        "self.fail(error);",
        "events.exit();",
        "return;",
    ),
)
launcher_restore = method_scope(
    launcher,
    "    fn restore_launcher(&mut self, events: &ActiveEventLoop)",
    "Launcher::restore_launcher",
)
launcher_restore_open_start = launcher_restore.find("if let Err(error) = self.open(events)")
if launcher_restore_open_start < 0:
    raise SystemExit("FAIL: Launcher::restore_launcher does not reopen its native window")
require_order(
    launcher_restore[launcher_restore_open_start:],
    "Launcher restore clears surface_lost only after native window reopen succeeds",
    (
        "if let Err(error) = self.open(events)",
        "self.surface_lost = true;",
        "self.fail(error);",
        "events.exit();",
        "return;",
        "self.surface_lost = false;",
    ),
)
launcher_resumed = method_scope(
    launcher,
    "    fn resumed(&mut self, events: &ActiveEventLoop)",
    "Launcher::resumed",
)
launcher_open_start = launcher_resumed.find("if let Err(error) = self.open(events)")
if launcher_open_start < 0:
    raise SystemExit("FAIL: Launcher::resumed does not reopen its native window")
require_order(
    launcher_resumed[launcher_open_start:],
    "Launcher resumed clears surface_lost only after native window reopen succeeds",
    (
        "if let Err(error) = self.open(events)",
        "self.surface_lost = true;",
        "self.fail(error);",
        "events.exit();",
        "return;",
        "self.surface_lost = false;",
    ),
)
require(
    launcher,
    "Launcher resume clears the lost-surface latch only after Runtime reattachment succeeds",
    (
        "if let Err(error) = self.open(events)",
        "self.surface_lost = true;",
        "self.fail(error);",
        "events.exit();",
        "self.surface_lost = false;",
    ),
)
require(
    launcher,
    "Launcher resume clears lost-surface latch after Game resume",
    (
        "if let Some(game) = &mut self.game",
        "game.resumed(events);",
        "self.surface_lost = false;",
    ),
)
require(
    launcher,
    "Launcher about_to_wait and queued RedrawRequested events are blocked while surface is lost",
    (
        "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)",
        "if self.surface_lost {",
        "events.set_control_flow(ControlFlow::Wait)",
    ),
)
require(
    launcher_pages,
    "Launcher page drawing is blocked while the surface is lost",
    (
        "if self.surface_lost { return Ok(()); }",
        "r.draw_pages(generation",
        "r.present(generation)",
    ),
)
require(
    game,
    "Loading resume reattaches its existing GLES2 Runtime",
    (
        "if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window)",
        "if let Err(error) = renderer.resume(generation, window)",
    ),
)
loading_impl_start = game.find("impl Loading")
loading_resume_signature = "    fn resumed(&mut self, event_loop: &ActiveEventLoop)"
loading_resume = method_scope(game[loading_impl_start:], loading_resume_signature, "Loading::resumed") if loading_impl_start >= 0 else ""
require_order(
    loading_resume,
    "Loading clears surface_lost only after the existing GLES2 Runtime resumes successfully",
    (
        "if let Err(error) = renderer.resume(generation, window)",
        "crate::game::exit_app(event_loop);",
        "return;",
        "self.surface_lost = false;",
    ),
)
if loading_resume.count("if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window)") != 1:
    raise SystemExit("FAIL: Loading::resumed must have exactly one GLES2 Runtime resume branch")
new_runtime_start = loading_resume.find("super::gles2_egl::Runtime::new(&window)")
if new_runtime_start < 0:
    raise SystemExit("FAIL: Loading::resumed no longer creates the native Runtime for a new window")
require_order(
    loading_resume[new_runtime_start:],
    "Loading clears surface_lost only after a newly created native Runtime succeeds",
    (
        "super::gles2_egl::Runtime::new(&window)",
        "self.surface_lost = false;",
        "self.window = Some(window);",
    ),
)
require(
    game,
    "Loading suspension detaches its existing GLES2 Runtime",
    (
        "if let Some(renderer) = &mut loading.gles2",
        "renderer.suspend(generation)",
    ),
)
require(
    game,
    "Game suspension preserves input/pause handling and suspends rendering",
    (
        "self.surface_lost = true;",
        "self.android_release_touch_keys(true);",
        "self.sync_server_pause();",
        "horizon_render_api::RenderBackend::suspend_surface(renderer);",
    ),
)
require(
    game,
    "Game idle and queued redraws are blocked while Android surface is lost",
    (
        "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)",
        "self.backgrounded || self.surface_lost || Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))",
    ),
)
require(
    game,
    "Loading suspend failures stop the event loop and queued redraws are blocked",
    (
        "loading.error = Some(std::io::Error::other(error).into())",
        "crate::game::exit_app(event_loop)",
        "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)",
    ),
)
require(
    launcher,
    "Launcher EGL Runtime transfer suspends fallibly and propagates failure through resumed()",
    (
        "renderer.suspend(generation).map_err(std::io::Error::other)?;",
        "let mut gles2 = self.gles2.take();",
        "self.fail(error)",
        "events.exit();",
    ),
)
require(
    game,
    "Game resume prepares and resizes its renderer",
    (
        "crate::display::prepare(window)",
        "horizon_render_api::RenderBackend::recreate_surface(renderer)",
        "horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);",
        "self.previous = Instant::now();",
    ),
)
game_impl_start = game.find("impl ApplicationHandler for Game<'_> {")
game_resume_signature = "    fn resumed(&mut self, event_loop: &ActiveEventLoop)"
game_resume = method_scope(game[game_impl_start:], game_resume_signature, "Game::resumed") if game_impl_start >= 0 else ""
require_order(
    game_resume,
    "Game clears surface_lost only after the active backend has recreated its EGL surface",
    (
        "horizon_render_api::RenderBackend::recreate_surface(renderer)",
        "self.surface_lost = false;",
        "self.sync_server_pause();",
    ),
)
game_recreate_error = game_resume[game_resume.find("if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer)"):game_resume.find("self.surface_lost = false;")]
require_order(
    game_recreate_error,
    "Game surface recreation failure exits before clearing the lost-surface latch",
    (
        "if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(renderer)",
        "crate::game::exit_app(event_loop);",
        "return;",
    ),
)
require(
    game,
    "Game exit funnels through the established shutdown method",
    (
        "fn exiting(&mut self, _event_loop: &ActiveEventLoop)",
        "self.shut_down();",
    ),
)

native = Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp"
if not native.is_file():
    raise SystemExit("FAIL: missing native EGL owner implementation")
native_text = native.read_text(encoding="utf-8")
require(
    native_text,
    "EGL frame clear has the standard-library declarations for finite/clamped color handling",
    (
        "#include <algorithm>",
        "#include <cmath>",
        "std::clamp(red, 0.0f, 1.0f)",
        "std::isfinite(alpha)",
    ),
)
begin_frame_start = native_text.find("int pavo_egl_begin_frame(")
begin_frame_end = native_text.find('extern "C" int pavo_egl_swap(', begin_frame_start)
if begin_frame_start < 0 or begin_frame_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL frame clear implementation")
begin_frame_source = native_text[begin_frame_start:begin_frame_end]
require_order(
    begin_frame_source,
    "EGL frame clear validates color, resets scissor/write masks, clears full surface and checks GL errors",
    (
        "int pavo_egl_begin_frame(",
        "std::isfinite(red)",
        "glDisable(GL_SCISSOR_TEST)",
        "glDisable(GL_STENCIL_TEST)",
        "glDisable(GL_CULL_FACE)",
        "glDisable(GL_POLYGON_OFFSET_FILL)",
        "glDisable(GL_BLEND)",
        "glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)",
        "glDepthMask(GL_TRUE)",
        "glClearDepthf(0.0f)",
        "glViewport(0, 0, width, height)",
        "glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)",
        "const GLenum error = glGetError();",
        "GLES2 frame clear failed (GL error)",
    ),
)
require(
    native_text,
    "Runtime frame failures detect EGL_CONTEXT_LOST and recover or invalidate the context",
    (
        "bool invalidate_lost_context(PavoEglOwner* owner)",
        "bool recreate_context(PavoEglOwner* owner)",
        "if (owner->context == EGL_NO_CONTEXT)",
        "if (error != EGL_CONTEXT_LOST)",
        "if (!invalidate_lost_context(owner)) return 0;",
        "eglSwapBuffers failed (EGL_CONTEXT_LOST); context invalidated for resume recovery",
        "owner->context = EGL_NO_CONTEXT;",
        "bool advance_context_generation(PavoEglOwner* owner)",
        "owner->context_generation == UINT64_MAX",
        "++owner->context_generation;",
    ),
)
require(
    native_text,
    "All newly created EGL contexts use checked cleanup before their handles are cleared",
    (
        "bool destroy_owned_context(PavoEglOwner* owner, const char* operation)",
        "if (eglDestroyContext(owner->display, owner->context) != EGL_TRUE)",
        "set_error(owner, operation, error);",
        "Keep the handle so a later lifecycle operation can retry destruction.",
        "owner->context = EGL_NO_CONTEXT;",
        "eglDestroyContext after failed make-current",
        "eglDestroyContext after context-generation overflow",
        "eglDestroyContext after failed resume make-current",
        "eglDestroyContext after failed context recreation during resume",
        "eglDestroyContext after resume generation overflow",
    ),
)
if "if (owner->context != EGL_NO_CONTEXT) eglDestroyContext" in native_text:
    raise SystemExit("FAIL: an EGL cleanup path can still discard a context handle after unchecked destruction")
print("PASS: newly created EGL contexts retain ownership when cleanup fails")
require(
    native_text,
    "Lost EGL context destruction preserves the handle and blocks replacement on cleanup failure",
    (
        "bool invalidate_lost_context(PavoEglOwner* owner)",
        'return destroy_owned_context(owner, "eglDestroyContext while invalidating lost context");',
    ),
)
require(
    native_text,
    "Every EGL_CONTEXT_LOST path checks context destruction before continuing lifecycle work",
    (
        "if (!invalidate_lost_context(owner)) return false;",
        "if (!invalidate_lost_context(owner)) return 0;",
        "if (!invalidate_lost_context(owner)) return 0;\n        const EGLint context_attributes[]",
    ),
)
if native_text.count("if (!invalidate_lost_context(owner)) return false;") != 6:
    raise SystemExit("FAIL: every bool-returning EGL_CONTEXT_LOST path must stop when context destruction fails")
if native_text.count("if (!invalidate_lost_context(owner)) return 0;") != 5:
    raise SystemExit("FAIL: every int-returning EGL_CONTEXT_LOST path must stop when context destruction fails")
print("PASS: all nine EGL context-loss call sites propagate cleanup failure")
recreate_overflow_start = native_text.find("if (!advance_context_generation(owner))")
recreate_overflow_end = native_text.find("EGLint width = 0, height = 0;", recreate_overflow_start)
if recreate_overflow_start < 0 or recreate_overflow_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL recovery generation-overflow cleanup")
require_order(
    native_text[recreate_overflow_start:recreate_overflow_end],
    "Automatic recovery unbinds its current context before generation-overflow destruction",
    (
        "eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)",
        "destroy_owned_context(owner, \"eglDestroyContext after context-generation overflow\")",
    ),
)
resume_overflow_start = native_text.find("if (context_recreated && !advance_context_generation(owner))")
resume_overflow_end = native_text.find("EGLint width = 0, height = 0;", resume_overflow_start)
if resume_overflow_start < 0 or resume_overflow_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL resume generation-overflow cleanup")
require_order(
    native_text[resume_overflow_start:resume_overflow_end],
    "Resume unbinds its current context before generation-overflow destruction",
    (
        "eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)",
        "destroy_owned_context(owner, \"eglDestroyContext after resume generation overflow\")",
    ),
)
require(
    native_text,
    "EGL surface-size validation distinguishes query errors from invalid dimensions",
    (
        'EGL created a window surface with a non-positive size',
        'EGL resize returned a non-positive surface size',
        'EGL resume returned a non-positive surface size',
        'eglQuerySurface during creation',
        'eglQuerySurface during resize',
    ),
)
require(
    native_text,
    "EGL resize and resume report invalid caller inputs",
    (
        'owner->error = "EGL resize requires non-null width and height outputs";',
        'owner->error = "EGL resume requires a non-null native window";',
        'owner->error = "EGL resume requires an initialized display";',
        'owner->error = "EGL suspend requires an initialized display";',
    ),
)
resize_start = native_text.find('extern "C" int pavo_egl_resize(')
resize_end = native_text.find('extern "C" int pavo_egl_begin_frame(', resize_start)
if resize_start < 0 or resize_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL resize implementation")
resize_source = native_text[resize_start:resize_end]
require_order(
    resize_source,
    "Successful EGL resize clears stale diagnostics after updating the viewport",
    (
        "*width = w; *height = h;",
        "glViewport(0, 0, w, h);",
        "owner->error.clear();",
        "return 1;",
    ),
)
require(
    native_text,
    "EGL make-current reports a detached display or surface instead of leaving a stale error",
    (
        'owner->error = "EGL display or window surface is detached";',
        "if (owner->display == EGL_NO_DISPLAY || owner->surface == EGL_NO_SURFACE)",
    ),
)
make_current_start = native_text.find('extern "C" int pavo_egl_make_current(')
make_current_end = native_text.find('extern "C" std::uint64_t pavo_egl_context_generation(', make_current_start)
if make_current_start < 0 or make_current_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL make-current implementation")
make_current_source = native_text[make_current_start:make_current_end]
require_order(
    make_current_source,
    "Successful EGL make-current clears stale diagnostics after recovery",
    (
        "eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context)",
        "owner->error.clear();",
        "return 1;",
    ),
)
swap_start = native_text.find('extern "C" int pavo_egl_swap(')
swap_end = native_text.find('extern "C" void pavo_egl_destroy(', swap_start)
if swap_start < 0 or swap_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL swap implementation")
swap_source = native_text[swap_start:swap_end]
require_order(
    swap_source,
    "Successful EGL presentation clears a stale diagnostic after the swap",
    (
        "eglSwapBuffers(owner->display, owner->surface)",
        "owner->error.clear();",
        "return 1;",
    ),
)
require_order(
    native_text,
    "Context-loss invalidation is followed by EGL context recreation on resume",
    (
        "bool invalidate_lost_context(PavoEglOwner* owner)",
        "extern \"C\" int pavo_egl_make_current",
        "extern \"C\" int pavo_egl_resume",
        "if (context_recreated && !advance_context_generation(owner))",
    ),
)
recreate_start = native_text.find("bool recreate_context(PavoEglOwner* owner)")
recreate_end = native_text.find("\n}\n}", recreate_start)
if recreate_start < 0 or recreate_end < 0:
    raise SystemExit("FAIL: cannot isolate EGL context recreation implementation")
recreate_source = native_text[recreate_start:recreate_end]
require_order(
    recreate_source,
    "Automatic EGL context recovery validates the replacement surface before accepting it",
    (
        'eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &width) != EGL_TRUE',
        'eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &height) != EGL_TRUE',
        'eglQuerySurface after context recreation',
        'EGL context recreation returned a non-positive surface size',
        'glViewport(0, 0, width, height);',
        'owner->error.clear();',
        'return true;',
    ),
)
require_order(
    recreate_source,
    "A failed EGL recovery attempt is detached and destroyed before a replacement context is created",
    (
        "if (owner->context != EGL_NO_CONTEXT)",
        "eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)",
        "eglDestroyContext(owner->display, owner->context)",
        "owner->context = EGL_NO_CONTEXT;",
        "owner->context = eglCreateContext",
    ),
)
require(
    recreate_source,
    "EGL recovery preserves an existing context handle when cleanup cannot complete",
    (
        'set_error(owner, "eglMakeCurrent before retrying context recovery", error);',
        'fail(owner, "eglDestroyContext before retrying context recovery");',
        "return false;",
    ),
)

require(
    recreate_source,
    "Failed replacement-surface validation does not leave an unusable recreated context current",
    (
        'eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)',
        'eglDestroyContext(owner->display, owner->context)',
        'owner->context = EGL_NO_CONTEXT;',
    ),
)

require(
    native_text,
    "Both automatic context recreation and resume reject generation overflow",
    (
        "bool advance_context_generation(PavoEglOwner* owner)",
        "if (!advance_context_generation(owner))",
        "if (context_recreated && !advance_context_generation(owner))",
    ),
)

diagnostics_patcher = Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-egl-diagnostics.py"
if not diagnostics_patcher.is_file():
    raise SystemExit("FAIL: missing EGL diagnostics patcher")
diagnostics_text = diagnostics_patcher.read_text(encoding="utf-8")
require(
    diagnostics_text,
    "EGL diagnostics patcher supports the current owner cleanup API and constrained-device configs",
    (
        "discard_failed_creation(owner); return nullptr;",
        "const EGLint candidates[][15]",
        "EGL_ALPHA_SIZE, 0",
        "EGL_RED_SIZE, 5, EGL_GREEN_SIZE, 6, EGL_BLUE_SIZE, 5",
        "EGL_DEPTH_SIZE, 16, EGL_NONE}",
        "Selected ES2 config:",
        "eglQueryString(owner->display, EGL_VERSION)",
        "glGetString(GL_RENDERER)",
    ),
)
generator = Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-native-build.py"
if not generator.is_file():
    raise SystemExit("FAIL: missing GLES2 Android source generator")
generator_text = generator.read_text(encoding="utf-8")
require(
    generator_text,
    "Generated Runtime advances a distinct native-window generation on every successful resume",
    (
        "window_generation: WindowGenerationClock",
        "pub(crate) fn window_generation(&self) -> WindowGeneration",
        "fn ensure_window_generation(&self, expected: WindowGeneration) -> Result<(), String>",
        "fn advance_window_generation(&mut self) -> Result<WindowGeneration, String>",
        "self.advance_window_generation()?;",
        "Stale GLES2 window work: expected generation",
    ),
)
runtime_start = generator_text.index("pub(crate) struct Runtime")
runtime_source = generator_text[runtime_start:]
recovery_start = runtime_source.index("fn ensure_context_current(")
recovery_end = runtime_source.index("\n    pub(crate) fn initialize(", recovery_start)
recovery_source = runtime_source[recovery_start:recovery_end]
require_order(
    recovery_source,
    "EGL generation is committed only after cached GPU resources restore successfully",
    (
        "self.renderer = super::gles2_native::Backend::new()?;",
        "if let Some(assets) = self.cached_assets.as_ref()",
        "if let Err(error) = restore",
        "self.initialized = true;",
        "self.context_generation = generation;",
    ),
)
for method in ("initialize", "suspend", "resume", "begin_frame", "upload_horizon_section", "upload_section", "upload_lod_mesh", "upload_lod", "remove_lod", "clear_lods", "remove_column", "clear_sections", "draw_sections", "draw_hud", "present", "update_lightmap", "update_atlas_layer"):
    start = runtime_source.find(f"pub(crate) fn {method}(")
    if start < 0:
        raise SystemExit(f"FAIL: missing generation-aware Runtime::{method}")
    body = runtime_source.find("{", start)
    first_statement = runtime_source[body + 1:body + 220]
    if "self.ensure_window_generation(generation)?;" not in first_statement:
        raise SystemExit(f"FAIL: Runtime::{method} must reject stale window work before touching EGL/GL")
    print(f"PASS: Runtime::{method} rejects stale window generations")
begin_frame_start = runtime_source.index("pub(crate) fn begin_frame(")
begin_frame_end = runtime_source.index("pub(crate) fn upload_horizon_section(", begin_frame_start)
begin_frame_source = runtime_source[begin_frame_start:begin_frame_end]
initialize_start = runtime_source.index("pub(crate) fn initialize(")
initialize_end = runtime_source.index("/// Release only the native window surface", initialize_start)
initialize_source = runtime_source[initialize_start:initialize_end]
require_order(
    initialize_source,
    "Texture recovery dimensions and total cache budget are checked before allocating CPU copies",
    (
        "if layers == 0 || sprite_size <= 0",
        "let expected_sprite_bytes = layers",
        "let expected_lightmap_bytes =",
        "if sprite_pixels.len() != expected_sprite_bytes",
        "let initial_asset_bytes =",
        "if initial_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES",
        "let mut cached_sprites = Vec::new();",
    ),
)
lightmap_start = runtime_source.index("pub(crate) fn update_lightmap(")
atlas_start = runtime_source.index("pub(crate) fn update_atlas_layer(", lightmap_start)
asset_update_source = runtime_source[lightmap_start:runtime_source.index("\n}", atlas_start)]
require(
    asset_update_source,
    "Lightmap updates must preserve initialized dimensions before cache replacement",
    (
        "if rgba.len() != (assets.lightmap_width as usize)",
        ".checked_mul(assets.lightmap_height as usize)",
        "Updated GLES2 lightmap must match the initialized width × height × 4 RGBA dimensions",
    ),
)
require(
    asset_update_source,
    "Animated atlas recovery validates layer bounds, exact RGBA dimensions and bounded memory",
    (
        "if layer as usize >= assets.layers",
        "let expected_layer_bytes =",
        "if rgba.len() != expected_layer_bytes",
        "asset_recovery_bytes(assets)",
        "MAX_ASSET_RECOVERY_CACHE_BYTES",
    ),
)
require(
    initialize_source,
    "Horizon GLES2 initialization enforces the same 16x16 lightmap size as runtime updates",
    (
        "lightmap_width != 16 || lightmap_height != 16",
        "lightmap must be exactly 16×16 RGBA",
    ),
)
bridge_path = Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp"
bridge_text = bridge_path.read_text(encoding="utf-8")
require(
    bridge_text,
    "Native GLES2 FFI rejects lightmaps that cannot be updated by the 16x16 update API",
    (
        "lightmap_width != 16 || lightmap_height != 16",
        "exact 16x16 lightmap",
    ),
)
require(
    generator_text,
    "Texture recovery cache remains bounded independently from terrain",
    (
        "const MAX_ASSET_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;",
        "fn asset_recovery_bytes(assets: &CachedAssets) -> Option<usize>",
    ),
)

require_order(
    begin_frame_source,
    "A failed resume restoration is retried before the frame is rejected as uninitialized",
    (
        "self.ensure_surface_attached()?;",
        "self.ensure_context_current()?;",
        "if !self.initialized",
        "self.frame_context_generation = self.context_generation;",
    ),
)

present_start = runtime_source.index("pub(crate) fn present(")
present_end = runtime_source.index("    fn prepare_end_sky(", present_start)
present_source = runtime_source[present_start:present_end]
require(
    runtime_source,
    "Frame generation is captured after EGL recovery and before clearing the back buffer",
    (
        "frame_context_generation: u64",
        "frame_context_generation: 0",
        "self.frame_context_generation = self.context_generation;",
    ),
)
require_order(
    present_source,
    "Presentation rejects a frame whose EGL context changed after drawing",
    (
        "self.ensure_context_current()?;",
        "if self.context_generation != self.frame_context_generation",
        "redraw the complete frame on the restored context",
        "self.egl.present()",
    ),
)

suspend_source = runtime_source[runtime_source.index("pub(crate) fn suspend("):]
require_order(
    suspend_source,
    "Suspend rejects stale generations before detaching EGL",
    (
        "pub(crate) fn suspend(&mut self, generation: WindowGeneration)",
        "self.ensure_window_generation(generation)?;",
        "self.egl.suspend()?;",
        "self.surface_attached = false;",
    ),
)
resume_source = runtime_source[runtime_source.index("pub(crate) fn resume("):]
require_order(
    suspend_source,
    "Suspension invalidates the old back buffer even when EGL context survives",
    (
        "self.egl.suspend()?;",
        "self.surface_attached = false;",
        "self.frame_context_generation = 0;",
        "self.hud_ready = false;",
    ),
)
if "return Ok(false);" in resume_source:
    raise SystemExit("FAIL: Runtime::resume must not silently accept an EGL surface retained after suspend failure")
require_order(
    resume_source,
    "Resume refuses a still-attached old EGL surface before attaching a replacement window",
    (
        "pub(crate) fn resume(&mut self, generation: WindowGeneration, window: &Window)",
        "self.ensure_window_generation(generation)?;",
        "if self.surface_attached {",
        "return Err(",
        "GLES2 Runtime cannot resume onto a replacement window while the previous EGL surface remains attached",
        "let generation = self.egl.resume(window)?;",
        "self.advance_window_generation()?;",
        "self.surface_attached = true;",
    ),
)
require_order(
    resume_source,
    "Resume commits a replacement EGL generation only after cached GPU restoration succeeds",
    (
        "if context_changed {",
        "self.renderer.abandon();",
        "if let Some(assets) = self.cached_assets.as_ref()",
        "if let Err(error) = restore",
        "self.context_generation = generation;",
    ),
)
require(
    generator_text,
    "Generated terrain adapter forwards the same window generation after CPU staging",
    (
        "self.upload_section(\n            generation, key, solid, translucent, ranges, sprite_layers, block_entities,\n            mesh.visibility,\n        )",
    ),
)
require(
    generator_text,
    "Generated Runtime rejects GL work while the Android window surface is detached",
    (
        "fn ensure_surface_attached(&self) -> Result<(), String>",
        "EGL window surface is detached; resume it before rendering or uploading",
        "self.ensure_surface_attached()?;",
        "if self.surface_attached {",
        "if !self.surface_attached {",
        "GLES2 assets must be initialized before presenting a frame",
    ),
)
if generator_text.count("self.ensure_surface_attached()?;") != 19:
    raise SystemExit("FAIL: every EGL make-current, frame-begin, present and CPU staging path must guard surface attachment")

runtime_start = generator_text.index("pub(crate) struct Runtime")
runtime = generator_text[runtime_start:]
for method, signature in (
    ("initialize", "    pub(crate) fn initialize("),
    ("upload_horizon_section", "    pub(crate) fn upload_horizon_section("),
    ("upload_section", "    pub(crate) fn upload_section("),
    ("update_lightmap", "    pub(crate) fn update_lightmap("),
    ("update_atlas_layer", "    pub(crate) fn update_atlas_layer("),
):
    start = runtime.find(signature)
    if start < 0:
        raise SystemExit(f"FAIL: missing Runtime::{method}")
    body = runtime.find("{", start)
    first_statement = runtime[body + 1:body + 100]
    if "self.ensure_surface_attached()?;" not in first_statement:
        raise SystemExit(f"FAIL: Runtime::{method} must reject a detached EGL surface before CPU staging allocations")
    print(f"PASS: Runtime::{method} guards before CPU staging allocations")

require(
    generator_text,
    "Generated Runtime never destroys GL resources without a current EGL context",
    (
        "surface_attached: bool",
        "self.surface_attached = false;",
        "self.surface_attached = true;",
        "impl Drop for Runtime",
        "let current_generation = self.egl.make_current();",
        "if !self.surface_attached || current_generation != Ok(self.context_generation)",
        "self.renderer.abandon();",
    ),
)

require(
    generator_text,
    "GLES2 terrain context-recovery cache takes ownership of staging vectors without a second copy",
    (
        "solid: Vec<super::gles2_native::HorizonTerrainVertex>",
        "translucent: Vec<super::gles2_native::HorizonTerrainVertex>",
        "ranges: Vec<u32>",
        "let replacement = CachedSection {\n            solid, translucent, ranges, sprite_layers, block_entities, visibility,\n            uploaded_at: std::time::Instant::now(),\n        };",
        "self.renderer.upload_section(key, &replacement.solid, &replacement.translucent, &replacement.ranges)?;",
        "self.cached_sections.insert(key, replacement);",
    ),
)
if "cached_solid.extend_from_slice(solid)" in generator_text:
    raise SystemExit("FAIL: GLES2 terrain cache duplicates the solid vertex staging allocation")
if "cached_translucent.extend_from_slice(translucent)" in generator_text:
    raise SystemExit("FAIL: GLES2 terrain cache duplicates the translucent vertex staging allocation")
print("PASS: GLES2 terrain cache avoids duplicate CPU vertex buffers")

contract = Path(__file__).resolve().parents[1] / "patches/horizon-078/ANDROID5-EGL-LIFECYCLE-CONTRACT.md"
if not contract.is_file():
    raise SystemExit("FAIL: missing Android EGL lifecycle contract")
contract_text = contract.read_text(encoding="utf-8")
require(
    contract_text,
    "EGL contract defines ownership, generations, loss recovery and teardown",
    (
        "EGLDisplay",
        "EGLContext",
        "ANativeWindow",
        "generation",
        "EGL_CONTEXT_LOST",
        "destroy EGL surface",
        "context -> terminate display",
    ),
)

egl_native = Path(__file__).resolve().parents[1] / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp"
if not egl_native.is_file():
    raise SystemExit("FAIL: missing native EGL owner implementation")
egl_native_text = egl_native.read_text(encoding="utf-8")
if "while (glGetError() != GL_NO_ERROR)" in egl_native_text:
    raise SystemExit("FAIL: EGL must not drain sticky GL errors with an unbounded loop")
if "stale_error < 16" not in egl_native_text:
    raise SystemExit("FAIL: EGL shared-context error draining must be bounded")
print("PASS: EGL shared-context error draining is bounded")

for marker in ("rgba8888_attributes", "rgb888_attributes", "rgb565_attributes",
               "EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,\n            EGL_ALPHA_SIZE, 0",
               "EGL_RED_SIZE, 5, EGL_GREEN_SIZE, 6, EGL_BLUE_SIZE, 5",
               "No compatible GLES2 window config (RGBA8888, RGB888 or RGB565)",
               "ANativeWindow_setBuffersGeometry"):
    if marker not in egl_native_text:
        raise SystemExit("FAIL: EGL must support Android 5 RGB565 fallback: missing " + marker)
if not (egl_native_text.find("rgba8888_attributes") < egl_native_text.find("rgb888_attributes") < egl_native_text.find("rgb565_attributes")):
    raise SystemExit("FAIL: EGL config fallback order must be RGBA8888, RGB888, then RGB565")
print("PASS: EGL prefers RGBA8888 and falls back to RGB565 window configs")

diagnostics_helper = Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-egl-diagnostics.py"
if not diagnostics_helper.is_file():
    raise SystemExit("FAIL: missing EGL diagnostics helper")
diagnostics_text = diagnostics_helper.read_text(encoding="utf-8")
for marker in ('elif "rgba8888_attributes" in source and "rgb565_attributes" in source:',
               'if "Selected ES2 config:" not in source:',
               'owner->config, EGL_RED_SIZE'):
    if marker not in diagnostics_text:
        raise SystemExit("FAIL: EGL diagnostics helper must preserve the live RGB565 fallback: " + marker)
print("PASS: EGL diagnostics helper is compatible with the live fallback implementation")

if 'ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str()' not in egl_native_text:
    raise SystemExit("FAIL: native EGL failures must be visible in Android logcat")
for marker in ("eglQueryString(owner->display, EGL_VERSION)",
               "glGetString(GL_VENDOR)", "glGetString(GL_RENDERER)",
               "glGetString(GL_VERSION)", "EGL ready: version=%s GLES vendor=%s renderer=%s"):
    if marker not in egl_native_text:
        raise SystemExit("FAIL: EGL startup must log actual display/driver identity: " + marker)
print("PASS: EGL startup logs EGL and GLES driver identity")







print(
    "Android EGL lifecycle audit passed. This checks source assumptions only; "
    "it does not claim an EGL backend has been implemented."
)
