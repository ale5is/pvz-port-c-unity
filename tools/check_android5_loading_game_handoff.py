from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_loading_game_handoff.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
backend = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")
start = game.index("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
end = game.index("\n    }\n}\n\n/// The application", start)
finish = game[start:end]

if "Android GLES2 world startup is blocked" in finish:
    raise SystemExit("Loading::finish still contains the blanket Android world-entry guard")
if finish.count("Gles2GameBackend::initialize_runtime_world_assets(") != 1:
    raise SystemExit("Loading must initialize the existing Runtime with world assets exactly once")
if finish.count("self.gles2.take()") != 1:
    raise SystemExit("Loading must transfer its EGL Runtime exactly once")
if finish.find("Gles2GameBackend::initialize_runtime_world_assets(") > finish.find("self.options.take()"):
    raise SystemExit("World asset initialization must happen before Loading state is consumed")
if finish.find("self.gles2.take()") < finish.find("start_game("):
    raise SystemExit("EGL ownership must remain in Loading until start_game returns a Game")
if finish.count("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))") != 1:
    raise SystemExit("Game must receive exactly one native GLES2 backend on Android")
if finish.count("game.renderer = None;") != 1:
    raise SystemExit("Android Game must not inherit the WGPU renderer")
if finish.count("game.renderer = renderer;") != 1:
    raise SystemExit("Desktop Game must retain its WGPU renderer")
desktop_finish_body = '#[cfg(not(target_os = "android"))]\n        {'
if desktop_finish_body in finish:
    raise SystemExit("The shared Loading -> Game startup flow must not be hidden behind a desktop-only cfg block")
if ('#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());' not in finish
        or '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' not in finish):
    raise SystemExit("WGPU Loading renderer construction must be desktop-only")
if "self.gles2.as_mut().ok_or(\"missing Loading GLES2 Runtime\")?" not in finish:
    raise SystemExit("Loading must preflight the existing EGL Runtime before moving it")
if "self.renderer.is_some() || self.prepared_renderer.is_some()" not in finish:
    raise SystemExit("Android Loading must reject an accidental WGPU renderer owner")
if "pub(crate) fn initialize_runtime_world_assets(" not in backend or "Self::initialize_runtime_world_assets(&mut self.runtime, pack)" not in backend:
    raise SystemExit("GLES2 Game backend must initialize the Loading-owned Runtime in place and share its world asset path")
if "game.world_renderer_ready = true;" not in finish:
    raise SystemExit("Game world renderer readiness must be published after native backend installation")

print("Loading -> Game single-owner EGL Runtime transfer and desktop WGPU preservation: PASS")
