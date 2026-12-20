#!/usr/bin/env python3
"""Dispatch Game display-change detection through the active renderer backend."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-display-changed.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
old = "self.renderer.as_mut().is_some_and(|r| r.display_changed())"
new = "self.renderer.as_mut().is_some_and(|renderer| GameRendererBackend::display_changed(renderer))"
if old in source:
    if source.count(old) != 1:
        raise SystemExit("Game display-change callsite is ambiguous")
    updated = source.replace(old, new, 1)
elif source.count(new) == 1:
    updated = source
else:
    raise SystemExit("Game display-change detection is neither concrete WGPU nor backend-neutral")

if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game display-change detection now uses GameRendererBackend; WGPU and GLES2 size-change behavior is preserved.")
