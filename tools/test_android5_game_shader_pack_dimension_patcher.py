from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-shader-pack-dimension.py"
CHECKER = ROOT / "tools/check_android5_game_shader_pack_dimension.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-shader-pack-dimension-") as temp:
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
        require("fn shader_pack_dimension(&self) -> Option<i32>;" not in game,
                "fixture must begin before the new GameRendererBackend dimension capability")
        require("fn shader_pack_dimension(&self) -> Option<i32> {" not in gles2,
                "fixture must begin before the GLES2 dimension implementation")
        require("r.shader_pack_dimension() != Some(dimension)" in packs,
                "fixture must begin with the concrete WGPU dimension query")

        red = subprocess.run([sys.executable, str(CHECKER), str(target)],
                             capture_output=True, text=True)
        require(red.returncode != 0 and "dimension declaration" in red.stderr,
                "unpatched fixture must fail the shader-pack dimension checker")
        print("TDD RED: concrete shader-pack dimension query correctly fails backend checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        migrated_game = game_path.read_text(encoding="utf-8")
        migrated_gles2 = gles2_path.read_text(encoding="utf-8")
        migrated_packs = packs_path.read_text(encoding="utf-8")
        require("Renderer::shader_pack_dimension(self)" in migrated_game,
                "WGPU adapter must preserve the existing dimension value")
        require("fn shader_pack_dimension(&self) -> Option<i32> {\n        None\n    }" in migrated_gles2,
                "GLES2 must report no installed WGPU shader pack")
        require("GameRendererBackend::shader_pack_dimension(r)" in migrated_packs,
                "Game shader-pack dimension query must use the backend capability")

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
                ".is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))",
                ".is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))\n        .is_some_and(|r| super::GameRendererBackend::shader_pack_dimension(r) != Some(dimension))",
                1,
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)],
                                capture_output=True, text=True)
        require(failed.returncode != 0,
                "patcher must reject duplicated installed shader-pack dimension callsites")

    print("Shader-pack dimension backend capability, WGPU parity, GLES2 unsupported result and idempotence: PASS")


if __name__ == "__main__":
    main()
