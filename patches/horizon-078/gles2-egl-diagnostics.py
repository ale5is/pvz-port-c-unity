#!/usr/bin/env python3
"""Add useful EGL/GLES driver diagnostics to the native Android owner."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: gles2-egl-diagnostics.py <horizon-source-root>")

repo = Path(__file__).resolve().parents[2]
cpp = repo / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp"
source = cpp.read_text(encoding="utf-8")

include_anchor = "#include <android/native_window.h>\n"
if "#include <android/log.h>" not in source:
    if source.count(include_anchor) != 1:
        raise SystemExit("Could not locate Android native-window include")
    source = source.replace(include_anchor, include_anchor + "#include <android/log.h>\n")

old_fail = '''void fail(PavoEglOwner* owner, const char* operation) {
    set_error(owner, operation, eglGetError());
}'''
new_fail = '''void fail(PavoEglOwner* owner, const char* operation) {
    set_error(owner, operation, eglGetError());
    if (owner) {
        __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
    }
}'''
if old_fail in source:
    source = source.replace(old_fail, new_fail)
elif new_fail not in source:
    raise SystemExit("Could not uniquely locate EGL failure logger")

old_config = '''        if (eglChooseConfig(owner->display, attributes, &owner->config, 1, &count) != EGL_TRUE || count != 1) {
            fail(owner, "eglChooseConfig"); teardown(owner); delete owner; return nullptr;
        }'''
new_config = '''        if (eglChooseConfig(owner->display, attributes, &owner->config, 1, &count) != EGL_TRUE) {
            fail(owner, "eglChooseConfig"); teardown(owner); delete owner; return nullptr;
        }
        if (count != 1) {
            owner->error = "eglChooseConfig found no RGBA8/depth16 ES2 window configuration";
            __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
            teardown(owner); delete owner; return nullptr;
        }'''
if old_config in source:
    source = source.replace(old_config, new_config)
elif new_config not in source:
    raise SystemExit("Could not uniquely locate EGL config selection")

old_ready = '''        glViewport(0, 0, width, height);
        owner->error.clear();
        return owner;'''
new_ready = '''        glViewport(0, 0, width, height);
        owner->error.clear();
        const char* egl_version = eglQueryString(owner->display, EGL_VERSION);
        const char* gl_vendor = reinterpret_cast<const char*>(glGetString(GL_VENDOR));
        const char* gl_renderer = reinterpret_cast<const char*>(glGetString(GL_RENDERER));
        const char* gl_version = reinterpret_cast<const char*>(glGetString(GL_VERSION));
        __android_log_print(
            ANDROID_LOG_INFO, "PavoEGL",
            "EGL ready: version=%s GLES vendor=%s renderer=%s version=%s surface=%dx%d",
            egl_version ? egl_version : "unknown",
            gl_vendor ? gl_vendor : "unknown",
            gl_renderer ? gl_renderer : "unknown",
            gl_version ? gl_version : "unknown",
            width, height
        );
        return owner;'''
if old_ready in source:
    source = source.replace(old_ready, new_ready, 1)
elif new_ready not in source:
    raise SystemExit("Could not uniquely locate successful EGL initialization")
cpp.write_text(source, encoding="utf-8")
print("Installed native EGL error, configuration and GPU-driver logging.")
