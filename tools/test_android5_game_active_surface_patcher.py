from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-surface.py"
CHECKER = ROOT / "tools/check_android5_game_active_surface.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-surface-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = SOURCE.read_text(encoding="utf-8")
        event_end = source.index("    pub(super) fn shut_down(")
        source = source[:event_end] + (
            '        let _adapter = self.renderer.as_ref().map(|r| r.adapter_name());\n'
            '        let _backend = self.renderer.as_ref().map(|r| r.backend_name());\n'
        ) + source[event_end:]
        game_path.write_text(source, encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "accesses the concrete renderer directly" not in red.stderr:
            raise SystemExit("TDD RED did not detect the concrete Game surface owner")
        print("TDD RED: concrete Android Game surface lifecycle correctly fails the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        if "self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)" not in migrated:
            raise SystemExit("Active surface patcher did not block queued redraws while surface is lost")
        if "self.backgrounded || self.surface_lost || Self::game_backend_from(&self.renderer, &self.native_backend).is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))" not in migrated:
            raise SystemExit("Active surface patcher did not block Game idle while surface is lost")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Active surface patcher is not byte-idempotent")

        capability = root / "capability"
        capability_game = capability / "crates/horizon-client/src/game.rs"
        capability_game.parent.mkdir(parents=True, exist_ok=True)
        capability_game.write_text(source.replace(
            "self.renderer.as_ref().is_some_and(|r| horizon_render_api::RenderBackend::metrics(r).suspended)",
            "self.renderer.as_ref().is_some_and(|r| horizon_render_api::RenderBackend::is_suspended(r))", 1), encoding="utf-8")
        run(sys.executable, str(SLOT), str(capability))
        run(sys.executable, str(PATCHER), str(capability))
        run(sys.executable, str(CHECKER), str(capability))

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "RenderBackend::suspend_surface(renderer);",
            "RenderBackend::suspend_surface(renderer); RenderBackend::suspend_surface(renderer);", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game active-surface patcher TDD, lifecycle preservation, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
