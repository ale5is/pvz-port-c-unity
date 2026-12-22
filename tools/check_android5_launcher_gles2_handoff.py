#!/usr/bin/env python3
"""Verify one EGL Runtime is transferred from Launcher to Loading, never recreated."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_launcher_gles2_handoff.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
launcher = (root / "crates/horizon-client/src/android/launcher.rs").read_text(encoding="utf-8")
game_launch = (root / "crates/horizon-client/src/android/game_launch.rs").read_text(encoding="utf-8")
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
patcher = (Path(__file__).resolve().parents[1] / "patches/horizon-078/renderer-loading-gles2.py").read_text(encoding="utf-8")
finish_start = game.find("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
finish_end = game.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate Loading::finish for the Launcher -> Loading -> Game ownership audit")
finish = game[finish_start:finish_end]

checks = {
    "Launcher suspends its current EGL Runtime before taking ownership":
        launcher.find("renderer.suspend(generation)") >= 0
        and launcher.find("renderer.suspend(generation)") < launcher.find("let mut gles2 = self.gles2.take();"),
    "Launcher passes the same Runtime by mutable ownership slot into game_launch":
        "game_launch::start(request, &mut gles2)" in launcher,
    "Launcher drops its window only after successful Runtime transfer":
        launcher.find("game_launch::start(request, &mut gles2)") < launcher.find("self.window = None;"),
    "Failed game startup resumes and restores the same Runtime to Launcher":
        "renderer.resume(generation, window)" in launcher
        and "self.gles2 = gles2;" in launcher,
    "game_launch forwards the Runtime to the Android Game constructor":
        "android_game_with_gles2(request.arguments(), gles2)" in game_launch,
    "Loading construction completes before the Runtime is taken":
        game.find("let mut app = loading_app(options, settings, root, None, Instant::now())?;")
        < game.find("loading.gles2 = gles2.take();"),
    "The exact transferred Runtime is stored in Loading":
        "loading.gles2 = gles2.take();" in game,
    "Loading reattaches an existing Runtime instead of constructing a second EGL owner":
        "if let Some(renderer) = &mut self.gles2" in patcher
        and "renderer.resume(generation, &window)" in patcher
        and patcher.find("renderer.resume(generation, &window)") < patcher.find("super::gles2_egl::Runtime::new(&window)"),
    "Loading preflights the existing Runtime before consuming state":
        "Gles2GameBackend::initialize_runtime_world_assets(" in finish
        and finish.find("Gles2GameBackend::initialize_runtime_world_assets(") < finish.find("self.options.take()"),
    "Loading retains EGL ownership until start_game returns a Game":
        finish.find("start_game(") < finish.find("self.gles2.take()")
        and finish.count("self.gles2.take()") == 1,
    "Game receives the unique event-thread GLES2 backend":
        finish.count("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))") == 1
        and "game.renderer = None;" in finish,
    "Desktop WGPU construction and ownership remain isolated":
        '#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());' in finish
        and '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' in finish
        and '#[cfg(not(target_os = "android"))]\n        {' not in finish,
}

failed = []
for label, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + label)
    if not passed:
        failed.append(label)
if failed:
    raise SystemExit("Launcher/Loading EGL ownership contract is incomplete: " + "; ".join(failed))
print("PASS: Launcher -> Loading -> Game transfers one event-thread EGL Runtime; desktop WGPU remains unchanged.")
