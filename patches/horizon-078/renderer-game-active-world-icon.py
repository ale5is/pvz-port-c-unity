#!/usr/bin/env python3
"""Route automatic world-icon screenshot requests through the active Game backend."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-world-icon.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
if "fn game_backend_mut_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active world-icon dispatch")

start = source.find("    fn tick_world_icon(&mut self) {")
end = source.find("    fn render(&mut self) -> Result<bool> {", start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Game::tick_world_icon")
method = source[start:end]
old = "let Some(renderer) = self.renderer.as_mut() else {"
new = "let Some(renderer) = self.game_backend_mut() else {"
if method.count(new) == 1:
    if old in method:
        raise SystemExit("Game world-icon has both concrete and active backend owners")
elif method.count(old) == 1:
    method = method.replace(old, new, 1)
else:
    raise SystemExit(
        "Game::tick_world_icon must have exactly one concrete or installed backend owner; "
        f"found concrete={method.count(old)}, active={method.count(new)}"
    )
if method.count("self.game_backend_mut()") != 1:
    raise SystemExit("Game world-icon must have exactly one active backend borrow")
if method.count("RenderBackend::metrics(renderer).drawn_sections") != 1:
    raise SystemExit("World-icon must preserve the drawn-section threshold before requesting a screenshot")
if method.count("RenderBackend::metrics(renderer).screenshot_pending") != 1:
    raise SystemExit("World-icon must preserve screenshot arbitration")
if method.count("RenderBackend::request_screenshot(") != 1:
    raise SystemExit("World-icon must retain exactly one backend-neutral screenshot request")

updated = source[:start] + method + source[end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game automatic world-icon metrics and screenshot request now use the active backend.")
