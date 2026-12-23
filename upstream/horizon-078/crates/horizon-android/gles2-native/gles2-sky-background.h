#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>

namespace pavo {

class Gles2SkyBackground {
public:
    bool initialize();
    bool initialize_title_panorama();
    bool set_title_panorama(std::uint32_t size, const std::uint8_t* rgba, std::size_t length);
    bool draw_title_panorama(const float view_proj[16]);
    bool draw(const float inverse_view[16], float aspect, float tan_half_fov,
              const float fog_color[4], const float sky_color[3],
              const float sunrise[4], const float sunrise_fan[32][4],
              float sky_fog_end, float cloud_fog_end, bool dark_disc);
    void abandon_context() noexcept;
    void release();
    const char* last_error() const noexcept { return error_; }

private:
    GLuint program_ = 0;
    GLuint vertex_buffer_ = 0;
    GLint inverse_view_ = -1;
    GLint aspect_ = -1;
    GLint tan_half_fov_ = -1;
    GLint fog_color_ = -1;
    GLint sky_color_ = -1;
    GLint sunrise_ = -1;
    GLint sunrise_fan_ = -1;
    GLint sky_fog_end_ = -1;
    GLint cloud_fog_end_ = -1;
    GLint dark_disc_ = -1;
    GLuint panorama_program_ = 0;
    GLuint panorama_vertex_buffer_ = 0;
    GLuint panorama_texture_ = 0;
    GLint panorama_view_proj_ = -1;
    GLint panorama_sampler_ = -1;
    bool panorama_ready_ = false;
    char error_[256]{};
};

}  // namespace pavo
