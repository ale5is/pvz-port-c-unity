#!/usr/bin/env python3
"""Replay the native LOD cutout patcher twice against generated-source fixtures."""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path, help="unpatched generated Horizon source root")
args = parser.parse_args()
root = args.source.resolve()
repo = Path(__file__).resolve().parents[1]
patcher = repo / "patches/horizon-078/gles2-native-lod-cutout.py"
checker = repo / "tools/check_android5_gles2_lod_cutout.py"
relative = [
    "crates/horizon-client/src/android/gles2_egl.rs",
    "crates/horizon-client/src/android/gles2_game_backend.rs",
    "crates/horizon-android/gles2_native.rs",
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.h",
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.h",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp",
]

with tempfile.TemporaryDirectory(prefix="android5-lod-cutout-") as temporary:
    fixture = Path(temporary) / "horizon-078"
    for item in relative:
        source = root / item
        if not source.is_file():
            raise SystemExit(f"Missing fixture source: {source}")
        target = fixture / item
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for _ in range(2):
        if _ == 0:
            subprocess.run([sys.executable, str(patcher), str(fixture)], check=True)
            snapshot = {item: (fixture / item).read_bytes() for item in relative}
        else:
            subprocess.run([sys.executable, str(patcher), str(fixture)], check=True)
            changed = [item for item in relative if (fixture / item).read_bytes() != snapshot[item]]
            if changed:
                raise SystemExit(f"Cutout patcher replay is not byte-identical: {changed}")
    subprocess.run([sys.executable, str(checker), str(fixture)], check=True)
    # A second checker run catches accidental fixture mutation by validation.
    subprocess.run([sys.executable, str(checker), str(fixture)], check=True)

print("Android 5 GLES2 native LOD cutout patcher fixture/idempotence: OK")
