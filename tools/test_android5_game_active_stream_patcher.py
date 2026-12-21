from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT_PATCHER = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-stream.py"
CHECKER = ROOT / "tools/check_android5_game_active_stream.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-stream-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = SOURCE.read_text(encoding="utf-8")
        source += "\n// fixture capability\npub(crate) trait GameRendererBackend {}\n"
        game_path.write_text(source, encoding="utf-8")
        run(sys.executable, str(SLOT_PATCHER), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "LOD distance" not in red.stderr:
            raise SystemExit("TDD RED did not fail on the concrete WGPU streaming consumers")
        print("TDD RED: concrete section/LOD/streaming owners correctly fail the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Active Game stream patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "self.game_backend().is_some()",
            "self.game_backend().is_some() || self.game_backend().is_some()", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game active-stream patcher TDD, WGPU parity, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
