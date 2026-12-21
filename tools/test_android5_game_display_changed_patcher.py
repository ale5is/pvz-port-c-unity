from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-display-changed.py"
CHECKER = ROOT / "tools/check_android5_game_display_changed.py"
SOURCE = ROOT / "upstream/horizon-078"
GAME = "crates/horizon-client/src/game.rs"
GLES2 = "crates/horizon-client/src/android/gles2_game_backend.rs"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-display-change-") as temp:
        target = Path(temp)
        for relative in (GAME, GLES2):
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        red = subprocess.run([sys.executable, str(CHECKER), str(target)], capture_output=True, text=True)
        require(red.returncode != 0 and "backend-neutral display_changed" in red.stderr,
                "pristine concrete display-change callsite must fail the capability checker")
        print("TDD RED: concrete display-change callsite correctly fails the backend-neutral checker")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        subprocess.run([sys.executable, str(CHECKER), str(target)], check=True)
        game_path = target / GAME
        migrated = game_path.read_text(encoding="utf-8")
        require(migrated.count("GameRendererBackend::display_changed(renderer)") == 1,
                "exactly one display-change capability call must be installed")
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        require(game_path.read_text(encoding="utf-8") == migrated,
                "display-change patcher must be byte-idempotent")

        conflict = target / "conflict"
        shutil.copytree(target, conflict)
        conflict_game = conflict / GAME
        conflict_game.write_text(migrated.replace(
            "GameRendererBackend::display_changed(renderer)",
            "GameRendererBackend::display_changed(renderer)\n            && GameRendererBackend::display_changed(renderer)", 1), encoding="utf-8")
        failed = subprocess.run([sys.executable, str(PATCHER), str(conflict)], capture_output=True, text=True)
        require(failed.returncode != 0, "patcher must reject duplicated/ambiguous display-change callsites")

    print("Game display-change capability patcher TDD, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
