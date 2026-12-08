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

old_config = '''        const EGLint attributes[] = {
            EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
            EGL_ALPHA_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE
        };
        EGLint count = 0;
        if (eglChooseConfig(owner->display, attributes, &owner->config, 1, &count) != EGL_TRUE || count != 1) {
            fail(owner, "eglChooseConfig"); discard_failed_creation(owner); return nullptr;
        }'''
new_config = '''        const EGLint candidates[][15] = {
            {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
             EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
             EGL_DEPTH_SIZE, 16, EGL_NONE},
            {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
             EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 0,
             EGL_DEPTH_SIZE, 16, EGL_NONE},
            {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
             EGL_RED_SIZE, 5, EGL_GREEN_SIZE, 6, EGL_BLUE_SIZE, 5, EGL_ALPHA_SIZE, 0,
             EGL_DEPTH_SIZE, 16, EGL_NONE}
        };
        EGLint count = 0;
        bool selected = false;
        for (const auto& attributes : candidates) {
            count = 0;
            if (eglChooseConfig(owner->display, attributes, &owner->config, 1, &count) == EGL_TRUE && count > 0) {
                selected = true;
                break;
            }
            (void)eglGetError();
        }
        if (!selected) {
            owner->error = "No compatible ES2 EGL window config (RGBA8, RGB8 or RGB565)";
            __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
            discard_failed_creation(owner); return nullptr;
        }
        EGLint red = 0, green = 0, blue = 0, alpha = 0, depth = 0;
        eglGetConfigAttrib(owner->display, owner->config, EGL_RED_SIZE, &red);
        eglGetConfigAttrib(owner->display, owner->config, EGL_GREEN_SIZE, &green);
        eglGetConfigAttrib(owner->display, owner->config, EGL_BLUE_SIZE, &blue);
        eglGetConfigAttrib(owner->display, owner->config, EGL_ALPHA_SIZE, &alpha);
        eglGetConfigAttrib(owner->display, owner->config, EGL_DEPTH_SIZE, &depth);
        __android_log_print(ANDROID_LOG_INFO, "PavoEGL",
            "Selected ES2 config: red=%d green=%d blue=%d alpha=%d depth=%d",
            red, green, blue, alpha, depth);'''
if old_config in source:
    source = source.replace(old_config, new_config)
elif "rgba8888_attributes" in source and "rgb565_attributes" in source:
    # The live owner already has the ordered 8888 -> RGB888 -> RGB565 fallback.
    # Do not replace it with the older diagnostic candidate list.
    if "Selected ES2 config:" not in source:
        marker = "        EGLint format = 0;\n"
        if source.count(marker) != 1:
            raise SystemExit("Could not locate selected EGL config for diagnostics")
        config_log = '''        EGLint red = 0, green = 0, blue = 0, alpha = 0, depth = 0;
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_RED_SIZE, &red);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_GREEN_SIZE, &green);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_BLUE_SIZE, &blue);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_ALPHA_SIZE, &alpha);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_DEPTH_SIZE, &depth);
        __android_log_print(ANDROID_LOG_INFO, "PavoEGL",
            "Selected ES2 config: red=%d green=%d blue=%d alpha=%d depth=%d",
            red, green, blue, alpha, depth);
'''
        source = source.replace(marker, config_log + marker)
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
