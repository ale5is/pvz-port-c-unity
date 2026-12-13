#!/usr/bin/env python3
"""Verify Launcher/Loading EGL handoff patcher replay is byte-for-byte stable."""
from pathlib import Path
import difflib
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_launcher_gles2_handoff.py <horizon-source-root>")

workspace = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]).resolve()
relative_files = (
    "crates/horizon-client/src/android/launcher.rs",
    "crates/horizon-client/src/android/launcher_pages.rs",
    "crates/horizon-client/src/android/game_launch.rs",
    "crates/horizon-client/src/game.rs",
)
paths = [root / relative for relative in relative_files]
patchers = (
    workspace / "patches/horizon-078/launcher-gles2-ui.py",
    workspace / "patches/horizon-078/launcher-gles2-runtime-handoff.py",
)
if any(not path.is_file() for path in paths) or any(not patcher.is_file() for patcher in patchers):
    raise SystemExit("Missing Launcher/Loading source or runtime handoff patcher")

for patcher in patchers:
    before = [path.read_bytes() for path in paths]
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(f"{patcher.name} replay failed:\n{result.stdout}\n{result.stderr}")
    after = [path.read_bytes() for path in paths]
    if after != before:
        chunks = []
        for path, old, new in zip(paths, before, after):
            if old != new:
                chunks.append("".join(difflib.unified_diff(
                    old.decode("utf-8").splitlines(keepends=True),
                    new.decode("utf-8").splitlines(keepends=True),
                    fromfile=str(path) + ":before",
                    tofile=str(path) + ":after",
                    n=2,
                )))
        raise SystemExit(f"{patcher.name} replay changed generated source:\n" + "\n".join(chunks)[:12000])

print("PASS: Launcher UI and Launcher/Loading EGL Runtime handoff patchers are idempotent.")
