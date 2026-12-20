#include "horizon_egl_owner.h"

#include <android/native_window.h>
#include <android/log.h>
#include <EGL/egl.h>
#include <GLES2/gl2.h>

#include <algorithm>
#include <cmath>

#include <new>
#include <string>
#include <thread>

struct PavoEglOwner {
    EGLDisplay display = EGL_NO_DISPLAY;
    bool display_initialized = false;
    EGLConfig config = nullptr;
    EGLSurface surface = EGL_NO_SURFACE;
    EGLContext context = EGL_NO_CONTEXT;
    ANativeWindow* window = nullptr;
    std::thread::id owner_thread;
    std::uint64_t context_generation = 1;
    std::string error;
};

namespace {
void set_error(PavoEglOwner* owner, const char* operation, EGLint value) {
    if (owner) owner->error = std::string(operation) + " failed (EGL 0x" +
        [] (EGLint code) {
            constexpr char digits[] = "0123456789abcdef";
            std::string out(4, '0');
            for (int i = 3; i >= 0; --i) {
                out[static_cast<std::size_t>(i)] = digits[code & 15];
                code >>= 4;
            }
            return out;
        }(value) + ")";
}

void fail(PavoEglOwner* owner, const char* operation) {
    set_error(owner, operation, eglGetError());
    if (owner) {
        __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
    }
}

bool destroy_owned_context(PavoEglOwner* owner, const char* operation) {
    if (!owner || owner->context == EGL_NO_CONTEXT) return true;
    if (eglDestroyContext(owner->display, owner->context) != EGL_TRUE) {
        const EGLint error = eglGetError();
        set_error(owner, operation, error);
        __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
        // Keep the handle so a later lifecycle operation can retry destruction.
        return false;
    }
    owner->context = EGL_NO_CONTEXT;
    return true;
}

bool invalidate_lost_context(PavoEglOwner* owner) {
    return destroy_owned_context(owner, "eglDestroyContext while invalidating lost context");
}

bool advance_context_generation(PavoEglOwner* owner) {
    if (!owner || owner->context_generation == UINT64_MAX) {
        if (owner) owner->error = "EGL context generation exhausted; refusing to reuse a stale generation";
        return false;
    }
    ++owner->context_generation;
    return true;
}

bool on_owner_thread(PavoEglOwner* owner) {
    if (!owner) return false;
    if (owner->owner_thread == std::this_thread::get_id()) return true;
    owner->error = "EGL operation called from a non-owner thread";
    return false;
}

bool release_window_surface(PavoEglOwner* owner) {
    if (!owner) return false;
    if (owner->display != EGL_NO_DISPLAY) {
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
            const EGLint error = eglGetError();
            if (error != EGL_CONTEXT_LOST) {
                set_error(owner, "eglMakeCurrent while releasing window surface", error);
                return false;
            }
            // A lost context is no longer current; invalidate its GL names before
            // releasing the window surface and native-window reference.
            if (!invalidate_lost_context(owner)) return false;
        }
        if (owner->surface != EGL_NO_SURFACE) {
            if (eglDestroySurface(owner->display, owner->surface) != EGL_TRUE) {
                fail(owner, "eglDestroySurface while releasing window surface");
                return false;
            }
            owner->surface = EGL_NO_SURFACE;
        }
    }
    if (owner->window) {
        ANativeWindow_release(owner->window);
        owner->window = nullptr;
    }
    return true;
}

