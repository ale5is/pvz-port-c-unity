from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-desktop-wgpu-fallback.py"
CHECKER = ROOT / "tools/check_android5_game_desktop_wgpu_fallback.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-desktop-wgpu-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        game_path.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "not restricted to desktop" not in red.stderr:
            raise SystemExit("TDD RED did not detect the Android-capable WGPU factory")
        print("TDD RED: unguarded WGPU Game factory correctly fails the desktop-only checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Desktop WGPU fallback patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "Android Game cannot construct a WGPU renderer",
            "Android Game cannot construct a WGPU renderer Android Game cannot construct a WGPU renderer", 1),
            encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game desktop WGPU preservation, Android fail-closed fallback, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
