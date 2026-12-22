from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
GAME_MODULES = ROOT / "upstream/horizon-078/crates/horizon-client/src/game"
MODULE_NAMES = (
    "tweaks.rs", "mount_menu.rs", "pad_menu.rs", "recipe_book.rs",
    "debug_options.rs", "native_panel.rs",
)
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-inventory-ui.py"
CHECKER = ROOT / "tools/check_android5_game_active_inventory_ui.py"


def verify_module_marker_coverage() -> None:
    patcher = PATCHER.read_text(encoding="utf-8")
    marker_block_start = patcher.index("method_markers = {")
    marker_block_end = patcher.index("\n}\nfor name, path in module_paths.items():", marker_block_start)
    marker_block = patcher[marker_block_start:marker_block_end]
    for filename in MODULE_NAMES:
        name = Path(filename).stem
        if f'"{name}":' not in marker_block:
            raise SystemExit(f"Patcher method_markers is missing the {filename} module")
    if '"debug_options": "    fn cycle_debug_gui_scale(&mut self, back: bool) {"' not in marker_block:
        raise SystemExit("Debug-options method marker must identify cycle_debug_gui_scale")


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    verify_module_marker_coverage()
    with tempfile.TemporaryDirectory(prefix="android5-game-active-inventory-ui-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        game_path.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
        game_modules = game_path.parent / "game"
        game_modules.mkdir(parents=True, exist_ok=True)
        for name in MODULE_NAMES:
            (game_modules / name).write_text((GAME_MODULES / name).read_text(encoding="utf-8"), encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "concrete WGPU renderer" not in red.stderr:
            raise SystemExit("TDD RED did not detect the concrete inventory renderer")
        print("TDD RED: concrete inventory/touch viewport sizing correctly fails the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        migrated_modules = {name: (game_modules / name).read_text(encoding="utf-8") for name in MODULE_NAMES}
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated or any(
            (game_modules / name).read_text(encoding="utf-8") != migrated_modules[name]
            for name in MODULE_NAMES
        ):
            raise SystemExit("Active inventory UI patcher is not byte-idempotent across Game and child modules")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) else {",
            "let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend).or_else(|| Self::game_backend_from(&self.renderer, &self.native_backend)) else {", 1), encoding="utf-8")
        conflict_modules = conflict_game.parent / "game"
        conflict_modules.mkdir(parents=True, exist_ok=True)
        for name in MODULE_NAMES:
            (conflict_modules / name).write_text(migrated_modules[name], encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

        module_conflict = root / "module-conflict"
        module_conflict_game = module_conflict / "crates/horizon-client/src/game.rs"
        module_conflict_game.parent.mkdir(parents=True, exist_ok=True)
        module_conflict_game.write_text(migrated, encoding="utf-8")
        module_conflict_modules = module_conflict_game.parent / "game"
        module_conflict_modules.mkdir(parents=True, exist_ok=True)
        for name in MODULE_NAMES:
            contents = migrated_modules[name]
            if name == "tweaks.rs":
                contents = contents.replace(
                    "self.game_backend()",
                    "self.game_backend().or_else(|| self.game_backend())",
                    1,
                )
            (module_conflict_modules / name).write_text(contents, encoding="utf-8")
        run(sys.executable, str(PATCHER), str(module_conflict), success=False)

    print("Game active inventory UI patcher TDD, sizing parity, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
