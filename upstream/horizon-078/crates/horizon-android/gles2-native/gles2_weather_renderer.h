#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>
#include <thread>
#include <vector>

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

// Classic vanilla-cloud quad emitted by the Rust clouds::Mesh staging helper.
// Four consecutive vertices form one quad; face_index selects one of the four
// pre-shaded cloud palette entries (top, bottom, north/south, east/west).
struct Gles2CloudVertex {
    float position[3];
    float face_index;
};

static_assert(offsetof(Gles2CloudVertex, position) == 0);
static_assert(offsetof(Gles2CloudVertex, face_index) == 12);
static_assert(sizeof(Gles2CloudVertex) == 16);

// Low-memory GLES2 cloud budget shared by CPU validation and native VBOs.
constexpr std::size_t kMaxNativeCloudCells = 30'000u;
constexpr std::size_t kMaxNativeCloudVertices = kMaxNativeCloudCells * 6u * 4u + 54u * 4u;
constexpr std::size_t kMaxNativeCloudBufferBytes = 12u * 1024u * 1024u;
constexpr std::size_t kMaxNativeCloudQuadsPerDraw = 16'384u;
constexpr bool cloud_buffer_bytes_within_budget(std::size_t vertex_bytes,
                                                std::size_t index_bytes) noexcept {
    return vertex_bytes <= kMaxNativeCloudBufferBytes &&
           index_bytes <= kMaxNativeCloudBufferBytes - vertex_bytes;
}
static_assert(kMaxNativeCloudVertices == 720'216u);
static_assert(cloud_buffer_bytes_within_budget(kMaxNativeCloudBufferBytes - 1u, 0u));
static_assert(cloud_buffer_bytes_within_budget(kMaxNativeCloudBufferBytes, 0u));
static_assert(!cloud_buffer_bytes_within_budget(kMaxNativeCloudBufferBytes + 1u, 0u));
static_assert(cloud_buffer_bytes_within_budget(
    kMaxNativeCloudVertices * sizeof(Gles2CloudVertex),
    kMaxNativeCloudQuadsPerDraw * 6u * sizeof(GLushort)));

class Gles2CloudRenderer {
public:
    Gles2CloudRenderer() = default;
    ~Gles2CloudRenderer();
    Gles2CloudRenderer(const Gles2CloudRenderer&) = delete;
    Gles2CloudRenderer& operator=(const Gles2CloudRenderer&) = delete;

    bool prepare(const Gles2CloudVertex* vertices, std::size_t count);
    bool draw(GLuint shared_atlas, const float* mvp, const float offset[3],
              const float colors[16], const float white_uv[2], float cloud_fog_end);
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
    std::size_t quad_count_ = 0;
    GLsizei batch_index_count_ = 0;
    std::vector<GLushort> indices_;
    GLint mvp_ = -1;
    GLint atlas_ = -1;
    GLint offset_ = -1;
    GLint colors_ = -1;
    GLint white_uv_ = -1;
    GLint fog_end_ = -1;
    std::thread::id owner_thread_{};
    bool owner_thread_set_ = false;
    char error_[512] = {};
};

} // namespace pavo