bool teardown(PavoEglOwner* owner) {
    if (!owner) return true;
    if (owner->display != EGL_NO_DISPLAY) {
        // Runtime/EglOwner destruction may bypass pavo_egl_suspend. Drain GL
        // deletes once when this owner context is already current, before the
        // teardown path unbinds and destroys its surface/context.
        if (owner->context != EGL_NO_CONTEXT && owner->surface != EGL_NO_SURFACE &&
            eglGetCurrentContext() == owner->context) {
            glFinish();
        }
        if (owner->display_initialized) {
            if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
                const EGLint error = eglGetError();
                if (error == EGL_CONTEXT_LOST) {
                    if (!invalidate_lost_context(owner)) return false;
                } else {
                    set_error(owner, "eglMakeCurrent during teardown", error);
                    return false;
                }
            }
            if (owner->surface != EGL_NO_SURFACE) {
                if (eglDestroySurface(owner->display, owner->surface) != EGL_TRUE) {
                    fail(owner, "eglDestroySurface during teardown");
                    return false;
                }
                owner->surface = EGL_NO_SURFACE;
            }
            if (owner->context != EGL_NO_CONTEXT) {
                if (eglDestroyContext(owner->display, owner->context) != EGL_TRUE) {
                    fail(owner, "eglDestroyContext during teardown");
                    return false;
                }
                owner->context = EGL_NO_CONTEXT;
            }
            if (eglTerminate(owner->display) != EGL_TRUE) {
                fail(owner, "eglTerminate during teardown");
                return false;
            }
            owner->display_initialized = false;
        } else if (owner->surface != EGL_NO_SURFACE || owner->context != EGL_NO_CONTEXT) {
            owner->error = "EGL surface or context exists without an initialized display";
            return false;
        }
        owner->display = EGL_NO_DISPLAY;
    }
    if (owner->window) {
        ANativeWindow_release(owner->window);
        owner->window = nullptr;
    }
    owner->error.clear();
    return true;
}

void discard_failed_creation(PavoEglOwner* owner) {
    if (!owner) return;
    if (!teardown(owner)) {
        __android_log_print(
            ANDROID_LOG_ERROR, "PavoHorizonEGL",
            "Preserving EGL owner after initialization cleanup failure: %s",
            owner->error.c_str());
        return;
    }
    delete owner;
}
}

extern "C" PavoEglOwner* pavo_egl_create(void* native_window) {
    if (!native_window) return nullptr;
    PavoEglOwner* owner = nullptr;
    try {
        owner = new PavoEglOwner();
        owner->owner_thread = std::this_thread::get_id();
        owner->window = static_cast<ANativeWindow*>(native_window);
        ANativeWindow_acquire(owner->window);
        owner->display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
        if (owner->display == EGL_NO_DISPLAY) { fail(owner, "eglGetDisplay"); discard_failed_creation(owner); return nullptr; }

        EGLint major = 0, minor = 0;
        if (eglInitialize(owner->display, &major, &minor) != EGL_TRUE) {
            fail(owner, "eglInitialize"); discard_failed_creation(owner); return nullptr;
        }
        owner->display_initialized = true;
        const EGLint rgba8888_attributes[] = {
            EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
            EGL_ALPHA_SIZE, 8, EGL_DEPTH_SIZE, 16, EGL_NONE
        };
        // Some Android 5 window systems do not require an alpha channel. Prefer
        // RGBA8888, then an RGB888-compatible config, then RGB565; retain a
        // 16-bit depth buffer in every fallback.
        const EGLint rgb888_attributes[] = {
            EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
            EGL_ALPHA_SIZE, 0, EGL_DEPTH_SIZE, 16, EGL_NONE
        };
        const EGLint rgb565_attributes[] = {
            EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 5, EGL_GREEN_SIZE, 6, EGL_BLUE_SIZE, 5,
            EGL_ALPHA_SIZE, 0, EGL_DEPTH_SIZE, 16, EGL_NONE
        };
        const auto choose_config = [&](const EGLint* attributes, EGLint* error) {
            (void)eglGetError();
            EGLConfig candidate = nullptr;
            EGLint count = 0;
            const EGLBoolean chosen = eglChooseConfig(
                owner->display, attributes, &candidate, 1, &count);
            *error = eglGetError();
            if (chosen != EGL_TRUE || count != 1) return false;
            owner->config = candidate;
            return true;
        };
        EGLint config_error = EGL_SUCCESS;
        if (!choose_config(rgba8888_attributes, &config_error) &&
            !choose_config(rgb888_attributes, &config_error) &&
            !choose_config(rgb565_attributes, &config_error)) {
            if (config_error != EGL_SUCCESS) {
                set_error(owner, "eglChooseConfig RGBA8888/RGB888/RGB565", config_error);
            } else {
                owner->error = "No compatible GLES2 window config (RGBA8888, RGB888 or RGB565)";
            }
            __android_log_print(ANDROID_LOG_ERROR, "PavoEGL", "%s", owner->error.c_str());
            discard_failed_creation(owner);
            return nullptr;
        }
        EGLint red = 0, green = 0, blue = 0, alpha = 0, depth = 0;
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_RED_SIZE, &red);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_GREEN_SIZE, &green);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_BLUE_SIZE, &blue);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_ALPHA_SIZE, &alpha);
        (void)eglGetConfigAttrib(owner->display, owner->config, EGL_DEPTH_SIZE, &depth);
        __android_log_print(ANDROID_LOG_INFO, "PavoEGL",
            "Selected ES2 config: red=%d green=%d blue=%d alpha=%d depth=%d",
            red, green, blue, alpha, depth);
        EGLint format = 0;
        if (eglGetConfigAttrib(owner->display, owner->config, EGL_NATIVE_VISUAL_ID, &format) != EGL_TRUE ||
            ANativeWindow_setBuffersGeometry(owner->window, 0, 0, format) != 0) {
            fail(owner, "ANativeWindow_setBuffersGeometry"); discard_failed_creation(owner); return nullptr;
        }
        owner->surface = eglCreateWindowSurface(owner->display, owner->config, owner->window, nullptr);
        if (owner->surface == EGL_NO_SURFACE) { fail(owner, "eglCreateWindowSurface"); discard_failed_creation(owner); return nullptr; }
        const EGLint context_attributes[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
        owner->context = eglCreateContext(owner->display, owner->config, EGL_NO_CONTEXT, context_attributes);
        if (owner->context == EGL_NO_CONTEXT) { fail(owner, "eglCreateContext"); discard_failed_creation(owner); return nullptr; }
        if (eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
            fail(owner, "eglMakeCurrent"); discard_failed_creation(owner); return nullptr;
        }
        eglSwapInterval(owner->display, 1);
        EGLint width = 0, height = 0;
        if (eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &width) != EGL_TRUE ||
            eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &height) != EGL_TRUE) {
            fail(owner, "eglQuerySurface during creation"); discard_failed_creation(owner); return nullptr;
        }
        if (width <= 0 || height <= 0) {
            owner->error = "EGL created a window surface with a non-positive size";
            discard_failed_creation(owner); return nullptr;
        }
        glViewport(0, 0, width, height);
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
        return owner;
    } catch (...) {
        discard_failed_creation(owner);
        return nullptr;
    }
}

