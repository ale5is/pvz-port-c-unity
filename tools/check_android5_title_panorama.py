#!/usr/bin/env python3
"""Fail-closed checker for the generated Horizon Android GLES2 title panorama path."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from android5_title_panorama_contract import title_panorama_blockers

parser = argparse.ArgumentParser()
parser.add_argument("source_root", type=Path)
args = parser.parse_args()
blockers = title_panorama_blockers(args.source_root.resolve())
if blockers:
    for blocker in blockers:
        print("BLOCKED: " + blocker, file=sys.stderr)
    raise SystemExit(1)
print("PASS: GLES2 title panorama FFI, six-face resource recovery, Loading and Frame.title ordering.")