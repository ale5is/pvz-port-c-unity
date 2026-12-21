#!/usr/bin/env python3
"""Keep the generated FrameFamily migration before checks that require it."""
from pathlib import Path


workflow = (
    Path(__file__).resolve().parents[1]
    / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
)
source = workflow.read_text(encoding="utf-8")
start = "      - name: Compose frame and terrain into one game backend\n"
end = "      - name: Compose the event-thread native Game backend contract\n"
if source.count(start) != 1 or source.count(end) != 1:
    raise SystemExit("FAIL: could not uniquely locate the unified-backend workflow step")
step = source.split(start, 1)[1].split(end, 1)[0]

commands = (
    "patches/horizon-078/renderer-unified-backend.py",
    "patches/horizon-078/renderer-frame-family-neutral.py",
    "tools/check_android5_unified_backend.py",
    "patches/horizon-078/renderer-unified-lod-backend.py",
    "tools/check_android5_unified_lod_backend.py",
    "tools/check_android5_frame_family_neutral.py",
)
positions = []
for command in commands:
    marker = "python3 " + command
    if step.count(marker) != 1:
        raise SystemExit("FAIL: expected exactly one workflow command: " + marker)
    positions.append(step.index(marker))

if positions != sorted(positions):
    raise SystemExit(
        "FAIL: FrameFamily extraction and validation are out of order: "
        + repr(dict(zip(commands, positions)))
    )

print("PASS: the backend is composed, FrameFamily is moved to the CPU module, then backend checks run.")