namespace {
bool recreate_context(PavoEglOwner* owner) {
    if (!owner || owner->display == EGL_NO_DISPLAY || owner->surface == EGL_NO_SURFACE) return false;
    // A previous recovery attempt may have failed while unbinding or destroying
    // its replacement context. Never overwrite that handle with a new one:
    // first retry detaching it and release it, or preserve it for a later retry.
    if (owner->context != EGL_NO_CONTEXT) {
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
            const EGLint error = eglGetError();
            if (error == EGL_CONTEXT_LOST) {
                if (!invalidate_lost_context(owner)) return false;
            } else {
                set_error(owner, "eglMakeCurrent before retrying context recovery", error);
                return false;
            }
        }
        if (owner->context != EGL_NO_CONTEXT) {
            if (eglDestroyContext(owner->display, owner->context) != EGL_TRUE) {
                fail(owner, "eglDestroyContext before retrying context recovery");
                return false;
            }
            owner->context = EGL_NO_CONTEXT;
        }
    }
    const EGLint attributes[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    owner->context = eglCreateContext(owner->display, owner->config, EGL_NO_CONTEXT, attributes);
    if (owner->context == EGL_NO_CONTEXT) {
        fail(owner, "eglCreateContext after context loss");
        return false;
    }
    if (eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
        fail(owner, "eglMakeCurrent after context loss");
        (void)destroy_owned_context(owner, "eglDestroyContext after failed make-current");
        return false;
    }
    if (!advance_context_generation(owner)) {
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
            const EGLint error = eglGetError();
            if (error == EGL_CONTEXT_LOST) {
                if (!invalidate_lost_context(owner)) return false;
            } else {
                set_error(owner, "eglMakeCurrent after context-generation overflow", error);
            }
            return false;
        }
        (void)destroy_owned_context(owner, "eglDestroyContext after context-generation overflow");
        return false;
    }
    EGLint width = 0, height = 0;
    if (eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &width) != EGL_TRUE ||
        eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &height) != EGL_TRUE) {
        fail(owner, "eglQuerySurface after context recreation");
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) == EGL_TRUE) {
            if (eglDestroyContext(owner->display, owner->context) == EGL_TRUE) {
                owner->context = EGL_NO_CONTEXT;
            } else {
                fail(owner, "eglDestroyContext after failed surface query");
            }
        } else {
            const EGLint error = eglGetError();
            if (error == EGL_CONTEXT_LOST) {
                if (!invalidate_lost_context(owner)) return false;
            } else {
                set_error(owner, "eglMakeCurrent after failed surface query", error);
            }
        }
        return false;
    }
    if (width <= 0 || height <= 0) {
        owner->error = "EGL context recreation returned a non-positive surface size";
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) == EGL_TRUE) {
            if (eglDestroyContext(owner->display, owner->context) == EGL_TRUE) {
                owner->context = EGL_NO_CONTEXT;
            } else {
                fail(owner, "eglDestroyContext after invalid surface size");
            }
        } else {
            const EGLint error = eglGetError();
            if (error == EGL_CONTEXT_LOST) {
                if (!invalidate_lost_context(owner)) return false;
            } else {
                set_error(owner, "eglMakeCurrent after invalid surface size", error);
            }
        }
        return false;
    }
    glViewport(0, 0, width, height);
    owner->error.clear();
    return true;
}
}

