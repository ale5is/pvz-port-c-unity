#!/usr/bin/env python3
"""Verify the single-owner Android Loading -> Game Runtime handoff."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fail(message: str) -> None:
    raise SystemExit("Android Loading handoff: FAIL: " + message)


if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_loading_guard.py <horizon-source-root>")

source_root = Path(sys.argv[1]).resolve()
game_path = source_root / "crates/horizon-client/src/game.rs"
backend_path = source_root / "crates/horizon-client/src/android/gles2_game_backend.rs"
if not game_path.is_file() or not backend_path.is_file():
    fail("generated Game or native backend source is missing")
game = game_path.read_text(encoding="utf-8")
backend = backend_path.read_text(encoding="utf-8")
finish_start = game.find("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
finish_end = game.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    fail("could not isolate Loading::finish")
finish = game[finish_start:finish_end]

if "Android GLES2 world startup is blocked" in finish:
    fail("the blanket Android world-entry guard is still installed")
markers = (
    "Gles2GameBackend::initialize_runtime_world_assets(",
    "self.gles2.as_mut().ok_or(\"missing Loading GLES2 Runtime\")?",
    "self.renderer.is_some() || self.prepared_renderer.is_some()",
    "let runtime = self.gles2.take().ok_or(\"Loading GLES2 Runtime was already transferred\")?;",
    "game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))",
    "game.renderer = None;",
    "game.renderer = renderer;",
    "game.window = Some(window);",
    "game.world_renderer_ready = true;",
)
for marker in markers:
    if finish.count(marker) != 1:
        fail("Loading::finish must contain exactly one safe handoff operation: " + marker)

preflight = finish.find("Gles2GameBackend::initialize_runtime_world_assets(")
consume = finish.find("self.options.take()")
start_game = finish.find("start_game(")
take_runtime = finish.find("self.gles2.take()")
install_backend = finish.find("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))")
publish_ready = finish.find("game.world_renderer_ready = true;")
if not (0 <= preflight < consume < start_game < take_runtime < install_backend < publish_ready):
    fail("world preflight, Loading state consumption, start_game and unique EGL transfer are out of order")

desktop_renderer = '#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());'
desktop_owner = '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }'
android_owner = '#[cfg(target_os = "android")]\n            {\n                let runtime = self.gles2.take()'
desktop_finish_body = '#[cfg(not(target_os = "android"))]\n        {'
if (finish.count(desktop_renderer) != 1 or desktop_owner not in finish or android_owner not in finish
        or desktop_finish_body in finish):
    fail("desktop WGPU construction/ownership and Android GLES2 ownership must be cfg-isolated")
if "pub(crate) fn initialize_runtime_world_assets(" not in backend:
    fail("GLES2 backend does not expose the in-place Loading Runtime preflight")
if "Self::initialize_runtime_world_assets(&mut self.runtime, pack)" not in backend:
    fail("GLES2 backend world-asset initialization does not share the same Runtime path")

map_data = json.loads((ROOT / "patches/horizon-078/android5-patcher-map.json").read_text(encoding="utf-8"))
handoff = next((item for item in map_data.get("patchers", []) if item.get("file") == "renderer-loading-game-handoff.py"), None)
if not handoff or handoff.get("status") != "active-diagnostic-workflow":
    fail("renderer-loading-game-handoff.py must be classified as active")
if "renderer-loading-game-handoff.py" not in map_data.get("diagnostic_workflow_order", []):
    fail("the active Loading-to-Game handoff patcher is missing from the diagnostic order")

workflow = (ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")
patcher_call = "python3 patches/horizon-078/renderer-loading-game-handoff.py"
for call in (
    patcher_call,
    "python3 tools/check_android5_loading_game_handoff.py",
    "python3 tools/test_android5_loading_game_handoff_patcher.py",
    "python3 tools/check_android5_loading_guard.py",
):
    if call not in workflow:
        fail("diagnostic workflow is missing the handoff validation: " + call)
    if workflow.find(call) < workflow.find(patcher_call):
        fail("handoff validation runs before the actual patcher: " + call)

print("PASS: Loading initializes the existing EGL Runtime before consuming state and transfers it once after start_game returns.")
print("PASS: Android Game owns only the event-thread GLES2 backend; desktop retains its WGPU renderer.")
