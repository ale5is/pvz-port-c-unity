from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
PATCHER = ROOT / "patches/horizon-078/renderer-loading-android-gles2-only.py"
CHECKER = ROOT / "tools/check_android5_loading_android_gles2_only.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-loading-gles2-only-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        game_path.write_text(SOURCE.read_text(encoding="utf-8"), encoding="utf-8")

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "reject all WGPU renderer owners/jobs" not in red.stderr:
            raise SystemExit("TDD RED did not detect the missing Android WGPU-owner guard")
        print("TDD RED: Android Loading WGPU owner path correctly fails the guard checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Android GLES2-only Loading patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(
            migrated.replace(
                "if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {",
                "if self.renderer.is_some() || self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {",
                1,
            ),
            encoding="utf-8",
        )
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Android Loading GLES2-only TDD, unsupported-mode rejection, desktop WGPU preservation and idempotence: PASS")


if __name__ == "__main__":
    main()
