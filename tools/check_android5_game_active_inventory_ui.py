from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_inventory_ui.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
start = game.index("    fn inventory_drag_move(&mut self) {")
end = game.index("    fn screen_button(", start)
methods = game[start:end]
if "self.renderer.as_ref()" in methods:
    raise SystemExit("Inventory/touch UI still reads the concrete WGPU renderer")
if methods.count("Self::game_backend_from(&self.renderer, &self.native_backend)") != 2:
    raise SystemExit("Both inventory drag and target hit-testing must use the active backend")
if "HudBatch::new(GameRendererBackend::screen_size(r))" not in methods:
    raise SystemExit("Inventory drag must use the active backend's physical framebuffer size")
if "GameRendererBackend::screen_size(r)" not in methods:
    raise SystemExit("Inventory target must retain the active backend's screen-size query")

print("Inventory drag and target hit-testing active backend sizing: PASS")
