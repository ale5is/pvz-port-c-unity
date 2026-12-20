from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-clear-shader-packs.py"
CHECKER = ROOT / "tools/check_android5_game_clear_shader_packs.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-clear-shader-packs-") as temp:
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
        require("fn clear_shader_packs(&mut self);" not in game,
                "fixture must begin before the cleanup capability is installed")
        require("fn clear_shader_packs(&mut self) {" not in gles2,
                "fixture must begin before the GLES2 cleanup implementation")
        require(packs.count("renderer.drop_shader_packs();") == 2,
                "fixture must begin with both concrete shader-pack cleanup callsites")

        red = subprocess.run([sys.executable, str(CHECKER), str(target)],
                             capture_output=True, text=True)
        require(red.returncode != 0 and "declaration" in red.stderr,
                "unpatched fixture must fail the shader-pack cleanup checker")
        print("TDD RED: concrete shader-pack cleanup calls correctly fail backend checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        migrated_game = game_path.read_text(encoding="utf-8")
        migrated_gles2 = gles2_path.read_text(encoding="utf-8")
        migrated_packs = packs_path.read_text(encoding="utf-8")
        require("Renderer::drop_shader_packs(self);" in migrated_game,
                "WGPU adapter must preserve the existing cleanup operation")
        require("GLES2 never installs WGPU shader-pack pipelines." in migrated_gles2,
                "GLES2 cleanup must remain a safe no-op")
        require(migrated_packs.count("super::GameRendererBackend::clear_shader_packs(renderer);") == 2,
                "both cleanup callsites must use the backend capability")
        require(migrated_packs.count("renderer.drop_shader_packs();") == 0,
                "no concrete cleanup call may remain")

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
                "super::GameRendererBackend::clear_shader_packs(renderer);",
                "super::GameRendererBackend::clear_shader_packs(renderer);\n                    super::GameRendererBackend::clear_shader_packs(renderer);",
                1,
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)],
                                capture_output=True, text=True)
        require(failed.returncode != 0,
                "patcher must reject a duplicated installed shader-pack cleanup callsite")

    print("Shader-pack cleanup backend capability, WGPU parity, GLES2 no-op and idempotence: PASS")


if __name__ == "__main__":
    main()
