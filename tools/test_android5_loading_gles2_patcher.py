#!/usr/bin/env python3
"""Verify Loading/GLES2 and Game-owner patchers are idempotent together."""
from pathlib import Path
import difflib
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_loading_gles2_patcher.py <horizon-source-root>")

workspace = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]).resolve()
game = root / "crates/horizon-client/src/game.rs"
patchers = (
    workspace / "patches/horizon-078/renderer-loading-gles2.py",
    workspace / "patches/horizon-078/renderer-game-object.py",
)
if not game.is_file() or any(not path.is_file() for path in patchers):
    raise SystemExit("Missing Loading/Game source or migration patcher")

before = game.read_bytes()
for patcher in patchers:
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(
            f"{patcher.name} failed during idempotence replay:\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
after = game.read_bytes()
if after != before:
    before_text = before.decode("utf-8").splitlines(keepends=True)
    after_text = after.decode("utf-8").splitlines(keepends=True)
    diff = "".join(difflib.unified_diff(
        before_text, after_text, fromfile="before", tofile="after", n=3,
    ))
    raise SystemExit("Loading/GLES2 and Game-owner patcher replay changed generated game.rs:\n" + diff[:12000])

print("PASS: Loading/GLES2 and Game-owner patchers can be replayed without changing generated source.")
