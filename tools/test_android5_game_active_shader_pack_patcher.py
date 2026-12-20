from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-shader-pack.py"
CHECKER = ROOT / "tools/check_android5_game_active_shader_pack.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-shader-pack-") as temp:
        target = Path(temp)
        files = (
            "crates/horizon-client/src/game.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
            "crates/horizon-client/src/game/shader_packs.rs",
        )
        for relative in files:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        game_path = target / files[0]
        gles2_path = target / files[1]
        packs_path = target / files[2]
        game = game_path.read_text(encoding="utf-8")
        gles2 = gles2_path.read_text(encoding="utf-8")
        packs = packs_path.read_text(encoding="utf-8")
        require("fn has_active_shader_pack(&self) -> bool;" not in game,
                "fixture must begin before the active shader-pack capability")
        require("fn has_active_shader_pack(&self) -> bool {" not in gles2,
                "fixture must begin before the GLES2 active shader-pack result")
        require(packs.count("renderer.has_active_shader_pack()") == 2,
                "fixture must begin with both concrete active shader-pack queries")

        red = subprocess.run([sys.executable, str(CHECKER), str(target)],
                             capture_output=True, text=True)
        require(red.returncode != 0 and "declaration" in red.stderr,
                "unpatched fixture must fail the active shader-pack checker")
        print("TDD RED: concrete active shader-pack queries correctly fail backend checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        migrated_game = game_path.read_text(encoding="utf-8")
        migrated_gles2 = gles2_path.read_text(encoding="utf-8")
        migrated_packs = packs_path.read_text(encoding="utf-8")
        require("Renderer::has_active_shader_pack(self)" in migrated_game,
                "WGPU adapter must preserve the active shader-pack state")
        require("fn has_active_shader_pack(&self) -> bool {\n        false\n    }" in migrated_gles2,
                "GLES2 must report no active WGPU shader pack")
        require(migrated_packs.count("super::GameRendererBackend::has_active_shader_pack(renderer)") == 2,
                "both active state queries must use the backend capability")

        before = {game_path: migrated_game, gles2_path: migrated_gles2, packs_path: migrated_packs}
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        for path, expected in before.items():
            require(path.read_text(encoding="utf-8") == expected,
                    "second patcher run changed an installed file: " + str(path))

        conflict = target / "conflict"
        conflict.mkdir()
        for relative in files:
            destination = conflict / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target / relative, destination)
        conflict_packs = conflict / files[2]
        conflict_packs.write_text(
            conflict_packs.read_text(encoding="utf-8").replace(
                "super::GameRendererBackend::has_active_shader_pack(renderer)",
                "super::GameRendererBackend::has_active_shader_pack(renderer)\n                    super::GameRendererBackend::has_active_shader_pack(renderer)",
                1,
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)],
                                capture_output=True, text=True)
        require(failed.returncode != 0,
                "patcher must reject duplicated active shader-pack queries")

    print("Active shader-pack backend capability, WGPU parity, GLES2 false and idempotence: PASS")


if __name__ == "__main__":
    main()
