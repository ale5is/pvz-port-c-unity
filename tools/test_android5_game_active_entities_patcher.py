from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
BLOCK_ENTITY_ANIMS = ROOT / "upstream/horizon-078/crates/horizon-client/src/game/block_entity_anims.rs"
RENDER_TICK = ROOT / "upstream/horizon-078/crates/horizon-client/src/game/render_tick.rs"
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
        game_modules = game_path.parent / "game"
        game_modules.mkdir(parents=True, exist_ok=True)
        block_entity_anims_path = game_modules / "block_entity_anims.rs"
        render_tick_path = game_modules / "render_tick.rs"
        block_entity_anims_path.write_text(BLOCK_ENTITY_ANIMS.read_text(encoding="utf-8"), encoding="utf-8")
        render_tick_path.write_text(RENDER_TICK.read_text(encoding="utf-8"), encoding="utf-8")
        run(sys.executable, str(SLOT), str(root))
        run(sys.executable, str(SHADOW), str(root))
        stale_anims = block_entity_anims_path.read_text(encoding="utf-8")
        stale_ticks = render_tick_path.read_text(encoding="utf-8")
        if "let Some(r) = &self.renderer else {" not in stale_anims:
            raise SystemExit("Expected the block-entity animation WGPU-sidecar regression fixture")
        if "if let Some(r) = &self.renderer {" not in stale_ticks:
            raise SystemExit("Expected the campfire particle WGPU-sidecar regression fixture")
        print("TDD RED: block-entity animation and campfire particles still depend on the concrete WGPU owner")

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "concrete WGPU owner" not in red.stderr:
            raise SystemExit("TDD RED did not detect the concrete Game entity renderer")
        print("TDD RED: concrete entity-shadow and block-entity owners correctly fail the active-backend checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        migrated_anims = block_entity_anims_path.read_text(encoding="utf-8")
        migrated_ticks = render_tick_path.read_text(encoding="utf-8")
        campfire_start = migrated_ticks.find(
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {"
        )
        campfire_end = migrated_ticks.find("// SpellParticle.isCloseToScopingPlayer", campfire_start)
        campfire = migrated_ticks[campfire_start:campfire_end] if campfire_start >= 0 and campfire_end > campfire_start else ""
        if "std::iter::once(&block_entity)" not in campfire or "Vec<" in campfire:
            raise SystemExit("Campfire extraction must retain the allocation-free backend visitor")
        run(sys.executable, str(PATCHER), str(root))
        if (
            game_path.read_text(encoding="utf-8") != migrated
            or block_entity_anims_path.read_text(encoding="utf-8") != migrated_anims
            or render_tick_path.read_text(encoding="utf-8") != migrated_ticks
        ):
            raise SystemExit("Active entity patcher is not byte-idempotent across Game and tick modules")

        broken = root / "missing-block-entity-break-pass"
        broken_game = broken / "crates/horizon-client/src/game.rs"
        broken_game.parent.mkdir(parents=True, exist_ok=True)
        broken_game.write_text(
            migrated.replace('self.mark_stage(out.len(), "DESTROY");', "", 1),
            encoding="utf-8",
        )
        broken_modules = broken_game.parent / "game"
        broken_modules.mkdir(parents=True, exist_ok=True)
        (broken_modules / "block_entity_anims.rs").write_text(migrated_anims, encoding="utf-8")
        (broken_modules / "render_tick.rs").write_text(migrated_ticks, encoding="utf-8")
        red = run(sys.executable, str(CHECKER), str(broken), success=False)
        if "world DESTROY overlays must remain after PARTICLES" not in red.stderr:
            raise SystemExit("Block-entity checker did not detect the missing block-entity DESTROY marker")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {",
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) { if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {", 1), encoding="utf-8")
        conflict_anims = conflict / "crates/horizon-client/src/game/block_entity_anims.rs"
        conflict_ticks = conflict / "crates/horizon-client/src/game/render_tick.rs"
        conflict_anims.parent.mkdir(parents=True, exist_ok=True)
        conflict_anims.write_text(migrated_anims, encoding="utf-8")
        conflict_ticks.write_text(migrated_ticks.replace(
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {",
            "if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) { if let Some(r) = Self::game_backend_from(&self.renderer, &self.native_backend) {", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Game active-entity patcher TDD, vanilla/mod behavior, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
