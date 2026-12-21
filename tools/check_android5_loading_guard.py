#!/usr/bin/env python3
"""Keep Loading -> Game fail-closed until the complete Frame graph is ready."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fail(message: str) -> None:
    raise SystemExit("Android Loading guard: FAIL: " + message)


if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_loading_guard.py <horizon-source-root>")

source_root = Path(sys.argv[1]).resolve()
game_path = source_root / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    fail("generated Game source is missing")
source = game_path.read_text(encoding="utf-8")
finish_start = source.find("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    fail("could not isolate Loading::finish")
finish = source[finish_start:finish_end]
guard = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
if finish.count(guard) != 1:
    fail("Loading::finish must fail closed unconditionally on Android while the complete Frame graph is deferred")
guard_at = finish.find(guard)
desktop_body = """        #[cfg(not(target_os = "android"))]
        {
"""
desktop_at = finish.find(desktop_body)
if finish.count(desktop_body) != 1:
    fail("Loading::finish WGPU construction must be compiled only for desktop")
state_take_at = finish.find("self.options.take()")
if state_take_at < 0 or guard_at > state_take_at or state_take_at < desktop_at:
    fail("the Android guard must run before state consumption and the WGPU body must remain desktop-only")
for marker in (
    "Gles2GameBackend::initialize_runtime_world_assets(",
    "self.gles2.take()",
    "game.native_backend = Some(Box::new(Gles2GameBackend::new(",
):
    if marker in finish:
        fail("Loading::finish must not transfer or activate the Game GLES2 backend before Frame graph completion: " + marker)

map_path = ROOT / "patches/horizon-078/android5-patcher-map.json"
map_data = json.loads(map_path.read_text(encoding="utf-8"))
handoff = next((item for item in map_data.get("patchers", []) if item.get("file") == "renderer-loading-game-handoff.py"), None)
if not handoff or handoff.get("status") != "deferred-required":
    fail("renderer-loading-game-handoff.py must remain classified deferred-required")
if "renderer-loading-game-handoff.py" in map_data.get("diagnostic_workflow_order", []):
    fail("the deferred handoff patcher must not be in the active diagnostic patcher order")

workflow = (ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")
for invocation in (
    "python3 patches/horizon-078/renderer-loading-game-handoff.py",
    "python3 tools/check_android5_loading_game_handoff.py",
    "python3 tools/test_android5_loading_game_handoff_patcher.py",
):
    if invocation in workflow:
        fail("deferred Loading-to-Game transfer is still invoked by the diagnostic workflow: " + invocation)
if "python3 tools/check_android5_loading_guard.py" not in workflow:
    fail("the diagnostic workflow must run this guard checker")

print("PASS: Android Loading retains the fail-closed Game-entry guard; the early transfer patcher is deferred-required and absent from CI.")
