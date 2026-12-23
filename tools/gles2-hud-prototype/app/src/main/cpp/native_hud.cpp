#include <android/native_activity.h>
#include <android/native_window.h>
#include <android/log.h>
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include "gles2_terrain_renderer.h"

#include <array>
#include <atomic>
#include <cstdint>
#include <chrono>
#include <cstddef>
#include <cstring>
#include <limits>
#include <thread>

#define LOG_TAG "PavoGLES2Native"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

struct Engine {
    ANativeWindow* window = nullptr;
    std::thread render_thread;
    std::atomic<bool> stop{false};
    std::atomic<bool> paused{true};
    std::atomic<bool> rendering{false};
    std::atomic<int> surface_width{0};
    std::atomic<int> surface_height{0};
};

static std::array<pavo::Gles2TerrainVertex, 24> create_terrain_vertices() {
    std::array<pavo::Gles2TerrainVertex, 24> vertices{};
    const float quads[4][6][3] = {
        {{-0.88f, 0.82f, 0.0f}, {-0.06f, 0.82f, 0.0f}, {-0.88f, 0.06f, 0.0f},
         {-0.06f, 0.82f, 0.0f}, {-0.06f, 0.06f, 0.0f}, {-0.88f, 0.06f, 0.0f}},
        {{0.06f, 0.82f, 0.0f}, {0.88f, 0.82f, 0.0f}, {0.06f, 0.06f, 0.0f},
         {0.88f, 0.82f, 0.0f}, {0.88f, 0.06f, 0.0f}, {0.06f, 0.06f, 0.0f}},
        {{-0.88f, -0.06f, 0.0f}, {-0.06f, -0.06f, 0.0f}, {-0.88f, -0.82f, 0.0f},
         {-0.06f, -0.06f, 0.0f}, {-0.06f, -0.82f, 0.0f}, {-0.88f, -0.82f, 0.0f}},
        {{0.06f, -0.06f, 0.0f}, {0.88f, -0.06f, 0.0f}, {0.06f, -0.82f, 0.0f},
         {0.88f, -0.06f, 0.0f}, {0.88f, -0.82f, 0.0f}, {0.06f, -0.82f, 0.0f}}
    };
    const float atlas_origins[4][2] = {
        {1.0f / 6.0f, 1.0f / 6.0f},
        {4.0f / 6.0f, 1.0f / 6.0f},
        {1.0f / 6.0f, 4.0f / 6.0f},
        {4.0f / 6.0f, 4.0f / 6.0f}
    };
    for (std::size_t quad = 0; quad < 4; ++quad) {
        for (std::size_t vertex = 0; vertex < 6; ++vertex) {
            auto& out = vertices[quad * 6 + vertex];
            for (int axis = 0; axis < 3; ++axis) out.position[axis] = quads[quad][vertex][axis];
            out.uv[0] = vertex == 1 || vertex == 3 || vertex == 4 ? 1.0f : 0.0f;
            out.uv[1] = vertex == 2 || vertex == 4 || vertex == 5 ? 1.0f : 0.0f;
            out.atlas_origin[0] = atlas_origins[quad][0];
            out.atlas_origin[1] = atlas_origins[quad][1];
            out.atlas_scale[0] = 1.0f / 6.0f;
            out.atlas_scale[1] = 1.0f / 6.0f;
            out.color[0] = 255;
            out.color[1] = 255;
            out.color[2] = 255;
            out.color[3] = 255;
            out.light[0] = 0;
            out.light[1] = 0;
            out.opaque_layer = 1.0f;
        }
    }
    return vertices;
}

static std::array<std::uint8_t, 6 * 6 * 4> create_test_atlas() {
    std::array<std::uint8_t, 6 * 6 * 4> pixels{};
    const std::uint8_t colors[4][4] = {
        {255, 48, 48, 255}, {48, 255, 48, 255},
        {48, 96, 255, 255}, {255, 224, 48, 255}
    };
    for (std::uint32_t layer = 0; layer < 4; ++layer) {
        const std::uint32_t cell_x = (layer % 2) * 3;
        const std::uint32_t cell_y = (layer / 2) * 3;
        for (std::uint32_t y = 0; y < 3; ++y) {
            for (std::uint32_t x = 0; x < 3; ++x) {
                const std::size_t offset = ((cell_y + y) * 6 + cell_x + x) * 4;
                std::memcpy(pixels.data() + offset, colors[layer], 4);
            }
        }
    }
    return pixels;
}

