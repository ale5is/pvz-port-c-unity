#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>
#include <thread>

namespace pavo {

struct Gles2BorderTransforms {
    float color[4];
    float model_offset[3];
    float texture_offset;
};
static_assert(offsetof(Gles2BorderTransforms, color) == 0);
static_assert(offsetof(Gles2BorderTransforms, model_offset) == 16);
static_assert(offsetof(Gles2BorderTransforms, texture_offset) == 28);
static_assert(sizeof(Gles2BorderTransforms) == 32);

class Gles2BorderRenderer {
public:
    Gles2BorderRenderer() = default;
    ~Gles2BorderRenderer();
    Gles2BorderRenderer(const Gles2BorderRenderer&) = delete;
    Gles2BorderRenderer& operator=(const Gles2BorderRenderer&) = delete;

    bool initialize(const std::uint8_t* mip_chain, std::size_t mip_bytes,
                    std::uint32_t width, std::uint32_t height, std::uint32_t levels);
    bool prepare(const float* vertices, bool rebuilt);
    bool draw(const float* mvp, const Gles2BorderTransforms& transforms,
              const std::uint32_t* sides, std::size_t side_count);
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
    GLuint forcefield_texture_ = 0;
    GLint mvp_ = -1;
    GLint color_ = -1;
    GLint offset_ = -1;
    GLint texture_offset_ = -1;
    GLint sampler_ = -1;
    bool resident_vertices_ = false;
    std::thread::id owner_thread_{};
    bool owner_thread_set_ = false;
    char error_[512] = {};
};

} // namespace pavo
