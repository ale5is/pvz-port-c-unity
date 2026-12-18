#!/usr/bin/env python3
"""Exercise the Game trait-object migration and its idempotent rerun."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
patcher = repo / "patches/horizon-078/renderer-game-trait-object.py"
source_root = repo / "upstream/horizon-078"

with tempfile.TemporaryDirectory(prefix="android5-game-trait-object-") as temporary:
    temp = Path(temporary)
    horizon = temp / "horizon-078"
    patch_dir = temp / "patches/horizon-078"
    game_path = horizon / "crates/horizon-client/src/game.rs"
    backend_path = horizon / "crates/horizon-client/src/android/gles2_game_backend.rs"
    game_path.parent.mkdir(parents=True)
    backend_path.parent.mkdir(parents=True)
    patch_dir.mkdir(parents=True)
    (patch_dir / "game").mkdir()
    shutil.copy2(source_root / "crates/horizon-client/src/game.rs", game_path)
    shutil.copy2(source_root / "crates/horizon-client/src/android/gles2_game_backend.rs", backend_path)
    for relative in (
        "loading_finish_backend.rs",
        "renderer_for_backend.rs",
        "gles2_game_backend.rs",
    ):
        shutil.copy2(repo / "patches/horizon-078/game" / relative, patch_dir / "game" / relative)
    shutil.copy2(patcher, patch_dir / patcher.name)

    original = game_path.read_text(encoding="utf-8")
    if original.count("renderer: Option<Box<dyn GameRendererBackend>>,") != 1:
        raise SystemExit("fixture must start with exactly one Game trait-object owner")
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    migrated = game_path.read_text(encoding="utf-8")
    if migrated != original:
        raise SystemExit("patcher changed an already-migrated Game source")
    if "Gles2GameBackend::new(runtime, window.clone())" not in migrated:
        raise SystemExit("patcher lost the native GLES2 Loading handoff")
    if "GameRendererBackend::recreate(" not in migrated:
        raise SystemExit("patcher lost backend-specific window recreation")

    before_second_run = migrated
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    if game_path.read_text(encoding="utf-8") != before_second_run:
        raise SystemExit("second patcher run changed the already-migrated Game source")

print("Android 5 Game trait-object patcher conversion and idempotence: PASS")