static std::array<std::uint8_t, 4> create_animation_frame(std::uint32_t frame) {
    if ((frame & 1u) == 0) return {{32, 220, 255, 255}};
    return {{255, 64, 220, 255}};
}

static std::array<std::uint8_t, 16 * 16 * 4> create_test_lightmap() {
    std::array<std::uint8_t, 16 * 16 * 4> pixels{};
    pixels.fill(255);
    return pixels;
}

static bool create_egl(ANativeWindow* window, EGLDisplay* out_display,
                       EGLSurface* out_surface, EGLContext* out_context) {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (display == EGL_NO_DISPLAY) {
        LOGE("eglGetDisplay failed: 0x%x", eglGetError());
        return false;
    }

    EGLint major = 0;
    EGLint minor = 0;
    if (eglInitialize(display, &major, &minor) != EGL_TRUE) {
        LOGE("eglInitialize failed: 0x%x", eglGetError());
        return false;
    }

    const EGLint config_attributes[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8,
        EGL_ALPHA_SIZE, 8,
        EGL_DEPTH_SIZE, 16,
        EGL_STENCIL_SIZE, 0,
        EGL_NONE
    };

    EGLConfig config = nullptr;
    EGLint config_count = 0;
    if (eglChooseConfig(display, config_attributes, &config, 1, &config_count) != EGL_TRUE
        || config_count < 1) {
        LOGE("eglChooseConfig failed: 0x%x", eglGetError());
        eglTerminate(display);
        return false;
    }

    EGLint native_format = 0;
    eglGetConfigAttrib(display, config, EGL_NATIVE_VISUAL_ID, &native_format);
    if (ANativeWindow_setBuffersGeometry(window, 0, 0, native_format) != 0) {
        LOGE("ANativeWindow_setBuffersGeometry failed");
        eglTerminate(display);
        return false;
    }

    EGLSurface surface = eglCreateWindowSurface(display, config, window, nullptr);
    if (surface == EGL_NO_SURFACE) {
        LOGE("eglCreateWindowSurface failed: 0x%x", eglGetError());
        eglTerminate(display);
        return false;
    }

    const EGLint context_attributes[] = {
        EGL_CONTEXT_CLIENT_VERSION, 2,
        EGL_NONE
    };
    EGLContext context = eglCreateContext(display, config, EGL_NO_CONTEXT, context_attributes);
    if (context == EGL_NO_CONTEXT) {
        LOGE("eglCreateContext GLES2 failed: 0x%x", eglGetError());
        eglDestroySurface(display, surface);
        eglTerminate(display);
        return false;
    }

    if (eglMakeCurrent(display, surface, surface, context) != EGL_TRUE) {
        LOGE("eglMakeCurrent failed: 0x%x", eglGetError());
        eglDestroyContext(display, context);
        eglDestroySurface(display, surface);
        eglTerminate(display);
        return false;
    }

    if (eglSwapInterval(display, 1) != EGL_TRUE) {
        LOGE("eglSwapInterval failed: 0x%x", eglGetError());
    }

    *out_display = display;
    *out_surface = surface;
    *out_context = context;
    LOGI("EGL %d.%d, GLES2 context created, surface %dx%d",
         major, minor, ANativeWindow_getWidth(window), ANativeWindow_getHeight(window));
    return true;
}

static void destroy_egl(EGLDisplay display, EGLSurface surface, EGLContext context) {
    if (display != EGL_NO_DISPLAY) {
        eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (surface != EGL_NO_SURFACE) eglDestroySurface(display, surface);
        if (context != EGL_NO_CONTEXT) eglDestroyContext(display, context);
        eglTerminate(display);
    }
}

