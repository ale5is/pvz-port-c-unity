#!/usr/bin/env python3
"""Route entity-shadow selection through the active Game renderer capability."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-native-shadow.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
old = "self.dim == Dim::Overworld && self.renderer.as_ref().is_some_and(|r| r.native_shadow())"
new = "self.dim == Dim::Overworld && self.renderer.as_ref().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
if old in source:
    if source.count(old) != 1:
        raise SystemExit("Game native-shadow callsite is ambiguous")
    updated = source.replace(old, new, 1)
elif source.count(new) == 1:
    updated = source
else:
    raise SystemExit("Game entity-shadow selection is neither concrete WGPU nor backend-neutral")

if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game entity-shadow selection now uses GameRendererBackend::native_shadow; WGPU behavior is preserved and GLES2 reports false.")
