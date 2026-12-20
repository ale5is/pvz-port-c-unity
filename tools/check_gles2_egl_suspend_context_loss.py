#!/usr/bin/env python3
"""Fail closed on unsafe EGL suspend, release and teardown after EGL errors."""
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

def position(pattern, label, start=0):
    match = re.search(pattern, suspend[start:], re.S)
    if not match:
        raise SystemExit("BLOCKED: suspend() missing " + label)
    return start + match.start()

context_check = position(r"eglGetCurrentContext\(\) != owner->context", "owner EGL context-current check")
make_current = position(
    r"eglMakeCurrent\(owner->display, owner->surface, owner->surface, owner->context\)\s*!=\s*EGL_TRUE",
    "owner EGL context rebind before drain",
)
drain = position(r"glFinish\(\);", "one-shot GLES command drain")
unbind = position(
    r"eglMakeCurrent\(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT\)\s*!=\s*EGL_TRUE",
    "checked EGL unbind",
)
error = position(r"const EGLint error = eglGetError\(\);", "captured EGL unbind error", unbind)
context_lost = position(r"if\s*\(error == EGL_CONTEXT_LOST\)", "EGL_CONTEXT_LOST branch", unbind)
invalidate = position(r"if\s*\(!invalidate_lost_context\(owner\)\)\s*return 0;", "lost-context invalidation", context_lost)
other_error = position(r"else\s*\{[\s\S]*?set_error\(owner, \"eglMakeCurrent during suspend\", error\);", "non-context-loss diagnostic branch", unbind)
fail_return = position(r"set_error\(owner, \"eglMakeCurrent during suspend\", error\);\s*return 0;", "failure return for an unsafe unbind", other_error)
destroy_surface = position(r"eglDestroySurface\(owner->display, owner->surface\)", "surface destruction", unbind)
release_window = position(r"ANativeWindow_release\(owner->window\)", "native-window release", destroy_surface)
success = position(r"return 1;", "successful suspended state", release_window)

if not (context_check < make_current < drain < unbind < error < context_lost < invalidate < destroy_surface < release_window < success):
    raise SystemExit("BLOCKED: suspend ordering must invalidate lost context before releasing surface/window")
pre_drain_error = position(r"const EGLint error = eglGetError\(\);", "captured EGL rebind error", make_current)
pre_drain_lost = position(r"if\s*\(error == EGL_CONTEXT_LOST\)", "pre-drain EGL_CONTEXT_LOST branch", pre_drain_error)
pre_drain_invalidate = position(r"if\s*\(!invalidate_lost_context\(owner\)\)\s*return 0;", "pre-drain lost-context invalidation", pre_drain_lost)
if not (make_current < pre_drain_error < pre_drain_lost < pre_drain_invalidate < drain < unbind):
    raise SystemExit("BLOCKED: failed pre-drain context rebind must invalidate a lost context before unbind")
if suspend.count("glFinish();") != 1:
    raise SystemExit("BLOCKED: suspend must perform exactly one lifecycle-only GLES drain")
if not (context_lost < other_error < fail_return < destroy_surface):
    raise SystemExit("BLOCKED: non-context-loss unbind failure must retain surface and native-window ownership")
if "owner->surface = EGL_NO_SURFACE;" not in suspend:
    raise SystemExit("BLOCKED: destroyed EGL surface handle must be cleared")
if "owner->window = nullptr;" not in suspend:
    raise SystemExit("BLOCKED: released ANativeWindow handle must be cleared")
if "eglDestroySurface(owner->display, owner->surface) != EGL_TRUE" not in suspend:
    raise SystemExit("BLOCKED: surface destruction failure must not be silently ignored")

swap_start = code.find('extern "C" int pavo_egl_swap(')
swap_end = code.find('extern "C" void pavo_egl_destroy(', swap_start)
if swap_start < 0 or swap_end < 0 or "glFinish()" in code[swap_start:swap_end]:
    raise SystemExit("BLOCKED: GLES drain must remain outside the per-frame swap path")

teardown_start = code.find("bool teardown(PavoEglOwner* owner) {")
teardown_end = code.find("void discard_failed_creation(", teardown_start)
if teardown_start < 0 or teardown_end < 0:
    raise SystemExit("BLOCKED: native EGL teardown function is missing")
teardown = code[teardown_start:teardown_end]
teardown_drain = teardown.find("glFinish();")
teardown_unbind = teardown.find("eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)")
if (teardown.count("glFinish();") != 1 or teardown_drain < 0 or teardown_unbind < 0
        or teardown_drain > teardown_unbind
        or "owner->context != EGL_NO_CONTEXT" not in teardown
        or "owner->surface != EGL_NO_SURFACE" not in teardown
        or "eglGetCurrentContext() == owner->context" not in teardown):
    raise SystemExit("BLOCKED: EGL teardown must drain once only when its context/surface are current, before unbind/destroy")

resume = code[end:code.find('extern "C" int pavo_egl_resize(', end)]
if "if (context_recreated && !advance_context_generation(owner))" not in resume or "++owner->context_generation;" not in code:
    raise SystemExit("BLOCKED: recreated EGL context must advance its generation on resume")

release_start = code.find("bool release_window_surface(PavoEglOwner* owner)")
release_end = code.find("\n}", release_start)
if release_start < 0 or release_end < 0:
    raise SystemExit("BLOCKED: cannot isolate release_window_surface()")