static void render_loop(Engine* engine, ANativeWindow* window) {
    EGLDisplay display = EGL_NO_DISPLAY;
    EGLSurface surface = EGL_NO_SURFACE;
    EGLContext context = EGL_NO_CONTEXT;

    if (!create_egl(window, &display, &surface, &context)) return;

    const char* renderer_name = reinterpret_cast<const char*>(glGetString(GL_RENDERER));
    const char* version = reinterpret_cast<const char*>(glGetString(GL_VERSION));
    LOGI("GL_RENDERER=%s GL_VERSION=%s", renderer_name ? renderer_name : "unknown",
         version ? version : "unknown");

    pavo::Gles2TerrainRenderer renderer;
    const auto atlas = create_test_atlas();
    const auto lightmap = create_test_lightmap();
    const auto vertices = create_terrain_vertices();
    const bool initialized = renderer.initialize(atlas.data(), 6, 6, lightmap.data(), 16, 16, 1);
    const bool uploaded = initialized && renderer.upload_solid(vertices.data(), vertices.size());
    const std::int32_t section_key[3] = {0, 0, 0};
    const bool section_uploaded = uploaded && renderer.upload_section(
        section_key, vertices.data(), vertices.size(), nullptr, 0);
    if (section_uploaded) {
        glEnable(static_cast<GLenum>(0xdead));
        if (!renderer.update_lightmap(lightmap.data(), lightmap.size())) {
            LOGE("GLES2 lightmap update failed after clearing stale GL errors: %s", renderer.last_error());
            renderer.release();
            destroy_egl(display, surface, context);
            return;
        }
    }
    if (!section_uploaded) {
        LOGE("GLES2 terrain renderer setup failed: %s", renderer.last_error());
        renderer.release();
        destroy_egl(display, surface, context);
        return;
    }

    const float mvp[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };
    const float section_origin[3] = {0.0f, 0.0f, 0.0f};
    // A 16-block offset at this world coordinate is smaller than one f32 ULP.
    // The native boundary must subtract the f64 camera before narrowing.
    const double large_world_origin[3] = {1600000000.0, 64.0, 1600000000.0};
    const double large_camera_position[3] = {1599999984.0, 64.0, 1600000000.0};
    float large_relative_origin[3] = {};
    if (!pavo::gles2_camera_relative_origin(large_world_origin, large_camera_position, large_relative_origin) ||
        large_relative_origin[0] != 16.0f || large_relative_origin[1] != 0.0f ||
        large_relative_origin[2] != 0.0f) {
        LOGE("GLES2 camera-relative conversion lost precision at large world coordinates");
        renderer.release();
        destroy_egl(display, surface, context);
        return;
    }
    const float camera_position[3] = {0.0f, 0.0f, 2.0f};
    const double section_camera_position[3] = {0.0, 0.0, 2.0};
    const float fog_color[4] = {0.055f, 0.075f, 0.11f, 0.0f};
    const float fog_range[4] = {1.0f, 2.0f, 1.0f, 2.0f};
    float invalid_mvp[16];
    std::memcpy(invalid_mvp, mvp, sizeof(mvp));
    invalid_mvp[0] = std::numeric_limits<float>::quiet_NaN();
    renderer.draw_sections(invalid_mvp, section_camera_position, fog_color, fog_range,
                           64.0f, 600u, 0, nullptr, 0, false, true, true);
    if (!renderer.last_error()[0]) {
        LOGE("GLES2 terrain draw did not report a non-finite matrix");
        renderer.release();
        destroy_egl(display, surface, context);
        return;
    }
    renderer.draw_sections(mvp, section_camera_position, fog_color, fog_range,
                           64.0f, 600u, 0, nullptr, 0, false, true, true);
    if (renderer.last_error()[0]) {
        LOGE("GLES2 terrain section draw failed: %s", renderer.last_error());
        renderer.release();
        destroy_egl(display, surface, context);
        return;
    }
    LOGI("GLES2 section draw and invalid-parameter reporting passed");

    glDisable(GL_CULL_FACE);
    int width = 0;
    int height = 0;
    if (eglQuerySurface(display, surface, EGL_WIDTH, &width) != EGL_TRUE ||
        eglQuerySurface(display, surface, EGL_HEIGHT, &height) != EGL_TRUE ||
        width <= 0 || height <= 0) {
        LOGE("Could not query a valid EGL window size: 0x%x", eglGetError());
        renderer.release();
        destroy_egl(display, surface, context);
        return;
    }
    glClearDepthf(0.0f);
    unsigned long long frames = 0;
    std::uint32_t animation_frame = 0;
    auto next_animation_update = std::chrono::steady_clock::now();

    while (!engine->stop.load()) {
        const auto animation_now = std::chrono::steady_clock::now();
        if (animation_now >= next_animation_update) {
            const auto pixels = create_animation_frame(animation_frame);
            if (!renderer.update_atlas_layer(0, pixels.data(), pixels.size())) {
                LOGE("Animated GLES2 atlas update failed: %s", renderer.last_error());
                break;
            }
            animation_frame = (animation_frame + 1u) & 1u;
            next_animation_update = animation_now + std::chrono::milliseconds(500);
        }

        const int requested_width = engine->surface_width.load();
        const int requested_height = engine->surface_height.load();
        if (requested_width > 0 && requested_height > 0 &&
            (requested_width != width || requested_height != height)) {
            EGLint resized_width = 0;
            EGLint resized_height = 0;
            if (eglQuerySurface(display, surface, EGL_WIDTH, &resized_width) == EGL_TRUE &&
                eglQuerySurface(display, surface, EGL_HEIGHT, &resized_height) == EGL_TRUE &&
                resized_width > 0 && resized_height > 0) {
                width = resized_width;
                height = resized_height;
                LOGI("EGL surface resized to %dx%d", width, height);
            }
        }
        glViewport(0, 0, width, height);
        glClearColor(0.055f, 0.075f, 0.11f, 1.0f);
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
        renderer.draw(mvp, section_origin, camera_position, fog_color, fog_range);

        const GLenum error = glGetError();
        if (error != GL_NO_ERROR) {
            LOGE("GLES error 0x%x after frame %llu", error, frames);
            break;
        }
        if (eglSwapBuffers(display, surface) != EGL_TRUE) {
            LOGE("eglSwapBuffers failed: 0x%x", eglGetError());
            break;
        }

        ++frames;
        if (frames == 1 || frames % 300 == 0) {
            LOGI("Presented %llu terrain-renderer frames at %dx%d", frames, width, height);
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(16));
    }

    LOGI("Stopping GLES2 terrain render loop after %llu frames", frames);
    renderer.release();
    destroy_egl(display, surface, context);
}

