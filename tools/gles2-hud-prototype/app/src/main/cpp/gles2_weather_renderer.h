#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>
#include <thread>

namespace pavo {

// CPU-evaluated Frame v1 weather vertex. UV already includes the exact
// weather_phase() result; color/light retain the upstream normalized values.
struct Gles2WeatherVertex {
    float position[3];
    float uv[2];
    float rect[4];
    std::uint8_t color[4];
    float light[2]; // sky, block; dynamic block lights are rejected pre-clear
};

static_assert(offsetof(Gles2WeatherVertex, position) == 0);
static_assert(offsetof(Gles2WeatherVertex, uv) == 12);
static_assert(offsetof(Gles2WeatherVertex, rect) == 20);
static_assert(offsetof(Gles2WeatherVertex, color) == 36);
static_assert(offsetof(Gles2WeatherVertex, light) == 40);
static_assert(sizeof(Gles2WeatherVertex) == 48);

class Gles2WeatherRenderer {
public:
    Gles2WeatherRenderer() = default;
    ~Gles2WeatherRenderer();
    Gles2WeatherRenderer(const Gles2WeatherRenderer&) = delete;
    Gles2WeatherRenderer& operator=(const Gles2WeatherRenderer&) = delete;

    bool prepare(const Gles2WeatherVertex* vertices, std::size_t count);
    bool draw(GLuint shared_atlas, int atlas_width, int atlas_height,
              GLuint lightmap, const float* mvp,
              const float fog_color[4], const float fog_range[4]);
    void release();
    void abandon_context() noexcept;
    const char* last_error() const { return error_; }

private:
    bool bind_or_check_owner_thread(const char* operation);
    bool check_owner_thread(const char* operation);
    bool create_program();

    GLuint program_ = 0;
    GLuint vertex_buffer_ = 0;
    GLuint index_buffer_ = 0;
    std::size_t capacity_bytes_ = 0;
    GLsizei vertex_count_ = 0;
    GLsizei index_count_ = 0;
    GLint mvp_ = -1;
    GLint atlas_ = -1;
    GLint atlas_size_ = -1;
    GLint lightmap_ = -1;
    GLint fog_color_ = -1;
    GLint fog_range_ = -1;
    std::thread::id owner_thread_{};
    bool owner_thread_set_ = false;
    char error_[512] = {};
};

} // namespace pavo
