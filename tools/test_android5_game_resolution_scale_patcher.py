from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-resolution-scale.py"
CHECKER = ROOT / "tools/check_android5_game_resolution_scale.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-resolution-scale-") as temp:
        target = Path(temp)
        files = (
            "crates/horizon-client/src/game.rs",
            "crates/horizon-client/src/game/startup_menu.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
        )
        for relative in files:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        patcher = target / "renderer-game-resolution-scale.py"
        shutil.copy2(PATCHER, patcher)
        game_path = target / files[0]
        menu_path = target / files[1]
        backend_path = target / files[2]

        pristine_game = game_path.read_text(encoding="utf-8")
        pristine_menu = menu_path.read_text(encoding="utf-8")
        pristine_backend = backend_path.read_text(encoding="utf-8")
        require("fn set_world_post(" not in pristine_game,
                "fixture must begin before the resolution-scale capability is installed")
        require("GameRendererBackend::set_world_post" not in pristine_menu,
                "fixture must begin with the concrete SetResolutionScale consumer")

        # TDD red phase: the contract checker must reject the unpatched source
        # before the installer is allowed to make the fixture green.
        red = subprocess.run(
            [sys.executable, str(CHECKER), str(target)],
            capture_output=True,
            text=True,
        )
        require(red.returncode != 0 and
                "Expected exactly one GameRendererBackend declaration" in red.stderr,
                "unpatched fixture must fail the resolution-scale contract checker")
        print("TDD RED: pristine SetResolutionScale source correctly fails the contract checker")

        subprocess.run([sys.executable, str(patcher), str(target)], check=True)
        migrated_game = game_path.read_text(encoding="utf-8")
        migrated_menu = menu_path.read_text(encoding="utf-8")
        migrated_backend = backend_path.read_text(encoding="utf-8")

        require(migrated_game.count("fn set_world_post(") == 2,
                "trait and WGPU adapter must both implement set_world_post")
        require("Renderer::set_world_post(self, scale, fxaa, taa, upscaling_ratio);\n        true" in migrated_game,
                "WGPU must forward the exact four world-post arguments and report applied")
        require("GLES2 has no WGPU world-post pipeline" in migrated_backend,
                "GLES2 must explicitly report unsupported world post-processing")
        require("""fn set_world_post(
        &mut self,
        _scale: f32,
        _fxaa: bool,
        _taa: bool,
        _upscaling_ratio: f32,
    ) -> bool {
        // GLES2 has no WGPU world-post pipeline; leave rendering unchanged.
        false
    }""" in migrated_backend,
                "GLES2 must be a truthful no-op and report not applied")

        action_start = migrated_menu.index("InGameMenuAction::SetResolutionScale(pct) => {")
        action_end = migrated_menu.index("\n                    InGameMenuAction::ToggleGameAnimations", action_start)
        action = migrated_menu[action_start:action_end]
        ordered = (
            "self.menu.controls.settings.resolution_scale_percent = clamped;",
            "self.settings.horizon.resolution_scale = clamped;",
            "self.settings.touch = self.menu.controls.settings.clone();",
            "GameRendererBackend::set_world_post(",
            "GameRendererBackend::invalidate_menu_blur(r);",
            "if changed {",
            "let _ = self.menu.controls.settings.save();",
            "self.save_menu_settings();",
        )
        positions = [action.find(marker) for marker in ordered]
        require(all(position >= 0 for position in positions) and positions == sorted(positions),
                "settings, backend attempt, blur invalidation and persistence order must remain unchanged")
        require("\n                        }\n                        if changed {" in action,
                "settings persistence must remain outside the optional renderer guard")
        require("does not support WGPU world post-processing" in action,
                "the caller must truthfully surface the unsupported capability result")

        # Re-running the patcher must be byte-for-byte idempotent on every output.
        before_second_run = {
            game_path: migrated_game,
            menu_path: migrated_menu,
            backend_path: migrated_backend,
        }
        subprocess.run([sys.executable, str(patcher), str(target)], check=True)
        for path, expected in before_second_run.items():
            require(path.read_text(encoding="utf-8") == expected,
                    "second patcher run changed an installed output: " + str(path))

        # The patcher must reject ambiguous source rather than partially write.
        conflict = target / "conflict"
        shutil.copytree(target, conflict, ignore=shutil.ignore_patterns("conflict"))
        conflict_game = conflict / files[0]
        conflict_game.write_text(
            conflict_game.read_text(encoding="utf-8") + "\n// conflicting capability anchor\n",
            encoding="utf-8",
        )
        # Existing installed state is accepted; duplicate method insertion is not.
        conflict_game.write_text(
            conflict_game.read_text(encoding="utf-8").replace(
                "fn set_world_post(", "fn set_world_post(\n    fn set_world_post(", 1,
            ),
            encoding="utf-8",
        )
        failed = subprocess.run([sys.executable, str(patcher), str(conflict)], capture_output=True)
        require(failed.returncode != 0, "patcher must reject duplicate capability declarations")

        # The pristine caller's persistence is outside the renderer-presence guard.
        require("self.save_menu_settings();" in pristine_menu,
                "pristine SetResolutionScale caller must retain menu settings persistence")
        require(pristine_backend.count("fn invalidate_menu_blur(&mut self)") == 1,
                "fixture must preserve the existing GLES2 blur invalidation capability")

    print("Game SetResolutionScale backend capability, truthful GLES2 fallback, persistence ordering and idempotence: PASS")


if __name__ == "__main__":
    main()
