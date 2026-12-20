#!/usr/bin/env python3
"""Use the active Game backend for inventory/touch viewport sizing."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-inventory-ui.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
if "fn game_backend_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active inventory UI dispatch")

def migrate(start_marker: str, end_marker: str, label: str) -> None:
    global source
    start = source.find(start_marker)
    end = source.find(end_marker, start + 1)
    if start < 0 or end < 0:
        raise SystemExit("Could not isolate Game " + label)
    method = source[start:end]
    active = "Self::game_backend_from(&self.renderer, &self.native_backend)"
    if active in method:
        if method.count(active) != 1:
            raise SystemExit("Game " + label + " has duplicate active backend sizing reads")
        if "self.renderer.as_ref()" in method:
            raise SystemExit("Game " + label + " contains duplicate concrete and active backend viewport reads")
        return
    old = "self.renderer.as_ref()"
    if method.count(old) != 1:
        raise SystemExit(f"Game {label}: expected one concrete renderer viewport read, found {method.count(old)}")
    method = method.replace(old, "Self::game_backend_from(&self.renderer, &self.native_backend)", 1)
    source = source[:start] + method + source[end:]

migrate("    fn inventory_drag_move(&mut self) {", "    fn inventory_target(&self)", "inventory drag")
migrate("    fn inventory_target(&self)", "    fn screen_button(", "inventory target")

if "self.renderer.as_ref()" in source[source.find("    fn inventory_drag_move("):source.find("    fn screen_button(")]:
    raise SystemExit("Inventory/touch viewport code still reads the concrete WGPU owner")

original = game_path.read_text(encoding="utf-8")
if source != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Inventory drag and target hit-testing now use active backend framebuffer dimensions.")
