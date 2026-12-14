#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <thread>

namespace pavo {

class Gles2StarsRenderer {
public:
    Gles2StarsRenderer() = default;
    ~Gles2StarsRenderer();
    Gles2StarsRenderer(const Gles2StarsRenderer&) = delete;
    Gles2StarsRenderer& operator=(const Gles2StarsRenderer&) = delete;

    bool prepare(const float* xyz, std::size_t vertex_count);
    bool draw(const float clip_from_sky[16], float brightness);
    void release();
    void abandon_context() noexcept;
    const char* last_error() const noexcept { return error_; }

private:
    bool bind_or_check_owner_thread(const char* operation);
    bool check_owner_thread(const char* operation);
    bool create_program();

    GLuint program_ = 0;
    GLuint vertex_buffer_ = 0;
    GLsizei vertex_count_ = 0;
    GLint clip_from_sky_ = -1;
    GLint color_ = -1;
    std::thread::id owner_thread_{};
    bool owner_thread_set_ = false;
    char error_[384]{};
};

} // namespace pavo
