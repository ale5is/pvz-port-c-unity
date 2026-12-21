from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-detailed-gpu-timing.py"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
CHECKER = ROOT / "tools/check_android5_game_detailed_gpu_timing.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-detailed-gpu-timing-") as temp:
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

        game_path = target / files[0]
        gles2_path = target / files[1]
        pristine_game = game_path.read_text(encoding="utf-8")
        pristine_gles2 = gles2_path.read_text(encoding="utf-8")
        require(
            "renderer.set_detailed_gpu_timing(" in pristine_game,
            "fixture must start with the concrete WGPU Game::idle call",
        )
        require(
            "fn set_detailed_gpu_timing(&mut self, enabled: bool);" in pristine_game
            and "Renderer::set_detailed_gpu_timing(self, enabled);" in pristine_game,
            "fixture must contain the existing neutral contract and WGPU forwarding implementation",
        )
        require(
            "fn set_detailed_gpu_timing(&mut self, _enabled: bool)" in pristine_gles2,
            "fixture must preserve the GLES2 unsupported/no-op implementation",
        )

        red = subprocess.run(
            [sys.executable, str(CHECKER), str(target)],
            capture_output=True,
            text=True,
        )
        require(red.returncode != 0 and "concrete WGPU timing setter" in red.stderr,
                "unpatched fixture must fail the detailed GPU timing checker")
        print("TDD RED: concrete Game::idle timing call correctly fails the backend-neutral checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        migrated = game_path.read_text(encoding="utf-8")
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        require("renderer.set_detailed_gpu_timing(" not in migrated,
                "Game::idle must no longer call the concrete WGPU setter")
        require("GameRendererBackend::set_detailed_gpu_timing(" in migrated,
                "Game::idle must dispatch through the backend contract")
        require("Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)" in migrated,
                "Game::idle must select the active native/WGPU backend, not the WGPU service owner")
        require("Renderer::set_detailed_gpu_timing(self, enabled);" in migrated,
                "WGPU timing behavior must remain unchanged")
        require("fn set_detailed_gpu_timing(&mut self, _enabled: bool)" in pristine_gles2,
                "GLES2 timing must remain explicitly unsupported")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        require(game_path.read_text(encoding="utf-8") == migrated,
                "second patcher run must be byte-for-byte idempotent")

        conflict = target / "conflict"
        conflict.mkdir()
        conflict_game = conflict / files[0]
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(game_path, conflict_game)
        conflict_gles2 = conflict / files[1]
        conflict_gles2.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(gles2_path, conflict_gles2)
        conflict_game.write_text(
            conflict_game.read_text(encoding="utf-8").replace(
                "GameRendererBackend::set_detailed_gpu_timing(",
                "GameRendererBackend::set_detailed_gpu_timing(\n            GameRendererBackend::set_detailed_gpu_timing(",
                1,
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)],
                                capture_output=True, text=True)
        require(failed.returncode != 0,
                "patcher must reject a duplicated installed Game::idle call")

    print("Game detailed GPU timing backend dispatch, WGPU parity, GLES2 no-op and idempotence: PASS")


if __name__ == "__main__":
    main()
