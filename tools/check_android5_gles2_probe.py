#!/usr/bin/env python3
"""Verify normal API-22 startup uses the GLES2 launcher and the probe is opt-in."""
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
    "Probe is only selected by an explicit private diagnostic marker": 'home.join(".pavo-gles2-probe").is_file()' in main and "events.run_app(&mut probe)" in main,
    "Normal Android startup constructs the native launcher": "let mut launcher = launcher::Launcher::new(home.clone());" in main and "events.run_app(&mut launcher)" in main,
    "EGL owner is accessible to the probe": "pub(crate) struct EglOwner" in egl and "pub(crate) fn new(window: &Window)" in egl,
    "Probe creates an Android native window and EGL owner": "event_loop.create_window(attributes)" in probe and "EglOwner::new(&window)" in probe,
    "Probe clears and presents frames through native GLES2": "egl.begin_frame([0.025, 0.12, 0.24, 1.0])" in probe and ".present()" in probe,
    "Probe reports first successful frame": "PAVO_GLES2_PROBE_FIRST_FRAME_PRESENTED" in probe,
    "Probe handles native window suspend/resume": "egl.suspend()" in probe and "egl.resume(window)" in probe,
}
catalog = (root / "crates/horizon-client/src/android/catalog.rs").read_text(encoding="utf-8")
launcher = (root / "crates/horizon-client/src/android/launcher.rs").read_text(encoding="utf-8")
checks.update({
    "Android 5 low-memory builds force the GLES2 launcher renderer": 'if cfg!(feature = "android5-low-memory") {\n            config.renderer = RendererMode::OpenGl;' in catalog,
    "Legacy GPU batching cannot override the Android 5 GLES2 renderer": 'if !cfg!(feature = "android5-low-memory") && value.get("renderer").is_none()' in catalog,
    "Vulkan crash recovery is disabled for the Android 5 GLES2 launcher": 'if !cfg!(feature = "android5-low-memory")\n            && horizon_client::android_runtime::graphics_startup::recover(&home)' in launcher,
})
failed = [name for name, ok in checks.items() if not ok]
for name, ok in checks.items():
    print(("PASS: " if ok else "FAIL: ") + name)
if failed:
    raise SystemExit(1)
print("Native GLES2 launcher/probe bootstrap checks passed.")