static void stop_renderer(Engine* engine) {
    engine->stop.store(true);
    if (engine->render_thread.joinable()) engine->render_thread.join();
    engine->rendering.store(false);
}

static void start_renderer(Engine* engine) {
    if (engine->paused.load() || engine->window == nullptr) return;
    if (engine->render_thread.joinable()) {
        if (engine->rendering.load()) return;
        engine->render_thread.join();
    }
    engine->stop.store(false);
    engine->rendering.store(true);
    ANativeWindow_acquire(engine->window);
    ANativeWindow* window = engine->window;
    engine->render_thread = std::thread([engine, window]() {
        render_loop(engine, window);
        ANativeWindow_release(window);
        engine->rendering.store(false);
    });
}

static void on_window_created(ANativeActivity* activity, ANativeWindow* window) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine) return;
    stop_renderer(engine);
    if (engine->window) ANativeWindow_release(engine->window);
    ANativeWindow_acquire(window);
    engine->window = window;
    engine->surface_width.store(ANativeWindow_getWidth(window));
    engine->surface_height.store(ANativeWindow_getHeight(window));
    LOGI("Native window created: %dx%d", engine->surface_width.load(),
         engine->surface_height.load());
    start_renderer(engine);
}

static void on_window_resized(ANativeActivity* activity, ANativeWindow* window) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine || engine->window != window) return;
    engine->surface_width.store(ANativeWindow_getWidth(window));
    engine->surface_height.store(ANativeWindow_getHeight(window));
    LOGI("Native window resized: %dx%d", engine->surface_width.load(),
         engine->surface_height.load());
}

static void on_window_destroyed(ANativeActivity* activity, ANativeWindow* window) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine || engine->window != window) return;
    stop_renderer(engine);
    if (engine->window) {
        ANativeWindow_release(engine->window);
        engine->window = nullptr;
        engine->surface_width.store(0);
        engine->surface_height.store(0);
    }
    LOGI("Native window destroyed; EGL thread stopped and joined");
}

static void on_pause(ANativeActivity* activity) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine) return;
    engine->paused.store(true);
    stop_renderer(engine);
    LOGI("Activity paused; EGL resources released");
}

static void on_resume(ANativeActivity* activity) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine) return;
    engine->paused.store(false);
    start_renderer(engine);
    LOGI("Activity resumed");
}

static void on_destroy(ANativeActivity* activity) {
    auto* engine = static_cast<Engine*>(activity->instance);
    if (!engine) return;
    engine->paused.store(true);
    stop_renderer(engine);
    if (engine->window) {
        ANativeWindow_release(engine->window);
        engine->window = nullptr;
    }
    delete engine;
    activity->instance = nullptr;
    LOGI("NativeActivity destroyed");
}

extern "C" void ANativeActivity_onCreate(ANativeActivity* activity, void*, size_t) {
    auto* engine = new Engine();
    activity->instance = engine;
    activity->callbacks->onNativeWindowCreated = on_window_created;
    activity->callbacks->onNativeWindowDestroyed = on_window_destroyed;
    activity->callbacks->onNativeWindowResized = on_window_resized;
    activity->callbacks->onPause = on_pause;
    activity->callbacks->onResume = on_resume;
    activity->callbacks->onDestroy = on_destroy;
    LOGI("Pavo GLES2 NativeActivity initialized");
}
