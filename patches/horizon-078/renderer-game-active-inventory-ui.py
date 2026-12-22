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
game_modules = game_path.parent / "game"
module_paths = {
    "tweaks": game_modules / "tweaks.rs",
    "mount_menu": game_modules / "mount_menu.rs",
    "pad_menu": game_modules / "pad_menu.rs",
    "recipe_book": game_modules / "recipe_book.rs",
    "debug_options": game_modules / "debug_options.rs",
    "native_panel": game_modules / "native_panel.rs",
}
if any(not path.is_file() for path in module_paths.values()):
    raise SystemExit("Missing Game inventory/menu module source")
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

def migrate_module(
    path: Path, start_marker: str, end_marker: str, old: str, new: str, label: str,
    module_text: str | None = None,
) -> str:
    module = path.read_text(encoding="utf-8") if module_text is None else module_text
    start = module.find(start_marker)
    end = module.find(end_marker, start + 1)
    if start < 0 or end < 0:
        raise SystemExit("Could not isolate Game " + label)
    method = module[start:end]
    old_count = method.count(old)
    new_count = method.count(new)
    if old_count == 1 and new_count == 0:
        method = method.replace(old, new, 1)
    elif old_count != 0 or new_count != 1:
        raise SystemExit(
            f"Game {label}: expected one concrete or active backend viewport read, "
            f"found concrete={old_count}, active={new_count}"
        )
    else:
        return module
    return module[:start] + method + module[end:]

migrated_modules = {
    "tweaks": migrate_module(
        module_paths["tweaks"],
        "    pub(super) fn sort_press(&mut self) -> bool {",
        "    pub(super) fn sort_key_press(",
        "let Some(r) = self.renderer.as_ref() else {",
        "let Some(r) = self.game_backend() else {",
        "inventory sort-button hit testing",
    ),
    "mount_menu": migrate_module(
        module_paths["mount_menu"],
        "    pub(super) fn mount_click(&mut self, right: bool) -> bool {",
        "    /// The inventory slot ids in menu order.",
        "let Some(r) = self.renderer.as_ref() else {",
        "let Some(r) = self.game_backend() else {",
        "mount-menu slot hit testing",
    ),
    "pad_menu": migrate_module(
        module_paths["pad_menu"],
        "    pub(super) fn gui_scale(&self) -> Option<HudBatch> {",
        "\n    }",
        """        self.renderer
            .as_ref()
            .map(|r| HudBatch::new(super::GameRendererBackend::screen_size(r)))""",
        """        self.game_backend()
            .map(|r| HudBatch::new(super::GameRendererBackend::screen_size(r)))""",
        "controller menu framebuffer sizing",
    ),
    "recipe_book": migrate_module(
        module_paths["recipe_book"],
        "    fn batch_for_size(&self) -> Option<HudBatch> {",
        "\n    }",
        "let r = self.renderer.as_ref()?;",
        "let r = self.game_backend()?;",
        "recipe-book framebuffer sizing",
    ),
    "debug_options": migrate_module(
        module_paths["debug_options"],
        "    fn cycle_debug_gui_scale(&mut self, back: bool) {",
        "    pub(super) fn draw_debug_options(&mut self, batch: &mut HudBatch) {",
        "self.renderer.as_ref()",
        "self.game_backend()",
        "debug GUI-scale calculation",
    ),
    "native_panel": migrate_module(
        module_paths["native_panel"],
        "    fn browser_batch(&self) -> Option<HudBatch> {",
        "    fn browser_sync(&mut self) -> Option<Owner> {",
        "let r = self.renderer.as_ref()?;",
        "let r = self.game_backend()?;",
        "native mod-panel framebuffer sizing",
    ),
}
migrated_modules["debug_options"] = migrate_module(
    module_paths["debug_options"],
    "    pub(super) fn draw_debug_options(&mut self, batch: &mut HudBatch) {",
    "    pub(super) fn debug_options_click(&mut self) {",
    "self\n            .renderer\n            .as_ref()",
    "self.game_backend()",
    "debug-options overlay framebuffer sizing",
    migrated_modules["debug_options"],
)

capture_start = source.find("    fn capture(&mut self, capture: bool) {")
capture_end = source.find("    fn apply_cursor_icon(", capture_start)
if capture_start < 0 or capture_end < 0:
    raise SystemExit("Could not isolate Game::capture cursor viewport sizing")
capture = source[capture_start:capture_end]
active_size = "Self::game_backend_from(&self.renderer, &self.native_backend).map_or_else("
if active_size in capture:
    if "self.renderer.as_ref().map_or_else(" in capture:
        raise SystemExit("Game cursor capture has duplicate concrete and active backend size reads")
else:
    old_size = "self.renderer.as_ref().map_or_else("
    if capture.count(old_size) != 1:
        raise SystemExit(f"Game capture cursor viewport size: expected one concrete read, found {capture.count(old_size)}")
    capture = capture.replace(old_size, active_size, 1)
    source = source[:capture_start] + capture + source[capture_end:]

if "self.renderer.as_ref()" in source[source.find("    fn inventory_drag_move("):source.find("    fn screen_button(")]:
    raise SystemExit("Inventory/touch viewport code still reads the concrete WGPU owner")
capture_start = source.find("    fn capture(&mut self, capture: bool) {")
capture_end = source.find("    fn apply_cursor_icon(", capture_start)
if "self.renderer.as_ref().map_or_else(" in source[capture_start:capture_end]:
    raise SystemExit("Cursor capture still reads the concrete WGPU framebuffer size")

method_markers = {
    "tweaks": "    pub(super) fn sort_press(&mut self) -> bool {",
    "mount_menu": "    pub(super) fn mount_click(&mut self, right: bool) -> bool {",
    "pad_menu": "    pub(super) fn gui_scale(&self) -> Option<HudBatch> {",
    "recipe_book": "    fn batch_for_size(&self) -> Option<HudBatch> {",
    "debug_options": "    fn cycle_debug_gui_scale(&mut self, back: bool) {",
    "native_panel": "    fn browser_batch(&self) -> Option<HudBatch> {",
}
for name, path in module_paths.items():
    module = migrated_modules[name]
    start = module.find(method_markers[name])
    end = module.find("\n    }", start + 1)
    if start < 0 or end < 0 or "self.renderer" in module[start:end]:
        raise SystemExit("Game " + name + " viewport method still reads the concrete WGPU owner")

debug_options = migrated_modules["debug_options"]
for start_marker, end_marker in (
    ("    fn cycle_debug_gui_scale(&mut self, back: bool) {", "    pub(super) fn draw_debug_options(&mut self, batch: &mut HudBatch) {"),
    ("    pub(super) fn draw_debug_options(&mut self, batch: &mut HudBatch) {", "    pub(super) fn debug_options_click(&mut self) {"),
):
    start = debug_options.find(start_marker)
    end = debug_options.find(end_marker, start + 1)
    if start < 0 or end < 0 or "self.renderer" in debug_options[start:end]:
        raise SystemExit("Game debug-options viewport methods still read the concrete WGPU owner")

original = game_path.read_text(encoding="utf-8")
if source != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

for name, path in module_paths.items():
    original_module = path.read_text(encoding="utf-8")
    if migrated_modules[name] == original_module:
        continue
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(migrated_modules[name])
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)

print("Inventory, menu, controller, recipe-book, debug-options and native-panel UI sizing now use the active backend.")