extern "C" int pavo_egl_make_current(PavoEglOwner* owner) {
    if (!on_owner_thread(owner)) return 0;
    if (owner->display == EGL_NO_DISPLAY || owner->surface == EGL_NO_SURFACE) {
        owner->error = "EGL display or window surface is detached";
        return 0;
    }
    if (owner->context == EGL_NO_CONTEXT) {
        return recreate_context(owner) ? 1 : 0;
    }
    if (eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) == EGL_TRUE) {
        // A recovered current context supersedes any diagnostic left by an
        // earlier transient make-current failure.
        owner->error.clear();
        return 1;
    }
    const EGLint error = eglGetError();
    if (error != EGL_CONTEXT_LOST) {
        set_error(owner, "eglMakeCurrent", error);
        return 0;
    }
    if (!invalidate_lost_context(owner)) return 0;
    return recreate_context(owner) ? 1 : 0;
}

extern "C" std::uint64_t pavo_egl_context_generation(const PavoEglOwner* owner) {
    return owner ? owner->context_generation : 0;
}

extern "C" int pavo_egl_suspend(PavoEglOwner* owner) {
    if (!on_owner_thread(owner)) return 0;
    if (owner->display == EGL_NO_DISPLAY) {
        owner->error = "EGL suspend requires an initialized display";
        return 0;
    }
    // Runtime::suspend is a lifecycle boundary, not a frame path. Make this
    // owner's context current if needed and drain queued GLES commands before
    // EGL detaches it and destroys the window surface.
    if (owner->context != EGL_NO_CONTEXT && owner->surface != EGL_NO_SURFACE) {
        if (eglGetCurrentContext() != owner->context) {
            if (eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
                const EGLint error = eglGetError();
                if (error == EGL_CONTEXT_LOST) {
                    if (!invalidate_lost_context(owner)) return 0;
                } else {
                    set_error(owner, "eglMakeCurrent before suspend drain", error);
                    return 0;
                }
            }
        }
        if (owner->context != EGL_NO_CONTEXT && owner->surface != EGL_NO_SURFACE) {
            glFinish();
        }
    }
    if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
        const EGLint error = eglGetError();
        if (error == EGL_CONTEXT_LOST) {
            // The old GL names are no longer usable. Invalidate the context now;
            // resume() will create a fresh ES2 context and advance its generation.
            if (!invalidate_lost_context(owner)) return 0;
        } else {
            // Keep the surface and acquired ANativeWindow intact. The caller must
            // not mark the runtime detached when EGL failed to release ownership.
            set_error(owner, "eglMakeCurrent during suspend", error);
            return 0;
        }
    }
    if (owner->surface != EGL_NO_SURFACE) {
        if (eglDestroySurface(owner->display, owner->surface) != EGL_TRUE) {
            fail(owner, "eglDestroySurface during suspend");
            return 0;
        }
        owner->surface = EGL_NO_SURFACE;
    }
    if (owner->window) {
        ANativeWindow_release(owner->window);
        owner->window = nullptr;
    }
    owner->error.clear();
    return 1;
}

