#!/usr/bin/env python3
"""Fail closed on unsafe EGL suspend behavior after unbind/context-loss errors."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_gles2_egl_suspend_context_loss.py <native-cpp-root>")

source = (Path(sys.argv[1]).resolve() / "horizon_egl_owner.cpp").read_text(encoding="utf-8")
code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)

start = code.find('extern "C" int pavo_egl_suspend(')
end = code.find('extern "C" int pavo_egl_resume(', start)
if start < 0 or end < 0:
    raise SystemExit("BLOCKED: cannot isolate pavo_egl_suspend()")
suspend = code[start:end]

def position(pattern, label):
    match = re.search(pattern, suspend, re.S)
    if not match:
        raise SystemExit("BLOCKED: suspend() missing " + label)
    return match.start()

unbind = position(
    r"eglMakeCurrent\(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT\)\s*!=\s*EGL_TRUE",
    "checked EGL unbind",
)
error = position(r"const EGLint error = eglGetError\(\);", "captured EGL unbind error")
context_lost = position(r"if\s*\(error == EGL_CONTEXT_LOST\)", "EGL_CONTEXT_LOST branch")
invalidate = position(r" invalidate_lost_context\(owner\);", "lost-context invalidation")
other_error = position(r"set_error\(owner, \"eglMakeCurrent during suspend\", error\);", "non-context-loss diagnostic")
fail_return = position(r"set_error\\(owner, \\"eglMakeCurrent during suspend\\", error\\);\\s*return 0;", "failure return for an unsafe unbind")
destroy_surface = position(r"eglDestroySurface\(owner->display, owner->surface\)", "surface destruction")
release_window = position(r"ANativeWindow_release\(owner->window\)", "native-window release")
success = position(r"return 1;", "successful suspended state")

if not (unbind < error < context_lost < invalidate < destroy_surface < release_window < success):
    raise SystemExit("BLOCKED: suspend ordering must invalidate lost context before releasing surface/window")
if not (context_lost < other_error < fail_return < destroy_surface):
    raise SystemExit("BLOCKED: non-context-loss unbind failure must retain surface and native-window ownership")
if "owner->surface = EGL_NO_SURFACE;" not in suspend:
    raise SystemExit("BLOCKED: destroyed EGL surface handle must be cleared")
if "owner->window = nullptr;" not in suspend:
    raise SystemExit("BLOCKED: released ANativeWindow handle must be cleared")
if "eglDestroySurface(owner->display, owner->surface) != EGL_TRUE" not in suspend:
    raise SystemExit("BLOCKED: surface destruction failure must not be silently ignored")

resume = code[end:code.find('extern "C" int pavo_egl_resize(', end)]
if "if (context_recreated) ++owner->context_generation;" not in resume:
    raise SystemExit("BLOCKED: recreated EGL context must advance its generation on resume")

print("PASS: suspend preserves ownership on ordinary unbind failure, invalidates EGL_CONTEXT_LOST, and releases window resources in order.")
