#!/usr/bin/env python3
"""Verify that the API-22 diagnostic enters native EGL before wgpu."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_gles2_probe.py <horizon-source-root>")
root = Path(sys.argv[1])
main = (root / "crates/horizon-client/src/android_main.rs").read_text(encoding="utf-8")
egl = (root / "crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
probe = (root / "crates/horizon-client/src/android/gles2_probe.rs").read_text(encoding="utf-8")
checks = {
    "Android main registers the native GLES2 probe": '#[path = "android/gles2_probe.rs"]\nmod gles2_probe;' in main,
    "Android main launches the probe rather than constructing Launcher/wgpu": "gles2_probe::Probe::default()" in main and "run_app(&mut probe)" in main and "let mut launcher = launcher::Launcher::new" not in main,
    "EGL owner is accessible to the probe": "pub(crate) struct EglOwner" in egl and "pub(crate) fn new(window: &Window)" in egl,
    "Probe creates an Android native window and EGL owner": "event_loop.create_window(attributes)" in probe and "EglOwner::new(&window)" in probe,
    "Probe clears and presents frames through native GLES2": "egl.begin_frame([0.025, 0.12, 0.24, 1.0])" in probe and ".present()" in probe,
    "Probe reports first successful frame": "PAVO_GLES2_PROBE_FIRST_FRAME_PRESENTED" in probe,
    "Probe handles native window suspend/resume": "egl.suspend()" in probe and "egl.resume(window)" in probe,
}
failed = [name for name, ok in checks.items() if not ok]
for name, ok in checks.items():
    print(("PASS: " if ok else "FAIL: ") + name)
if failed:
    raise SystemExit(1)
print("Native GLES2 probe bootstrap checks passed.")
