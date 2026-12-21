from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-menu-blur-capability.py"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
CHECKER = ROOT / "tools/check_android5_game_menu_blur_capability.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-menu-blur-") as temp:
        target = Path(temp)
        files = (
            "crates/horizon-client/src/game.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
        )
        for relative in files:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        subprocess.run([sys.executable, str(SLOT), str(target)], check=True)

        patcher = target / "renderer-game-menu-blur-capability.py"
        shutil.copy2(PATCHER, patcher)
        game_path = target / files[0]
        gles2_path = target / files[1]
        pristine_game = game_path.read_text(encoding="utf-8")
        pristine_gles2 = gles2_path.read_text(encoding="utf-8")
        require("fn supports_menu_blur(" not in pristine_game,
                "fixture must begin before Game menu-blur capability installation")
        require("fn supports_menu_blur(" not in pristine_gles2,
                "fixture must begin before GLES2 menu-blur capability installation")

        red = subprocess.run(
            [sys.executable, str(CHECKER), str(target)],
            capture_output=True,
            text=True,
        )
        require(
            red.returncode != 0
            and "Expected one GameRendererBackend declaration" in red.stderr,
            "unpatched fixture must fail the menu-blur contract checker",
        )
        print("TDD RED: pristine Game menu-blur path correctly fails the capability checker")

        subprocess.run([sys.executable, str(patcher), str(target)], check=True)
        migrated_game = game_path.read_text(encoding="utf-8")
        migrated_gles2 = gles2_path.read_text(encoding="utf-8")
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)

        require(migrated_game.count("fn supports_menu_blur(") == 2,
                "trait and WGPU implementation must both declare menu-blur support")
        require("""fn supports_menu_blur(&self) -> bool {
        true
    }""" in migrated_game,
                "WGPU menu blur behavior must remain enabled")
        require("""fn supports_menu_blur(&self) -> bool {
        false
    }""" in migrated_gles2,
                "GLES2 must report menu blur unsupported until the blur pass exists")
        require("let menu_blur = if !menu_blur_supported {\n            None" in migrated_game,
                "unsupported backends must submit menu_blur=None")
        require("let menu_blur_cache = menu_blur_supported" in migrated_game,
                "unsupported backends must not request or reuse the menu-blur cache")
        require("let menu_blur_supported = self.game_backend().is_some_and(" in migrated_game,
                "menu blur must query the active backend rather than the WGPU-only service owner")
        require("skip_world_for_blur = menu_blur_cache" in migrated_game,
                "the existing cached-blur world-skip path must remain capability-gated")

        before_second_run = {game_path: migrated_game, gles2_path: migrated_gles2}
        subprocess.run([sys.executable, str(patcher), str(target)], check=True)
        for path, expected in before_second_run.items():
            require(path.read_text(encoding="utf-8") == expected,
                    "second patcher run changed an installed output: " + str(path))

        conflict = target / "conflict"
        shutil.copytree(target, conflict, ignore=shutil.ignore_patterns("conflict"))
        conflict_game = conflict / files[0]
        conflict_game.write_text(
            conflict_game.read_text(encoding="utf-8").replace(
                "fn supports_menu_blur(", "fn supports_menu_blur(\n    fn supports_menu_blur(", 1
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(patcher), str(conflict)], capture_output=True)
        require(failed.returncode != 0, "patcher must reject duplicate menu-blur capabilities")

    print("Game menu-blur capability, WGPU parity, GLES2 fallback, frame gating and idempotence: PASS")


if __name__ == "__main__":
    main()
