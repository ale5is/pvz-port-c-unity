from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
SHADOW = ROOT / "patches/horizon-078/renderer-game-native-shadow.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-entities.py"
CHECKER = ROOT / "tools/check_android5_game_active_entities.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-entities-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        game_path.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))
        run(sys.executable, str(SHADOW), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "concrete WGPU owner" not in red.stderr:
            raise SystemExit("TDD RED did not detect the concrete Game entity renderer")
        print("TDD RED: concrete entity-shadow and block-entity owners correctly fail the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Active entity patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {",
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) { if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game active-entity patcher TDD, vanilla/mod behavior, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
