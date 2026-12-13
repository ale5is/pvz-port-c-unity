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
    "Loading -> Game remains fail-closed until the full Frame graph exists":
        "Game still lacks the complete native Frame pass graph and event-thread backend handoff" in game,
}

failed = []
for label, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + label)
    if not passed:
        failed.append(label)
if failed:
    raise SystemExit("Launcher/Loading EGL ownership contract is incomplete: " + "; ".join(failed))
print("PASS: Launcher -> Loading uses one event-thread EGL Runtime; world entry remains safely blocked.")
