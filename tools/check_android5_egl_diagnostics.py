#!/usr/bin/env python3
"""Check that native EGL startup reports actionable driver information."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_egl_diagnostics.py <repository-root>")
root = Path(sys.argv[1])
source = (root / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp").read_text(encoding="utf-8")
markers = (
    "#include <android/log.h>",
    '__android_log_print(ANDROID_LOG_ERROR, "PavoEGL"',
    'owner->error = "No compatible GLES2 window config (RGBA8888, RGB888 or RGB565)";',
    "const EGLint rgba8888_attributes[]",
    "const EGLint rgb888_attributes[]",
    "const EGLint rgb565_attributes[]",
    "const auto choose_config =",
    "choose_config(rgba8888_attributes, &config_error)",
    "choose_config(rgb888_attributes, &config_error)",
    "choose_config(rgb565_attributes, &config_error)",
    "ANativeWindow_setBuffersGeometry(owner->window, 0, 0, format)",
    "Selected ES2 config: red=%d green=%d blue=%d alpha=%d depth=%d",
    "EGL ready: version=%s GLES vendor=%s renderer=%s version=%s surface=%dx%d",
    "eglQueryString(owner->display, EGL_VERSION)",
    "glGetString(GL_RENDERER)",
)
missing = [marker for marker in markers if marker not in source]
for marker in markers:
    print(("PASS: " if marker in source else "FAIL: ") + marker)
if missing:
    raise SystemExit(1)
print("Native EGL diagnostics checks passed.")
