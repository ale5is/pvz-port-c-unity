from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
PATCHER = ROOT / "patches/horizon-078/renderer-game-active-world-icon.py"
CHECKER = ROOT / "tools/check_android5_game_active_world_icon.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-active-world-icon-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = SOURCE.read_text(encoding="utf-8")
        method_start = source.index("    fn tick_world_icon(&mut self) {")
        method_end = source.index("    fn render(&mut self) -> Result<bool> {", method_start)
        method = source[method_start:method_end]
        old_drawn = "horizon_render_api::RenderBackend::metrics(renderer).drawn_sections"
        old_pending = "horizon_render_api::RenderBackend::metrics(renderer).screenshot_pending"
        if method.count(old_drawn) != 1 or method.count(old_pending) != 1:
            raise SystemExit("Fixture must contain the exact pinned backend-metrics world-icon source")
        method = method.replace(old_drawn, "renderer.metrics().drawn_sections", 1)
        method = method.replace(old_pending, "renderer.metrics().screenshot_pending", 1)
        source = source[:method_start] + method + source[method_end:]
        game_path.write_text(source, encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "active backend exactly once" not in red.stderr:
            raise SystemExit("TDD RED did not detect the concrete world-icon renderer owner")
        print("TDD RED: concrete world-icon renderer owner correctly fails the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        method_start = migrated.index("    fn tick_world_icon(&mut self) {")
        method_end = migrated.index("    fn render(&mut self) -> Result<bool> {", method_start)
        method = migrated[method_start:method_end]
        metrics_end = method.index("        };\n        // countRenderedSections")
        retry_write = method.index("icon.last_attempt = Some(Instant::now());")
        mutable_backend = method.index("let Some(renderer) = self.game_backend_mut() else {")
        if not metrics_end < retry_write < mutable_backend:
            raise SystemExit("World-icon shared metrics borrow must end before retry mutation and mutable screenshot dispatch")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Active world-icon patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "let Some(renderer) = self.game_backend_mut() else {",
            "let Some(renderer) = self.game_backend_mut() else {\n            let _duplicate = self.game_backend_mut();", 1), encoding="utf-8")
        conflicting_source = conflict_game.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)
        if conflict_game.read_text(encoding="utf-8") != conflicting_source:
            raise SystemExit("Conflicting active-backend source was modified despite patcher rejection")

    # The full workflow runs renderer-game-dispatch.py before this patcher,
    # which expresses the same concrete WGPU metrics reads through the
    # RenderBackend trait. Exercise that exact CI source form as well as the
    # renderer.metrics() form above.
    with tempfile.TemporaryDirectory(prefix="android5-game-active-world-icon-trait-metrics-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        # The clean-upstream workflow's GameRendererBackend migration
        # intentionally discards the bool returned by request_screenshot.
        # Reproduce that exact post-patcher source form, not only the vendored
        # snapshot's already-dispatched no-let form.
        ci_original = SOURCE.read_text(encoding="utf-8")
        ci_source = ci_original.replace(
            "        horizon_render_api::RenderBackend::request_screenshot(\n",
            "        let _ = horizon_render_api::RenderBackend::request_screenshot(\n",
            1,
        )
        if ci_source == ci_original:
            raise SystemExit("CI fixture did not find the unique world-icon screenshot request")
        game_path.write_text(ci_source, encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))
        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "active backend exactly once" not in red.stderr:
            raise SystemExit("TDD RED did not detect the trait-metrics concrete world-icon owner")
        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Trait-metrics world-icon patcher is not byte-idempotent")

    print("Game active world-icon TDD, screenshot policy, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