extern "C" int pavo_egl_resume(PavoEglOwner* owner, void* native_window) {
    if (!on_owner_thread(owner)) return 0;
    if (!native_window) {
        owner->error = "EGL resume requires a non-null native window";
        return 0;
    }
    if (owner->display == EGL_NO_DISPLAY) {
        owner->error = "EGL resume requires an initialized display";
        return 0;
    }
    if (owner->surface != EGL_NO_SURFACE || owner->window) {
        if (!pavo_egl_suspend(owner)) return 0;
    }
    owner->window = static_cast<ANativeWindow*>(native_window);
    ANativeWindow_acquire(owner->window);
    EGLint format = 0;
    if (eglGetConfigAttrib(owner->display, owner->config, EGL_NATIVE_VISUAL_ID, &format) != EGL_TRUE ||
        ANativeWindow_setBuffersGeometry(owner->window, 0, 0, format) != 0) {
        fail(owner, "ANativeWindow_setBuffersGeometry");
        ANativeWindow_release(owner->window); owner->window = nullptr; return 0;
    }
    owner->surface = eglCreateWindowSurface(owner->display, owner->config, owner->window, nullptr);
    if (owner->surface == EGL_NO_SURFACE) {
        fail(owner, "eglCreateWindowSurface");
        ANativeWindow_release(owner->window); owner->window = nullptr; return 0;
    }
    bool context_recreated = owner->context == EGL_NO_CONTEXT;
    if (context_recreated) {
        const EGLint context_attributes[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
        owner->context = eglCreateContext(owner->display, owner->config, EGL_NO_CONTEXT, context_attributes);
        if (owner->context == EGL_NO_CONTEXT ||
            eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
            fail(owner, "create GLES2 context during resume");
            if (!destroy_owned_context(owner, "eglDestroyContext after failed resume make-current")) return 0;
            eglDestroySurface(owner->display, owner->surface); owner->surface = EGL_NO_SURFACE;
            ANativeWindow_release(owner->window); owner->window = nullptr;
            return 0;
        }
    } else if (eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
        const EGLint error = eglGetError();
        if (error != EGL_CONTEXT_LOST) {
            set_error(owner, "eglMakeCurrent during resume", error);
            eglDestroySurface(owner->display, owner->surface); owner->surface = EGL_NO_SURFACE;
            ANativeWindow_release(owner->window); owner->window = nullptr;
            return 0;
        }
        if (!invalidate_lost_context(owner)) return 0;
        const EGLint context_attributes[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
        owner->context = eglCreateContext(owner->display, owner->config, EGL_NO_CONTEXT, context_attributes);
        if (owner->context == EGL_NO_CONTEXT ||
            eglMakeCurrent(owner->display, owner->surface, owner->surface, owner->context) != EGL_TRUE) {
            fail(owner, "recreate GLES2 context");
            if (!destroy_owned_context(owner, "eglDestroyContext after failed context recreation during resume")) return 0;
            eglDestroySurface(owner->display, owner->surface); owner->surface = EGL_NO_SURFACE;
            ANativeWindow_release(owner->window); owner->window = nullptr;
            return 0;
        }
        context_recreated = true;
    }
    if (context_recreated && !advance_context_generation(owner)) {
        if (eglMakeCurrent(owner->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE) {
            const EGLint error = eglGetError();
            if (error == EGL_CONTEXT_LOST) {
                if (!invalidate_lost_context(owner)) return 0;
            } else {
                set_error(owner, "eglMakeCurrent after resume generation overflow", error);
            }
            return 0;
        }
        if (!destroy_owned_context(owner, "eglDestroyContext after resume generation overflow")) return 0;
        (void)release_window_surface(owner);
        return 0;
    }
    EGLint width = 0, height = 0;
    if (eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &width) != EGL_TRUE ||
        eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &height) != EGL_TRUE) {
        fail(owner, "eglQuerySurface after resume");
        (void)release_window_surface(owner);
        return 0;
    }
    if (width <= 0 || height <= 0) {
        owner->error = "EGL resume returned a non-positive surface size";
        (void)release_window_surface(owner);
        return 0;
    }
    glViewport(0, 0, width, height);
    owner->error.clear();
    return 1;
}

extern "C" int pavo_egl_resize(PavoEglOwner* owner, int* width, int* height) {
    if (!on_owner_thread(owner)) return 0;
    if (!width || !height) {
        owner->error = "EGL resize requires non-null width and height outputs";
        return 0;
    }
    if (!pavo_egl_make_current(owner)) return 0;
    EGLint w = 0, h = 0;
    if (eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &w) != EGL_TRUE ||
        eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &h) != EGL_TRUE) {
        fail(owner, "eglQuerySurface during resize"); return 0;
    }
    if (w <= 0 || h <= 0) {
        owner->error = "EGL resize returned a non-positive surface size";
        return 0;
    }
    *width = w; *height = h;
    glViewport(0, 0, w, h);
    owner->error.clear();
    return 1;
}

