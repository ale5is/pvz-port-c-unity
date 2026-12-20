from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
PATCHER = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
CHECKER = ROOT / "tools/check_android5_game_native_slot.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-native-slot-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = SOURCE.read_text(encoding="utf-8")
        source += "\n// fixture capability\npub(crate) trait GameRendererBackend {}\n"
        game_path.write_text(source, encoding="utf-8")

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "separate native backend slot" not in red.stderr:
            raise SystemExit("TDD RED did not fail on the concrete-only Game owner")
        print("TDD RED: concrete-only Game owner correctly fails the dual-slot checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Native Game slot patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_file = conflict / "crates/horizon-client/src/game.rs"
        conflict_file.parent.mkdir(parents=True, exist_ok=True)
        conflict_file.write_text(migrated.replace(
            "native_backend: Option<Box<dyn GameRendererBackend>>,",
            "native_backend: Option<Box<dyn GameRendererBackend>>,\n    native_backend: Option<Box<dyn GameRendererBackend>>,", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game native-slot patcher TDD, WGPU service preservation, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
