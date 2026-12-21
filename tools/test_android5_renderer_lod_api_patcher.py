#!/usr/bin/env python3
"""Verify renderer-lod-api repairs repeated state blocks and is idempotent."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-lod-api.py"
RELATIVE = (
    "crates/horizon-render-types/src/lib.rs",
    "crates/horizon-render-api/src/lib.rs",
    "crates/horizon-client-render/src/gfx.rs",
    "crates/horizon-client/src/game.rs",
)
FIELD_BLOCK = (
    "    /// Native LOD operations awaiting queue capacity or backend recovery.\n"
    "    pending_lod_queue: Option<GameLodQueueFailure>,\n"
    "    /// Retry a failed far-terrain clear before accepting new tiles.\n"
    "    pending_lod_clear: bool,\n"
    "    /// Column removals deferred until the GLES2 surface is available.\n"
    "    pending_column_evictions: horizon_client::fast_hash::FxHashSet<(i32, i32)>,\n"
)
INIT_BLOCK = (
    "            pending_lod_queue: None,\n"
    "            pending_lod_clear: false,\n"
    "            pending_column_evictions: Default::default(),\n"
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def snapshot(root: Path) -> dict[str, str]:
    return {
        item: hashlib.sha256((root / item).read_bytes()).hexdigest()
        for item in RELATIVE
    }


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_android5_renderer_lod_api_patcher.py <patched-horizon-source-root>")
    source_root = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="android5-renderer-lod-api-") as temporary:
        fixture = Path(temporary) / "horizon-078"
        for item in RELATIVE:
            source = source_root / item
            require(source.is_file(), "Missing patched source for LOD replay: " + str(source))
            target = fixture / item
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        game = fixture / RELATIVE[-1]
        text = game.read_text(encoding="utf-8")
        struct_start = text.find("struct Game<'a> {")
        struct_end = text.find("\n}", struct_start)
        require(struct_start >= 0 and struct_end > struct_start, "Could not isolate Game struct in fixture")
        require(text.count(FIELD_BLOCK) == 1, "Source must contain one canonical Game LOD field block before corruption")
        require(text.count(INIT_BLOCK) == 1, "Source must contain one canonical Game LOD initializer before corruption")

        struct = text[struct_start:struct_end]
        struct = struct.replace(FIELD_BLOCK, FIELD_BLOCK * 4, 1)
        text = text[:struct_start] + struct + text[struct_end:]
        text = text.replace(INIT_BLOCK, INIT_BLOCK * 4, 1)
        game.write_text(text, encoding="utf-8")

        command = [sys.executable, str(PATCHER), str(fixture)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "LOD patcher could not repair duplicate state: " + first.stdout + first.stderr)
        repaired = game.read_text(encoding="utf-8")
        require(repaired.count(FIELD_BLOCK) == 1, "LOD patcher did not normalize Game fields to one block")
        require(repaired.count(INIT_BLOCK) == 1, "LOD patcher did not normalize Game initialization to one block")

        first_snapshot = snapshot(fixture)
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "LOD patcher failed on its second pass: " + second.stdout + second.stderr)
        require(first_snapshot == snapshot(fixture), "LOD patcher is not byte-idempotent on its second pass")

    print("Android 5 renderer LOD API duplicate repair/idempotence: PASS")


if __name__ == "__main__":
    main()
