#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <thread>
#include <vector>

namespace pavo {

// Portable thick strokes for GLES2. Each input record is
// {start.xyz, end.xyz, packed ARGB bits, width in framebuffer pixels}.
// The renderer expands every stroke to triangles; it never relies on GL_LINES
// or implementation-dependent wide-line support.
class Gles2LineRenderer {
public:
    Gles2LineRenderer() = default;
    ~Gles2LineRenderer();
    Gles2LineRenderer(const Gles2LineRenderer&) = delete;
    Gles2LineRenderer& operator=(const Gles2LineRenderer&) = delete;

    bool initialize();
    bool reserve(std::size_t line_count);
    bool draw(const float* lines, std::size_t line_count, const float* mvp,
              const float fog_color[4], const float fog_range[4],
              float framebuffer_width, float framebuffer_height,
              float layer_scale, bool outline, bool depth_test,
              bool depth_write, bool fog_enabled);
    void release();
    void abandon_context() noexcept;
    const char* last_error() const { return error_; }

private:
    bool bind_or_check_owner(const char* operation);
    bool check_owner(const char* operation);

    GLuint program_ = 0;
    GLuint vbo_ = 0;
    GLint mvp_ = -1;
    GLint screen_ = -1;
    GLint layer_scale_ = -1;
    GLint outline_ = -1;
    GLint fog_color_ = -1;
    GLint fog_range_ = -1;
    GLint fog_enabled_ = -1;
    std::thread::id owner_thread_;
    bool owner_thread_set_ = false;
    char error_[512] = {};
    std::vector<float> staging_;
};

}  // namespace pavo