release = code[release_start:release_end]
unbind = release.find("eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE")
error = release.find("const EGLint error = eglGetError();")
lost = release.find("if (error != EGL_CONTEXT_LOST)")
invalidate = release.find("if (!invalidate_lost_context(owner)) return false;")
destroy = release.find("eglDestroySurface(owner->display, owner->surface) != EGL_TRUE")
clear_surface = release.find("owner->surface = EGL_NO_SURFACE;")
release_window = release.find("ANativeWindow_release(owner->window);")
clear_window = release.find("owner->window = nullptr;")
success = release.find("return true;")
if not (unbind < error < lost < invalidate < destroy < clear_surface < release_window < clear_window < success):
    raise SystemExit("BLOCKED: release_window_surface() must unbind or invalidate a lost context before releasing the surface/window")
if "set_error(owner, \"eglMakeCurrent while releasing window surface\", error);" not in release:
    raise SystemExit("BLOCKED: ordinary EGL unbind failure must preserve ownership and record its error")
if "fail(owner, \"eglDestroySurface while releasing window surface\");" not in release:
    raise SystemExit("BLOCKED: failed EGL surface destruction must preserve the native window reference")
if "return false;" not in release:
    raise SystemExit("BLOCKED: release failure must be reported to its caller")

teardown_start = code.find("bool teardown(PavoEglOwner* owner)")
teardown_end = code.find("\n}", teardown_start)
if teardown_start < 0 or teardown_end < 0:
    raise SystemExit("BLOCKED: cannot isolate teardown()")
teardown = code[teardown_start:teardown_end]
ordered = (
    "eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE",
    "const EGLint error = eglGetError();",
    "if (error == EGL_CONTEXT_LOST)",
    "if (!invalidate_lost_context(owner)) return false;",
    "set_error(owner, \"eglMakeCurrent during teardown\", error);\n                    return false;",
    "eglDestroySurface(owner->display, owner->surface) != EGL_TRUE",
    "owner->surface = EGL_NO_SURFACE;",
    "eglDestroyContext(owner->display, owner->context) != EGL_TRUE",
    "owner->context = EGL_NO_CONTEXT;",
    "eglTerminate(owner->display) != EGL_TRUE",
    "owner->display = EGL_NO_DISPLAY;",
    "ANativeWindow_release(owner->window);",
    "owner->window = nullptr;",
    "owner->error.clear();\n    return true;",
)
positions = [teardown.find(marker) for marker in ordered]
if any(position < 0 for position in positions) or positions != sorted(positions):
    raise SystemExit("BLOCKED: teardown must check and order unbind, surface, context, display and window release")
if "bool display_initialized = false;" not in code:
    raise SystemExit("BLOCKED: EGL owner must distinguish acquired display from initialized display")
if "owner->display_initialized = true;" not in code[code.find("eglInitialize(owner->display"):code.find("const EGLint attributes[]")]:
    raise SystemExit("BLOCKED: successful eglInitialize must be recorded before later cleanup")
if "if (owner->display_initialized)" not in teardown:
    raise SystemExit("BLOCKED: teardown must not call eglTerminate for a display whose initialization failed")
if "owner->display_initialized = false;" not in teardown:
    raise SystemExit("BLOCKED: successful eglTerminate must clear initialized-display ownership")
if "EGL surface or context exists without an initialized display" not in teardown:
    raise SystemExit("BLOCKED: inconsistent EGL display/resource ownership must fail closed")

for operation in ("eglDestroySurface during teardown", "eglDestroyContext during teardown", "eglTerminate during teardown"):
    if f'fail(owner, "{operation}");' not in teardown:
        raise SystemExit("BLOCKED: teardown does not report " + operation)
if code.count("discard_failed_creation(owner); return nullptr;") != 8:
    raise SystemExit("BLOCKED: all create failure paths must preserve EGL owner after failed teardown")
failed_cleanup_start = code.find("void discard_failed_creation(PavoEglOwner* owner)")
failed_cleanup_end = code.find("\n}", failed_cleanup_start)
failed_cleanup = code[failed_cleanup_start:failed_cleanup_end]
if "if (!teardown(owner))" not in failed_cleanup or "delete owner;" not in failed_cleanup:
    raise SystemExit("BLOCKED: failed-create cleanup must delete only after successful teardown")
if "Preserving EGL owner after initialization cleanup failure" not in failed_cleanup:
    raise SystemExit("BLOCKED: failed-create teardown leaks must be logged")
catch_start = code.find("} catch (...) {")
catch_end = code.find("\n}", catch_start)
if catch_start < 0 or catch_end < 0 or "discard_failed_creation(owner);" not in code[catch_start:catch_end]:
    raise SystemExit("BLOCKED: exception cleanup must preserve EGL owner on teardown failure")
destroy_start = code.find('extern "C" void pavo_egl_destroy(')
destroy_end = code.find('\n}', destroy_start)
destroy_fn = code[destroy_start:destroy_end]
if "if (!teardown(owner)) {" not in destroy_fn or "delete owner;" not in destroy_fn:
    raise SystemExit("BLOCKED: explicit EGL destruction must retain the owner if teardown fails")
if '#include <android/log.h>' not in source:
    raise SystemExit("BLOCKED: preserved EGL teardown failures must be visible in Android logs")
if "Preserving EGL owner and native-window reference after teardown failure" not in destroy_fn:
    raise SystemExit("BLOCKED: intentional EGL owner preservation must emit a diagnostic")
if "Preserving EGL owner after off-thread destruction request" not in destroy_fn:
    raise SystemExit("BLOCKED: off-thread EGL destruction refusal must be logged")
if destroy_fn.find("if (!on_owner_thread(owner))") > destroy_fn.find("teardown(owner)"):
    raise SystemExit("BLOCKED: EGL teardown must not run before owner-thread validation")



print("PASS: EGL suspend, release and teardown preserve native ownership on failure and report unrecoverable cleanup.")
