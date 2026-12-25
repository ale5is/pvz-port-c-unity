#include <EGL/egl.h>
#include <GLES2/gl2.h>

#include <stdio.h>
#include <string.h>

static int fail(const char *stage, EGLint error) {
    fprintf(stderr, "EGL_GLES2_FAIL stage=%s egl_error=0x%04x\n",
            stage, (unsigned int)error);
    return 1;
}

int main(void) {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (display == EGL_NO_DISPLAY) return fail("get-display", eglGetError());

    EGLint major = 0, minor = 0;
    if (!eglInitialize(display, &major, &minor))
        return fail("initialize", eglGetError());

    const EGLint config_attributes[] = {
        EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_NONE
    };
    EGLConfig config = 0;
    EGLint config_count = 0;
    if (!eglChooseConfig(display, config_attributes, &config, 1, &config_count)
            || config_count < 1) {
        EGLint error = eglGetError();
        eglTerminate(display);
        return fail("choose-config", error);
    }

    const EGLint surface_attributes[] = {
        EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE
    };
    EGLSurface surface = eglCreatePbufferSurface(
            display, config, surface_attributes);
    if (surface == EGL_NO_SURFACE) {
        EGLint error = eglGetError();
        eglTerminate(display);
        return fail("create-pbuffer", error);
    }

    const EGLint context_attributes[] = {
        EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE
    };
    EGLContext context = eglCreateContext(
            display, config, EGL_NO_CONTEXT, context_attributes);
    if (context == EGL_NO_CONTEXT) {
        EGLint error = eglGetError();
        eglDestroySurface(display, surface);
        eglTerminate(display);
        return fail("create-es2-context", error);
    }

    if (!eglMakeCurrent(display, surface, surface, context)) {
        EGLint error = eglGetError();
        eglDestroyContext(display, context);
        eglDestroySurface(display, surface);
        eglTerminate(display);
        return fail("make-current", error);
    }

    const char *version = (const char *)glGetString(GL_VERSION);
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    if (version == NULL
            || (strstr(version, "OpenGL ES 2.") == NULL
                && strstr(version, "OpenGL ES 3.") == NULL)
            || renderer == NULL) {
        eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroyContext(display, context);
        eglDestroySurface(display, surface);
        eglTerminate(display);
        fprintf(stderr, "EGL_GLES2_FAIL stage=gl-get-string version=%s renderer=%s\n",
                version ? version : "(null)", renderer ? renderer : "(null)");
        return 1;
    }

    glViewport(0, 0, 16, 16);
    glClearColor(0.25f, 0.5f, 0.75f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    glFinish();
    GLenum gl_error = glGetError();

    printf("EGL_GLES2_OK egl=%d.%d gl=%s renderer=%s\n",
            major, minor, version, renderer);

    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, context);
    eglDestroySurface(display, surface);
    eglTerminate(display);
    if (gl_error != GL_NO_ERROR) {
        fprintf(stderr, "EGL_GLES2_FAIL stage=draw gl_error=0x%04x\\n",
                (unsigned int)gl_error);
        return 1;
    }
    return 0;
}
