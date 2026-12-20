#pragma once

#include <GLES2/gl2.h>
#include <cstddef>
#include <cstdint>
#include <string>
#include <thread>
#include <vector>

namespace pavo {

struct Gles2HudVertex {
    float position[2];
    float uv[2];
    std::uint8_t color[4];
    float depth;
    float glint_uv[2];
    float text;
};
static_assert(sizeof(Gles2HudVertex) == 36, "Rust/C++ HUD vertex ABI mismatch");

struct Gles2HudRun {
    std::uint32_t first_vertex;
    std::uint32_t vertex_count;
    std::uint32_t blend;
    std::uint32_t scissor[4];
};
static_assert(sizeof(Gles2HudRun) == 28, "Rust/C++ HUD run ABI mismatch");

struct Gles2HudPatch {
    std::uint32_t x, y, width, height;
    const std::uint8_t* rgba;
};
static_assert(offsetof(Gles2HudPatch, rgba) == 16, "Rust/C++ HUD patch ABI mismatch");

struct Gles2ScreenVertex {
    float position[2];
    float uv[2];
    float rect[4];
    float color[4];
};
static_assert(sizeof(Gles2ScreenVertex) == 48, "Frame v1 screen vertex ABI mismatch");
static_assert(offsetof(Gles2ScreenVertex, uv) == 8, "Frame v1 screen UV offset mismatch");
static_assert(offsetof(Gles2ScreenVertex, rect) == 16, "Frame v1 screen rect offset mismatch");
static_assert(offsetof(Gles2ScreenVertex, color) == 32, "Frame v1 screen color offset mismatch");

struct Gles2ScreenQuad {
    Gles2ScreenVertex vertices[4];
    std::uint32_t blend_tag;
    std::uint32_t sampling;
};
static_assert(sizeof(Gles2ScreenQuad) == 200, "Frame v1 screen quad ABI mismatch");
static_assert(offsetof(Gles2ScreenQuad, blend_tag) == 192, "Frame v1 screen blend offset mismatch");
static_assert(offsetof(Gles2ScreenQuad, sampling) == 196, "Frame v1 screen sampling offset mismatch");

struct Gles2HudFrame {
    float gui_width, gui_height, scale, glint_alpha;
    float end_portal[12];
    const Gles2HudVertex* vertices;
    std::size_t vertex_count;
    const Gles2HudRun* runs;
    std::size_t run_count;
    const Gles2HudPatch* patches;
    std::size_t patch_count;
};

class Gles2HudRenderer {
public:
    Gles2HudRenderer() = default;
    ~Gles2HudRenderer();
    Gles2HudRenderer(const Gles2HudRenderer&) = delete;
    Gles2HudRenderer& operator=(const Gles2HudRenderer&) = delete;
    Gles2HudRenderer(Gles2HudRenderer&&) = delete;
    Gles2HudRenderer& operator=(Gles2HudRenderer&&) = delete;
    bool initialize(const std::uint8_t* atlas_rgba, int atlas_width, int atlas_height,
                    const std::uint8_t* glint_rgba, int glint_width, int glint_height,
                    const std::uint8_t* glint_armor_rgba, int glint_armor_width, int glint_armor_height);
    bool upload_patches(const Gles2HudPatch* patches, std::size_t patch_count);
    bool draw(const Gles2HudFrame& frame, int framebuffer_width, int framebuffer_height);
    bool supports_screen_quads(int atlas_width, int atlas_height) const;
    bool draw_screen_quads(const Gles2ScreenQuad* quads, std::size_t quad_count,
                           int framebuffer_width, int framebuffer_height);
    void release();
    void abandon_context() noexcept;
    const char* last_error() const { return error_.c_str(); }
    // The shared HudAtlas also contains the entity/environment rain and snow sprites.
    // Weather borrows this exact texture; it must never sample the terrain sprite atlas.
    GLuint shared_entity_atlas_texture() const { return atlas_texture_; }
    int shared_entity_atlas_width() const { return atlas_width_; }
    int shared_entity_atlas_height() const { return atlas_height_; }
    GLuint glint_texture() const { return glint_texture_; }
    GLuint glint_armor_texture() const { return glint_armor_texture_; }

private:
    GLuint program_ = 0;
    GLuint crosshair_program_ = 0;
    GLuint portal_program_ = 0;
    GLuint screen_program_ = 0;
    GLuint vertex_buffer_ = 0;
    GLuint screen_vertex_buffer_ = 0;
    GLuint atlas_texture_ = 0;
    GLuint glint_texture_ = 0;
    GLuint glint_armor_texture_ = 0;
    GLint position_ = -1, uv_ = -1, color_ = -1, depth_ = -1, glint_uv_ = -1;
    GLint screen_ = -1, atlas_sampler_ = -1, glint_sampler_ = -1;
    GLint portal_ = -1;
    GLint crosshair_screen_ = -1, crosshair_atlas_sampler_ = -1;
    GLint portal_screen_ = -1, portal_atlas_sampler_ = -1, portal_uniform_ = -1;
    GLint screen_atlas_sampler_ = -1, screen_atlas_size_ = -1;
    GLint screen_clamp_ = -1, screen_vignette_ = -1;
    bool screen_fragment_highp_ = false;
    std::size_t vertex_capacity_ = 0;
    int atlas_width_ = 0, atlas_height_ = 0;
    std::string error_;
    std::thread::id owner_thread_{};
    bool owner_thread_set_ = false;

    bool bind_or_check_owner_thread(const char* operation);
    bool check_owner_thread(const char* operation);
    bool create_program();
    bool upload_texture(GLuint* texture, const std::uint8_t* pixels, int width, int height,
                        GLint wrap, GLint filter);
};

} // namespace pavo
