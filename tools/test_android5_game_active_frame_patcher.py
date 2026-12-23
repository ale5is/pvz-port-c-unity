from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT_PATCHER = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
SHADOW_PATCHER = ROOT / "patches/horizon-078/renderer-game-native-shadow.py"
DISPLAY_PATCHER = ROOT / "patches/horizon-078/renderer-game-display-changed.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-frame.py"
CHECKER = ROOT / "tools/check_android5_game_active_frame.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-frame-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = SOURCE.read_text(encoding="utf-8")
        source += "\n// fixture capability\npub(crate) trait GameRendererBackend {}\n"
        game_path.write_text(source, encoding="utf-8")
        run(sys.executable, str(SLOT_PATCHER), str(root))
        run(sys.executable, str(SHADOW_PATCHER), str(root))
        run(sys.executable, str(DISPLAY_PATCHER), str(root))
        display_lines = [line.strip() for line in game_path.read_text(encoding="utf-8").splitlines() if "display_changed(renderer)" in line]
        if not any("self.renderer.as_mut().is_some_and" in line for line in display_lines):
            raise SystemExit("Display-change prerequisite patcher did not preserve the concrete owner for active-frame migration: " + " | ".join(display_lines))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "still calls the concrete WGPU owner" not in red.stderr:
            raise SystemExit("TDD RED did not fail on concrete Game::render callsites")
        print("TDD RED: concrete Game frame callsites correctly fail the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        if (
            migrated.count("GameRendererBackend::camera_frustum(") != 1
            or "self.renderer.as_ref().map(|r| r.camera_frustum(" in migrated
            or "(bob * spin).to_cols_array_2d()" not in migrated
        ):
            raise SystemExit("Active Game frustum patch must replace the concrete WGPU call with one fixed-size active-backend matrix")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Active Game frame patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "GameRendererBackend::display_changed(renderer)",
            "GameRendererBackend::display_changed(renderer)\n                    || GameRendererBackend::display_changed(renderer)", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

        frustum_conflict = root / "frustum-conflict"
        frustum_game = frustum_conflict / "crates/horizon-client/src/game.rs"
        frustum_game.parent.mkdir(parents=True, exist_ok=True)
        frustum_call = "GameRendererBackend::camera_frustum("
        frustum_game.write_text(migrated.replace(frustum_call, frustum_call + "\n            GameRendererBackend::camera_frustum(", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(frustum_conflict), success=False)

    print("Game active-frame patcher TDD, WGPU fallback dispatch, active CPU frustum, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