extern "C" int pavo_egl_begin_frame(PavoEglOwner* owner, float red, float green, float blue, float alpha) {
    if (!on_owner_thread(owner) || !pavo_egl_make_current(owner)) return 0;
    if (!std::isfinite(red) || !std::isfinite(green) ||
        !std::isfinite(blue) || !std::isfinite(alpha)) {
        owner->error = "Frame clear color must contain only finite values";
        return 0;
    }
    EGLint width = 0, height = 0;
    if (eglQuerySurface(owner->display, owner->surface, EGL_WIDTH, &width) != EGL_TRUE ||
        eglQuerySurface(owner->display, owner->surface, EGL_HEIGHT, &height) != EGL_TRUE ||
        width <= 0 || height <= 0) {
        fail(owner, "eglQuerySurface"); return 0;
    }
    // glClear obeys the scissor rectangle and color/depth write masks.
    // Reset these first so a previous HUD or portal pass cannot leave stale
    // state that only clears part of the next world frame.
    for (int stale_error = 0; stale_error < 16; ++stale_error) {
        if (glGetError() == GL_NO_ERROR) break;
    }
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glDisable(GL_CULL_FACE);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDisable(GL_BLEND);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthMask(GL_TRUE);
    // The pinned Horizon world projection is reversed-Z (near=1, far=0).
    glClearDepthf(0.0f);
    glViewport(0, 0, width, height);
    glClearColor(std::clamp(red, 0.0f, 1.0f), std::clamp(green, 0.0f, 1.0f),
                 std::clamp(blue, 0.0f, 1.0f), std::clamp(alpha, 0.0f, 1.0f));
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    const GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        owner->error = "GLES2 frame clear failed (GL error)";
        return 0;
    }
    owner->error.clear();
    return 1;
}

extern "C" int pavo_egl_swap(PavoEglOwner* owner) {
    if (!on_owner_thread(owner) || !pavo_egl_make_current(owner)) return 0;
    if (eglSwapBuffers(owner->display, owner->surface) != EGL_TRUE) {
        const EGLint error = eglGetError();
        if (error == EGL_CONTEXT_LOST) {
            if (!invalidate_lost_context(owner)) return 0;
            owner->error = "eglSwapBuffers failed (EGL_CONTEXT_LOST); context invalidated for resume recovery";
        } else {
            set_error(owner, "eglSwapBuffers", error);
        }
        return 0;
    }
    owner->error.clear();
    return 1;
}

extern "C" void pavo_egl_destroy(PavoEglOwner* owner) {
    if (!owner) return;
    if (!on_owner_thread(owner)) {
        __android_log_print(
            ANDROID_LOG_ERROR, "PavoHorizonEGL",
            "Preserving EGL owner after off-thread destruction request: %s",
            owner->error.c_str());
        return;
    }
    if (!teardown(owner)) {
        __android_log_print(
            ANDROID_LOG_ERROR, "PavoHorizonEGL",
            "Preserving EGL owner and native-window reference after teardown failure: %s",
            owner->error.c_str());
        return;
    }
    delete owner;
}

extern "C" const char* pavo_egl_last_error(const PavoEglOwner* owner) {
    return owner ? owner->error.c_str() : "EGL owner is null";
}
