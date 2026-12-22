from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_active_inventory_ui.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
game_modules = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game"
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
capture_start = game.index("    fn capture(&mut self, capture: bool) {")
capture_end = game.index("    fn apply_cursor_icon(", capture_start)
capture = game[capture_start:capture_end]
if "self.renderer.as_ref().map_or_else(" in capture:
    raise SystemExit("Cursor capture still reads the concrete WGPU framebuffer size")
if "Self::game_backend_from(&self.renderer, &self.native_backend).map_or_else(" not in capture:
    raise SystemExit("Cursor capture must size the viewport through the active backend")

tweaks = (game_modules / "tweaks.rs").read_text(encoding="utf-8")
sort_start = tweaks.index("    pub(super) fn sort_press(&mut self) -> bool {")
sort_end = tweaks.index("    pub(super) fn sort_key_press(", sort_start)
sort = tweaks[sort_start:sort_end]
if "self.renderer" in sort or "let Some(r) = self.game_backend() else {" not in sort:
    raise SystemExit("Inventory sort-button hit testing must use the active backend")

mount = (game_modules / "mount_menu.rs").read_text(encoding="utf-8")
mount_start = mount.index("    pub(super) fn mount_click(&mut self, right: bool) -> bool {")
mount_end = mount.index("    /// The inventory slot ids in menu order.", mount_start)
mount_click = mount[mount_start:mount_end]
if "self.renderer" in mount_click or "let Some(r) = self.game_backend() else {" not in mount_click:
    raise SystemExit("Mount-menu slot hit testing must use the active backend")

pad = (game_modules / "pad_menu.rs").read_text(encoding="utf-8")
pad_start = pad.index("    pub(super) fn gui_scale(&self) -> Option<HudBatch> {")
pad_end = pad.index("\n    }", pad_start)
gui_scale = pad[pad_start:pad_end]
if "self.renderer" in gui_scale or "self.game_backend()" not in gui_scale:
    raise SystemExit("Controller menu framebuffer sizing must use the active backend")

recipe = (game_modules / "recipe_book.rs").read_text(encoding="utf-8")
recipe_start = recipe.index("    fn batch_for_size(&self) -> Option<HudBatch> {")
recipe_end = recipe.index("\n    }", recipe_start)
batch_for_size = recipe[recipe_start:recipe_end]
if "self.renderer" in batch_for_size or "self.game_backend()?" not in batch_for_size:
    raise SystemExit("Recipe-book framebuffer sizing must use the active backend")

debug_options = (game_modules / "debug_options.rs").read_text(encoding="utf-8")
cycle_start = debug_options.index("    fn cycle_debug_gui_scale(&mut self, back: bool) {")
cycle_end = debug_options.index("    pub(super) fn draw_debug_options(&mut self, batch: &mut HudBatch) {", cycle_start)
cycle_scale = debug_options[cycle_start:cycle_end]
if "self.renderer" in cycle_scale or "self.game_backend()" not in cycle_scale:
    raise SystemExit("Debug GUI-scale calculation must use the active backend")
draw_start = cycle_end
draw_end = debug_options.index("    pub(super) fn debug_options_click(&mut self) {", draw_start)
draw_options = debug_options[draw_start:draw_end]
if "self.renderer" in draw_options or "self.game_backend()" not in draw_options:
    raise SystemExit("Debug-options overlay framebuffer sizing must use the active backend")

native_panel = (game_modules / "native_panel.rs").read_text(encoding="utf-8")
browser_start = native_panel.index("    fn browser_batch(&self) -> Option<HudBatch> {")
browser_end = native_panel.index("    fn browser_sync(&mut self) -> Option<Owner> {", browser_start)
browser_batch = native_panel[browser_start:browser_end]
if "self.renderer" in browser_batch or "self.game_backend()?" not in browser_batch:
    raise SystemExit("Native mod-panel framebuffer sizing must use the active backend")

print("Inventory, menu, controller, recipe-book, debug-options and native-panel UI active backend sizing: PASS")
