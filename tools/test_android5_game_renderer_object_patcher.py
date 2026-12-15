#!/usr/bin/env python3
"""Verify the Game object-owner patcher is byte-idempotent after installation."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-object.py"
FILES = (
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/game/options.rs",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def digest(root: Path) -> dict[str, str]:
    return {
        relative: hashlib.sha256((root / relative).read_bytes()).hexdigest()
        for relative in FILES
    }


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_android5_game_renderer_object_patcher.py <patched-horizon-source-root>")
    source_root = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="android5-game-renderer-object-") as temporary:
        fixture = Path(temporary) / "horizon-078"
        for relative in FILES:
            source = source_root / relative
            require(source.is_file(), "Missing Game renderer source: " + str(source))
            target = fixture / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        game = fixture / FILES[0]
        text = game.read_text(encoding="utf-8")
        require("renderer: Option<Box<dyn GameRendererBackend + 'a>>" in text,
                "Game must already own the object-safe event-thread backend slot")
        require("struct Loading {" in text and "renderer: Option<Renderer>" in text,
                "Loading must retain its separate concrete WGPU fallback")
        require("game.renderer = Some(Box::new(renderer));" in text,
                "Loading-to-Game fallback must be boxed at the Game backend boundary")
        require("impl ApplicationHandler for Game<'_> {" in text and "ApplicationHaimpl ApplicationHandler" not in text,
                "Game ApplicationHandler declaration must remain intact")
        for marker in (
            "GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())",
            "GameRendererBackend::queue_lods(renderer.as_mut(),",
            "GameRendererBackend::lod_detail_columns(renderer.as_ref())",
            "RenderBackend::metrics(r.as_ref())",
            "RenderBackend::resize(r.as_mut(),",
        ):
            require(marker in text, "Game boxed backend UFCS dispatch is missing " + marker)

        command = [sys.executable, str(PATCHER), str(fixture)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "Game renderer patcher failed on installed source: " + first.stdout + first.stderr)
        first_digest = digest(fixture)
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "Game renderer patcher failed on replay: " + second.stdout + second.stderr)
        require(first_digest == digest(fixture), "Game renderer patcher changed source on its second pass")

    print("Android 5 Game renderer object-slot patcher idempotence: PASS")


if __name__ == "__main__":
    main()
