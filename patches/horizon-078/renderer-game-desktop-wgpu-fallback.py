#!/usr/bin/env python3
"""Keep Game's concrete WGPU fallback desktop-only; Android requires Loading's native handoff."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-desktop-wgpu-fallback.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
if "fn game_backend_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before gating the desktop WGPU fallback")

desktop_cfg = '#[cfg(not(target_os = "android"))]\n'
for signature in (
    "    fn new_renderer(&self, window: Arc<Window>) -> Result<Renderer> {",
    "    fn renderer_for(\n",
):
    count = source.count(signature)
    if count != 1:
        raise SystemExit(f"Expected one Game WGPU factory {signature.strip()!r}, found {count}")
    at = source.index(signature)
    line_start = source.rfind("\n", 0, at) + 1
    if source[max(0, line_start - len(desktop_cfg)):line_start] != desktop_cfg:
        source = source[:line_start] + desktop_cfg + source[line_start:]

app_start = source.find("impl ApplicationHandler for Game<'_> {")
resumed_start = source.find("    fn resumed(&mut self, event_loop: &ActiveEventLoop) {", app_start)
resumed_end = source.find("\n    fn window_event(", resumed_start)
if min(app_start, resumed_start, resumed_end) < 0:
    raise SystemExit("Could not isolate Game::resumed")
resumed = source[resumed_start:resumed_end]

guard = """        if self.window.is_some() {
            return;
        }
"""
replacement = """        #[cfg(target_os = "android")]
        if self.window.is_some() {
            if self.game_backend().is_none() {
                self.error = Some(std::io::Error::other(
                    "Android Game resumed without the native GLES2 backend transferred by Loading",
                ).into());
                crate::game::exit_app(event_loop);
            }
            return;
        }
        #[cfg(target_os = "android")]
        {
            self.error = Some(std::io::Error::other(
                "Android Game cannot construct a WGPU renderer; Loading must transfer its GLES2 Runtime",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
        #[cfg(not(target_os = "android"))]
        {
            if self.window.is_some() {
                return;
            }
"""

if replacement in resumed:
    pass
elif resumed.count(guard) == 1:
    resumed = resumed.replace(guard, replacement, 1)
    close = resumed.rfind("\n    }")
    if close < 0:
        raise SystemExit("Could not close desktop-only WGPU Game::resumed block")
    resumed = resumed[:close] + "\n        }" + resumed[close:]
else:
    raise SystemExit(
        "Game::resumed must have one pristine WGPU fallback guard or one installed desktop-only guard; "
        f"found pristine={resumed.count(guard)}, installed={resumed.count(replacement)}"
    )

if resumed.count("self.new_renderer(window.clone())") != 1:
    raise SystemExit("Desktop Game::resumed must preserve exactly one WGPU renderer construction")
if resumed.count("Android Game cannot construct a WGPU renderer") != 1:
    raise SystemExit("Android Game::resumed must fail closed instead of creating a WGPU fallback")
if resumed.count("Android Game resumed without the native GLES2 backend transferred by Loading") != 1:
    raise SystemExit("Android Game::resumed must reject a missing native backend when its window already exists")

updated = source[:resumed_start] + resumed + source[resumed_end:]
if updated != game_path.read_text(encoding="utf-8"):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game WGPU renderer factories and fallback are desktop-only; Android requires Loading's native backend handoff.")
