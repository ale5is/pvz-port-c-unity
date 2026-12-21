from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-native-shadow.py"
CHECKER = ROOT / "tools/check_android5_game_native_shadow.py"
SOURCE = ROOT / "upstream/horizon-078"
RELATIVE = "crates/horizon-client/src/game.rs"
GLES2_RELATIVE = "crates/horizon-client/src/android/gles2_game_backend.rs"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-native-shadow-") as temp:
        target = Path(temp)
        game_path = target / RELATIVE
        game_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / RELATIVE, game_path)
        gles2_path = target / GLES2_RELATIVE
        gles2_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / GLES2_RELATIVE, gles2_path)

        red = subprocess.run([sys.executable, str(CHECKER), str(target)], capture_output=True, text=True)
        require(red.returncode != 0 and "backend-neutral native_shadow" in red.stderr,
                "pristine concrete entity-shadow callsite must fail the new capability checker")
        print("TDD RED: concrete WGPU entity-shadow callsite correctly fails the backend-neutral checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        migrated = game_path.read_text(encoding="utf-8")
        require(migrated.count("GameRendererBackend::native_shadow(renderer)") == 1,
                "exactly one entity-shadow capability call must be installed")
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        require(game_path.read_text(encoding="utf-8") == migrated,
                "native-shadow patcher must be byte-idempotent")

        # The later active-entities patcher moves this same capability query
        # from the intermediate concrete sidecar to the active dual-owner slot.
        active_target = target / "active-backend"
        shutil.copytree(target, active_target)
        active_game = active_target / RELATIVE
        active_game.write_text(migrated.replace(
            "self.renderer.as_ref().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))",
            "self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))", 1),
            encoding="utf-8")
        subprocess.run([sys.executable, str(CHECKER), str(active_target)], check=True)

        conflict = target / "conflict"
        shutil.copytree(target, conflict)
        conflict_game = conflict / RELATIVE
        conflict_game.write_text(migrated.replace(
            "GameRendererBackend::native_shadow(renderer)",
            "GameRendererBackend::native_shadow(renderer)\n            && GameRendererBackend::native_shadow(renderer)", 1), encoding="utf-8")
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)], capture_output=True, text=True)
        require(failed.returncode != 0, "patcher must reject duplicated/ambiguous native-shadow callsites")

    print("Game native-shadow capability patcher TDD, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
