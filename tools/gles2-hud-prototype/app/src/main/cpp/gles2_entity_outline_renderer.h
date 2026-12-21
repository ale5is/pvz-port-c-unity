#pragma once

#include <GLES2/gl2.h>
#include "gles2_entity_outline_contract.h"
#include "gles2_terrain_renderer.h"

#include <cstddef>
#include <thread>

namespace pavo {

// Horizon's field-40 Entity Vertex is converted by the integration layer to
// Gles2TerrainVertex. This pass reads only position (float3 at byte 0), direct
// entity UV (float2 at byte 12), and RGBA8 colour (byte4 at byte 36). It does
// not interpret terrain atlas coordinates, light, overlay, normal, or glint.
//
// All methods that issue GL calls must be invoked on the thread which first
// calls initialize(), while that thread owns the current EGL context. Call
// release() before destroying the context; after context loss call
// abandon_context() instead (it performs no GL calls).
class Gles2EntityOutlineRenderer {
public:
    Gles2EntityOutlineRenderer() = default;
    ~Gles2EntityOutlineRenderer();
    Gles2EntityOutlineRenderer(const Gles2EntityOutlineRenderer&) = delete;
    Gles2EntityOutlineRenderer& operator=(const Gles2EntityOutlineRenderer&) = delete;

    bool initialize();
    // Allocates/replaces the two bounded RGBA8 targets transactionally.
    bool resize(int drawable_width, int drawable_height);
    // Call before the frame's back-buffer clear. This is the only per-frame
    // operation that may resize targets or upload vertices. Empty input clears
    // the prepared batch without allocating or uploading anything.
    bool prepare(const Gles2TerrainVertex* vertices, std::size_t vertex_count,
                 GLuint entity_atlas_texture, int entity_atlas_width,
                 int entity_atlas_height, int drawable_width, int drawable_height,
                 const float* entity_mvp);
    // Draw the already-prepared batch without allocating, resizing, or
    // uploading. Invoke after the hand and before the crosshair.
    bool draw(const float* entity_mvp);

    void release();
    void abandon_context() noexcept;

    const char* last_error() const noexcept { return error_; }
    int target_width() const noexcept { return target_width_; }
    int target_height() const noexcept { return target_height_; }

private:
    bool bind_or_check_owner_thread(const char* operation);
    bool check_owner_thread(const char* operation);
    bool create_programs();
    bool create_targets(int width, int height);
    bool ensure_vertex_capacity(std::size_t count);
    bool check_gl(const char* operation);
    void set_error(const char* message);

    GLuint silhouette_program_ = 0;
    GLuint sobel_program_ = 0;
    GLuint blur_x_program_ = 0;
    GLuint blur_y_program_ = 0;
    GLuint blit_program_ = 0;
    GLint silhouette_mvp_ = -1;
    GLint silhouette_atlas_ = -1;
    GLint sobel_source_ = -1;
    GLint blur_x_source_ = -1;
    GLint blur_y_source_ = -1;
    GLint blit_source_ = -1;
    GLint sobel_texel_ = -1;
    GLint blur_x_texel_ = -1;
    GLint blur_y_texel_ = -1;
    GLuint vertex_buffer_ = 0;
    GLuint quad_buffer_ = 0;
    GLuint index_buffer_ = 0;
    std::size_t vertex_capacity_ = 0;
    GLuint framebuffer_ = 0;
    GLuint outline_texture_ = 0;
    GLuint swap_texture_ = 0;
    int target_width_ = 0;
    int target_height_ = 0;
    std::size_t prepared_vertex_count_ = 0;
    GLuint prepared_atlas_texture_ = 0;
    std::thread::id owner_thread_;
    bool owner_thread_set_ = false;
    bool initialized_ = false;
    char error_[512] = {};
};

}  // namespace pavo
