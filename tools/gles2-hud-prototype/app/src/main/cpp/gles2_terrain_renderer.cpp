#include "gles2_terrain_renderer.h"
#include "gles2_end_portal_contract.h"
#include "gles2_energy_swirl_contract.h"
#include "gles2_glint_phase.h"
#include "gles2_section_visibility.h"
#include "gles2_lightning_batch_contract.h"
#include "gles2_terrain_partition.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <iterator>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace pavo {
namespace {

void clear_gl_errors() {
    // GL errors are sticky across renderers sharing this context. Bound the
    // drain so a broken driver cannot trap the render thread indefinitely.
    for (int i = 0; i < 16; ++i) {
        if (glGetError() == GL_NO_ERROR) break;
    }
}

bool has_gl_extension(const char* extensions, const char* extension) {
    if (!extensions || !extension || extension[0] == '\0' ||
        std::strchr(extension, ' ') != nullptr) {
        return false;
    }
    const std::size_t extension_length = std::strlen(extension);
    const char* match = extensions;
    while ((match = std::strstr(match, extension)) != nullptr) {
        const bool left_boundary = match == extensions || match[-1] == ' ';
        const char next = match[extension_length];
        const bool right_boundary = next == '\0' || next == ' ';
        if (left_boundary && right_boundary) return true;
        match += extension_length;
    }
    return false;
}

class TerrainDrawBindings {
public:
    TerrainDrawBindings() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &framebuffer_);
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture0_);
        glActiveTexture(GL_TEXTURE1);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture1_);
        glActiveTexture(GL_TEXTURE2);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture2_);
        glActiveTexture(GL_TEXTURE3);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetFloatv(GL_DEPTH_RANGE, depth_range_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
        glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode_);
        glGetIntegerv(GL_FRONT_FACE, &front_face_);
        glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &polygon_offset_factor_);
        glGetFloatv(GL_POLYGON_OFFSET_UNITS, &polygon_offset_units_);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        polygon_offset_enabled_ = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }

    ~TerrainDrawBindings() {
        glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(framebuffer_));
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture0_));
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture1_));
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture2_));
        glActiveTexture(GL_TEXTURE3);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture3_));
        glActiveTexture(static_cast<GLenum>(active_texture_));
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glDepthRangef(depth_range_[0], depth_range_[1]);
        glDepthFunc(static_cast<GLenum>(depth_func_));
        glDepthMask(depth_mask_);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_),
                                static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_),
                            static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_),
                            static_cast<GLenum>(blend_dst_alpha_));
        restore_capability(GL_SCISSOR_TEST, scissor_enabled_);
        restore_capability(GL_STENCIL_TEST, stencil_enabled_);
        glCullFace(static_cast<GLenum>(cull_mode_));
        glFrontFace(static_cast<GLenum>(front_face_));
        glPolygonOffset(polygon_offset_factor_, polygon_offset_units_);
        restore_capability(GL_CULL_FACE, cull_enabled_);
        restore_capability(GL_POLYGON_OFFSET_FILL, polygon_offset_enabled_);
        restore_capability(GL_DEPTH_TEST, depth_enabled_);
        restore_capability(GL_BLEND, blend_enabled_);
        glUseProgram(static_cast<GLuint>(program_));
    }

    TerrainDrawBindings(const TerrainDrawBindings&) = delete;
    TerrainDrawBindings& operator=(const TerrainDrawBindings&) = delete;

private:
    static void restore_capability(GLenum capability, GLboolean enabled) {
        if (enabled) glEnable(capability);
        else glDisable(capability);
    }
    GLint program_ = 0;
    GLint framebuffer_ = 0;
    GLint active_texture_ = GL_TEXTURE0;
    GLint texture0_ = 0;
    GLint texture1_ = 0;
    GLint texture2_ = 0;
    GLint texture3_ = 0;
    GLint array_buffer_ = 0;
    GLint depth_func_ = GL_LEQUAL;
    GLint cull_mode_ = GL_BACK;
    GLint front_face_ = GL_CCW;
    GLfloat polygon_offset_factor_ = 0.0f;
    GLfloat polygon_offset_units_ = 0.0f;
    GLint blend_equation_rgb_ = GL_FUNC_ADD;
    GLint blend_equation_alpha_ = GL_FUNC_ADD;
    GLint blend_src_rgb_ = GL_ONE;
    GLint blend_dst_rgb_ = GL_ZERO;
    GLint blend_src_alpha_ = GL_ONE;
    GLint blend_dst_alpha_ = GL_ZERO;
    GLboolean color_mask_[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    GLboolean depth_mask_ = GL_TRUE;
    GLfloat depth_range_[2] = {0.0f, 1.0f};
    GLboolean scissor_enabled_ = GL_FALSE;
    GLboolean stencil_enabled_ = GL_FALSE;
    GLboolean cull_enabled_ = GL_FALSE;
    GLboolean polygon_offset_enabled_ = GL_FALSE;
    GLboolean depth_enabled_ = GL_FALSE;
    GLboolean blend_enabled_ = GL_FALSE;
};
class VertexAttribState {
public:
    static constexpr GLuint kFirstAttribute = 0;
    static constexpr GLuint kAttributeCount = 8;

    VertexAttribState() {
        for (GLuint index = kFirstAttribute; index < kFirstAttribute + kAttributeCount; ++index) {
            Attribute& attribute = attributes_[index];
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &attribute.enabled);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_SIZE, &attribute.size);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_TYPE, &attribute.type);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &attribute.normalized);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &attribute.stride);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &attribute.buffer);
            glGetVertexAttribPointerv(index, GL_VERTEX_ATTRIB_ARRAY_POINTER, &attribute.pointer);
        }
    }

    ~VertexAttribState() {
        GLint current_array_buffer = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &current_array_buffer);
        for (GLuint index = kFirstAttribute; index < kFirstAttribute + kAttributeCount; ++index) {
            const Attribute& attribute = attributes_[index];
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(attribute.buffer));
            glVertexAttribPointer(index, attribute.size, static_cast<GLenum>(attribute.type),
                                  static_cast<GLboolean>(attribute.normalized),
                                  attribute.stride, attribute.pointer);
            if (attribute.enabled) glEnableVertexAttribArray(index);
            else glDisableVertexAttribArray(index);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(current_array_buffer));
    }

    VertexAttribState(const VertexAttribState&) = delete;
    VertexAttribState& operator=(const VertexAttribState&) = delete;

private:
    struct Attribute {
        GLint enabled = GL_FALSE;
        GLint size = 4;
        GLint type = GL_FLOAT;
        GLint normalized = GL_FALSE;
        GLint stride = 0;
        GLint buffer = 0;
        void* pointer = nullptr;
    };
    Attribute attributes_[kAttributeCount];
};

class TextureUploadState {
public:
    explicit TextureUploadState(GLenum texture_unit) : texture_unit_(texture_unit) {
        glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active_texture_);
        glGetIntegerv(GL_UNPACK_ALIGNMENT, &previous_unpack_alignment_);
        glActiveTexture(texture_unit_);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous_texture_binding_);
    }

    ~TextureUploadState() {
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(previous_texture_binding_));
        glPixelStorei(GL_UNPACK_ALIGNMENT, previous_unpack_alignment_);
        glActiveTexture(static_cast<GLenum>(previous_active_texture_));
    }

    TextureUploadState(const TextureUploadState&) = delete;
    TextureUploadState& operator=(const TextureUploadState&) = delete;

private:
    GLenum texture_unit_;
    GLint previous_active_texture_ = GL_TEXTURE0;
    GLint previous_texture_binding_ = 0;
    GLint previous_unpack_alignment_ = 4;
};

class ArrayBufferUploadState {
public:
    ArrayBufferUploadState() {
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer_binding_);
    }

    ~ArrayBufferUploadState() {
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer_binding_));
    }

    ArrayBufferUploadState(const ArrayBufferUploadState&) = delete;
    ArrayBufferUploadState& operator=(const ArrayBufferUploadState&) = delete;

private:
    GLint previous_array_buffer_binding_ = 0;
};

bool terrain_vertices_are_finite(const Gles2TerrainVertex* vertices, std::size_t count) {
    if (count != 0 && !vertices) return false;
    for (std::size_t i = 0; i < count; ++i) {
        const Gles2TerrainVertex& vertex = vertices[i];
        for (float value : vertex.position) {
            if (!std::isfinite(value)) return false;
        }
        for (float value : vertex.uv) {
            if (!std::isfinite(value)) return false;
        }
        for (float value : vertex.atlas_origin) {
            if (!std::isfinite(value)) return false;
        }
        for (float value : vertex.atlas_scale) {
            if (!std::isfinite(value)) return false;
        }
        for (float value : vertex.glint_uv) {
            if (!std::isfinite(value)) return false;
        }
        if (!std::isfinite(vertex.opaque_layer) || !std::isfinite(vertex.entity_tier)) return false;
    }
    return true;
}

bool rgba_byte_size(int width, int height, std::size_t* bytes) {
    if (!bytes || width <= 0 || height <= 0) return false;
    const std::size_t w = static_cast<std::size_t>(width);
    const std::size_t h = static_cast<std::size_t>(height);
    const std::size_t max_size = std::numeric_limits<std::size_t>::max();
    if (w > max_size / 4 || h > max_size / (w * 4)) return false;
    *bytes = w * h * 4;
    return *bytes <= static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max());
}

const char* kVertexShader = R"GLSL(#version 100
precision highp float;
attribute vec3 a_position;
attribute vec2 a_uv;
attribute vec2 a_atlas_origin;
attribute vec2 a_atlas_scale;
attribute vec4 a_color;
attribute vec2 a_light;
attribute vec2 a_material;
attribute vec2 a_opaque;
uniform mat4 u_mvp;
uniform float u_direct_uv;
uniform float u_nether_lighting;
uniform vec3 u_section_origin;
uniform vec3 u_camera_position;
uniform vec2 u_atlas_size;
uniform float u_sprite_size;
uniform int u_colored_light_count;
uniform vec4 u_colored_light_position_radius[16];
uniform vec4 u_colored_light_color_intensity[16];
uniform int u_dynamic_light_count;
uniform vec4 u_dynamic_lights[16];
// This stage uses at most 92 vertex-uniform vectors (32 colored-light, 16
// dynamic-light, 32 emissive-table, 3 light counts and 9 core vectors); GLES2
// guarantees 128. Keep the bounded arrays fixed at the Frame v1 limits.
uniform int u_emissive_layer_count;
uniform vec2 u_emissive_layers[32];
varying mediump vec2 v_uv;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_atlas_origin;
varying highp vec2 v_atlas_scale;
varying highp vec4 v_color;
#else
varying mediump vec2 v_atlas_origin;
varying mediump vec2 v_atlas_scale;
varying mediump vec4 v_color;
#endif
varying mediump vec2 v_light;
varying mediump vec2 v_material;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_glint_uv;
#else
varying mediump vec2 v_glint_uv;
#endif
varying mediump vec2 v_opaque;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_fog_distance;
#else
varying mediump vec2 v_fog_distance;
#endif
#if PAVO_FRAGMENT_HIGHP
varying highp vec3 v_local;
#else
varying mediump vec3 v_local;
#endif
varying mediump vec3 v_colored_light;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_emissive_origin;
#else
varying mediump vec2 v_emissive_origin;
#endif
float entity_directional_light(vec3 normal) {
    // Match Horizon's shipped entity.wgsl / light.glsl exactly: Nether
    // reverses only the vertical component of the second cardinal light.
    vec3 l0 = normalize(vec3(0.2, 1.0, -0.7));
    vec3 l1 = normalize(vec3(-0.2, u_nether_lighting > 0.5 ? -1.0 : 1.0, 0.7));
    return min(1.0, (max(0.0, dot(l0, normal)) +
                     max(0.0, dot(l1, normal))) * 0.6 + 0.4);
}

vec3 native_colored_light(vec3 camera_relative_position) {
    vec3 accumulated = vec3(0.0);
    for (int i = 0; i < 16; ++i) {
        if (i >= u_colored_light_count) break;
        vec4 position_radius = u_colored_light_position_radius[i];
        vec4 color_intensity = u_colored_light_color_intensity[i];
        float distance_to_light = length(camera_relative_position - position_radius.xyz);
        float falloff = max(0.0, 1.0 - distance_to_light / position_radius.w);
        accumulated += color_intensity.rgb * falloff * color_intensity.a;
    }
    return min(accumulated, vec3(1.0));
}
float native_dynamic_block_light(vec3 camera_relative_position) {
    float level = 0.0;
    for (int i = 0; i < 16; ++i) {
        if (i >= u_dynamic_light_count) break;
        vec4 light = u_dynamic_lights[i];
        level = max(level, light.w - length(camera_relative_position - light.xyz));
    }
    return level * 16.0;
}
void main() {
    vec3 world_position = a_position + u_section_origin;
    // Horizon section/LOD keys and uploaded vertices stay in world coordinates.
    // Frame::view_proj contains rotation/projection and bob/spin, but no camera
    // translation: section geometry must enter clip space camera-relative.
    vec4 clip = u_mvp * vec4(world_position - u_camera_position, 1.0);
    // Horizon's WGPU projection uses [0, 1] NDC Z; GLES2 clips in [-1, 1].
    // Remap after the complete MVP so window depth remains exactly reversed-Z.
    clip.z = 2.0 * clip.z - clip.w;
    gl_Position = clip;
    v_uv = a_uv;
    // Entity portal quads need the projected clip position for textureProj.
    // v_local is otherwise used only by the terrain LOD fade; direct-UV
    // entity draws disable that fade, so reuse the existing varying budget.
    v_local = u_direct_uv > 0.5
        ? vec3(clip.xy * 0.5 + vec2(clip.w * 0.5), clip.w)
        : a_position;
    if (u_direct_uv > 0.5) {
        float normal_w = a_atlas_scale.y;
        float cull_back = (normal_w > 0.0 && normal_w < 0.5) ? 1.0 : 0.0;
        vec3 front_color = a_color.rgb;
        vec3 back_color = a_color.rgb;
        if (abs(normal_w) >= 0.5) {
            vec3 normal = vec3(a_atlas_origin, a_atlas_scale.x);
            front_color *= entity_directional_light(normal);
            if (normal_w < 0.0) {
                back_color *= entity_directional_light(-normal);
            } else {
                back_color = front_color;
            }
        }
        // Direct-UV entity draws reuse the atlas varyings for the separately
        // shaded back-face colour and the flat-per-quad cull marker. The Rust
        // preflight validates that cull mode is uniform across each quad.
        v_atlas_origin = back_color.rg;
        v_atlas_scale = vec2(back_color.b, cull_back);
        v_color = vec4(front_color, a_color.a);
    } else {
        v_atlas_origin = a_atlas_origin;
        v_atlas_scale = a_atlas_scale;
        v_color = a_color;
    }
    v_material = a_material;
    // Attribute 7 is a normalized byte pair for terrain, but direct-UV entity
    // draws bind the same slot as two floats containing Vertex::glint_uv.
    v_glint_uv = a_opaque;
    v_opaque = a_opaque;
    vec3 camera_relative_position = world_position - u_camera_position;
    v_light = a_light * 255.0;
    // Frame v1 field 44 is already applied on the CPU for direct-UV entities
    // and weather. Terrain vertices use the pinned WGPU max(level-distance)
    // rule here; do not double-apply it to the direct-UV entity batch.
    if (u_direct_uv < 0.5) {
        v_light.y = max(v_light.y, native_dynamic_block_light(camera_relative_position));
    }
    v_fog_distance = vec2(
        length(camera_relative_position),
        max(length(camera_relative_position.xz), abs(camera_relative_position.y)));
    v_colored_light = native_colored_light(camera_relative_position);
    v_emissive_origin = vec2(-1.0);
    if (u_direct_uv < 0.5 && u_emissive_layer_count > 0 && u_sprite_size > 0.0 &&
        u_atlas_size.x > 0.0 && u_atlas_size.y > 0.0) {
        float cell_size = u_sprite_size + 2.0;
        float columns = floor(u_atlas_size.x / cell_size + 0.5);
        vec2 base_cell = floor((a_atlas_origin * u_atlas_size - 1.0) / cell_size + 0.5);
        float base_layer = base_cell.y * columns + base_cell.x;
        float overlay_layer = -1.0;
        // Field 46 is strictly sorted by base layer. A fixed six-step
        // lower-bound search avoids 32 comparisons for every terrain vertex.
        int low = 0;
        int high = u_emissive_layer_count;
        for (int step = 0; step < 6; ++step) {
            if (low < high) {
                int middle = low + (high - low) / 2;
                if (u_emissive_layers[middle].x < base_layer) {
                    low = middle + 1;
                } else {
                    high = middle;
                }
            }
        }
        if (low < u_emissive_layer_count) {
            float candidate_layer = u_emissive_layers[low].x;
            if (abs(candidate_layer - base_layer) < 0.5) {
                overlay_layer = u_emissive_layers[low].y;
            }
        }
        if (overlay_layer >= 0.0 && columns > 0.0) {
            vec2 overlay_cell = vec2(mod(overlay_layer, columns), floor(overlay_layer / columns));
            v_emissive_origin = (overlay_cell * cell_size + 1.0) / u_atlas_size;
        }
    }
}
)GLSL";

const char* kSolidFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_terrain_atlas;
uniform sampler2D u_lightmap;
uniform vec2 u_atlas_size;
uniform float u_sprite_size;
uniform float u_direct_uv;
uniform float u_nether_lighting;
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
varying mediump vec2 v_uv;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_atlas_origin;
varying highp vec2 v_atlas_scale;
varying highp vec4 v_color;
#else
varying mediump vec2 v_atlas_origin;
varying mediump vec2 v_atlas_scale;
varying mediump vec4 v_color;
#endif
varying mediump vec2 v_light;
varying mediump vec2 v_material;
varying mediump vec2 v_opaque;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_fog_distance;
#else
varying mediump vec2 v_fog_distance;
#endif
varying mediump vec3 v_colored_light;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_emissive_origin;
#else
varying mediump vec2 v_emissive_origin;
#endif

uniform float u_lod_fade_code;
uniform float u_lod_level;
uniform float u_section_visibility;
#if PAVO_FRAGMENT_HIGHP
varying highp vec3 v_local;
#else
varying mediump vec3 v_local;
#endif
#ifdef PAVO_NO_STANDARD_DERIVATIVES
bool lod_faded() { return false; }
#else
float lod_bayer4(vec2 p) {
    float x = mod(p.x, 4.0);
    float y = mod(p.y, 4.0);
    if (y < 0.5) { if (x < 0.5) return 0.0; if (x < 1.5) return 8.0; if (x < 2.5) return 2.0; return 10.0; }
    if (y < 1.5) { if (x < 0.5) return 12.0; if (x < 1.5) return 4.0; if (x < 2.5) return 14.0; return 6.0; }
    if (y < 2.5) { if (x < 0.5) return 3.0; if (x < 1.5) return 11.0; if (x < 2.5) return 1.0; return 9.0; }
    if (x < 0.5) return 15.0; if (x < 1.5) return 7.0; if (x < 2.5) return 13.0; return 5.0;
}
bool lod_faded() {
    if (u_lod_fade_code < 0.5) return false;
    float code = max(u_lod_fade_code - 1.0, 0.0);
    float encoded_step = mod(code, 129.0);
    float fade_out = step(64.0, encoded_step);
    float progress = mix(encoded_step, encoded_step - 64.0, fade_out) / 64.0;
    float cell_size = exp2(max(u_lod_level, 4.0));
    vec2 column = floor(v_local.xz / cell_size);
    // GLES2 GLSL ES 1.00 lacks integer bitwise operators; this float hash
    // staggers columns. The CPU helper keeps Horizon's exact 32-bit reference.
    float hash_value = fract(sin(dot(column, vec2(127.1, 311.7))) * 43758.5453);
    float start = hash_value * 0.5;
    float ramp = clamp((progress - start) * 2.0, 0.0, 1.0);
    float shown = mix(ramp, 1.0 - ramp, fade_out);
    vec3 dx = dFdx(v_local);
    vec3 dy = dFdy(v_local);
    vec3 normal = abs(cross(dx, dy));
    vec2 plane = v_local.xy;
    if (normal.x >= normal.y && normal.x >= normal.z) plane = v_local.yz;
    else if (normal.y >= normal.z) plane = v_local.xz;
    float pixel = max(length(dx), length(dy));
    float unit = exp2(ceil(log2(max(pixel * 1.5, 1.0 / 16.0))));
    vec2 pattern_cell = mod(floor(plane / unit), 4.0);
    return (lod_bayer4(pattern_cell) + 0.5) / 16.0 >= shown;
}
#endif

void main() {
    if (lod_faded()) discard;
    vec2 atlas_uv;
    vec2 half_texel = 0.5 / u_atlas_size;
    vec2 tile_uv = vec2(0.0);
    if (u_direct_uv > 0.5) {
        atlas_uv = v_uv;
    } else {
        vec2 local_uv = v_uv - max(ceil(v_uv) - 1.0, vec2(0.0));
        tile_uv = (local_uv * max(u_sprite_size - 1.0, 0.0) + 0.5) / u_atlas_size;
        atlas_uv = clamp(v_atlas_origin + tile_uv,
                         v_atlas_origin + half_texel,
                         v_atlas_origin + v_atlas_scale - half_texel);
    }
    vec4 texel = texture2D(u_terrain_atlas, atlas_uv);
    if (texel.a < 0.5 && v_opaque.x < 0.5) discard;
    vec2 light_uv = clamp(vec2(v_light.y, v_light.x) / 256.0 + vec2(0.5 / 16.0),
                          vec2(0.5 / 16.0), vec2(15.5 / 16.0));
    vec3 light = texture2D(u_lightmap, light_uv).rgb;
    float overlay = mix(floor(v_material.y * 255.0 + 0.5),
                        floor(v_opaque.x + 0.5), step(0.5, u_direct_uv));
    // Match entity.wgsl's unlit overlays: celestial bodies, clouds, beacon
    // beams, End portals, breaking cracks and the related screen-space layers.
    if (overlay == 2.0 || overlay == 4.0 || overlay == 6.0 ||
        overlay == 9.0 || overlay == 10.0 || overlay == 11.0 || overlay == 12.0) {
        light = vec3(1.0);
    } else {
        light = min(light + v_colored_light, vec3(1.0));
    }
    // Vertex colour alpha carries packed flags, not entity emission. Horizon
    // transports the HDR tier separately in Vertex::layer bits 16..23.
    // Horizon marks HDR entity pixels in a later alpha-only framebuffer pass;
    // this material pass does not implement that mark or the HDR resolve.
    float emission = clamp(v_material.x * 119.0, 0.0, 1.0) *
                     (1.0 - step(0.5, u_direct_uv));
    light = mix(light, vec3(1.0), emission);
    vec4 color = vec4(texel.rgb * v_color.rgb * light, 1.0);
    float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);
    float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);
    float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);
    float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);
    float fog = max(environmental_fog, distance_fog);
    color.rgb = mix(u_fog_color.rgb, color.rgb, clamp(u_section_visibility, 0.0, 1.0));
    // terrain.wgsl fades section visibility first, then solid_finish applies
    // the emissive mask, and only then applies environmental/distance fog.
    if (u_direct_uv < 0.5 && v_emissive_origin.x >= 0.0) {
        vec2 emissive_uv = clamp(v_emissive_origin + tile_uv,
                                 v_emissive_origin + half_texel,
                                 v_emissive_origin + vec2(u_sprite_size) / u_atlas_size - half_texel);
        vec4 emissive_mask = texture2D(u_terrain_atlas, emissive_uv);
        color.rgb = mix(color.rgb, emissive_mask.rgb, emissive_mask.a);
    }
    color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);
    gl_FragColor = color;
}
)GLSL";

const char* kEntityShadowFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_terrain_atlas;
uniform sampler2D u_lightmap;
uniform vec2 u_atlas_size;
uniform float u_sprite_size;
uniform float u_direct_uv;
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
varying mediump vec2 v_uv;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_atlas_origin;
varying highp vec2 v_atlas_scale;
varying highp vec4 v_color;
#else
varying mediump vec2 v_atlas_origin;
varying mediump vec2 v_atlas_scale;
varying mediump vec4 v_color;
#endif
varying mediump vec2 v_light;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_fog_distance;
#else
varying mediump vec2 v_fog_distance;
#endif
varying mediump vec3 v_colored_light;

void main() {
    vec2 atlas_uv;
    if (u_direct_uv > 0.5) {
        atlas_uv = v_uv;
    } else {
        vec2 local_uv = v_uv - max(ceil(v_uv) - 1.0, vec2(0.0));
        vec2 half_texel = 0.5 / u_atlas_size;
        vec2 tile_uv = (local_uv * max(u_sprite_size - 1.0, 0.0) + 0.5) / u_atlas_size;
        atlas_uv = clamp(v_atlas_origin + tile_uv,
                         v_atlas_origin + half_texel,
                         v_atlas_origin + v_atlas_scale - half_texel);
    }
    vec4 texel = texture2D(u_terrain_atlas, atlas_uv);
    float tint_alpha = v_color.a;
    vec4 color = vec4(texel.rgb * v_color.rgb, texel.a * tint_alpha);
    vec2 light_uv = clamp(vec2(v_light.y, v_light.x) / 256.0 + vec2(0.5 / 16.0),
                          vec2(0.5 / 16.0), vec2(15.5 / 16.0));
    vec3 light = texture2D(u_lightmap, light_uv).rgb;
    // entity.wgsl::shadow_color multiplies by the interpolated light_color,
    // which includes the bounded colored-light contribution from entity_vertex.
    light = min(light + v_colored_light, vec3(1.0));
    color.rgb *= light;
    float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);
    float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);
    float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);
    float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);
    float fog = max(environmental_fog, distance_fog);
    color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);
    // Unlike ordinary entities, shadow blobs deliberately do not alpha-discard.
    gl_FragColor = color;
}
)GLSL";

const char* kEnergySwirlFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_terrain_atlas;
uniform vec2 u_atlas_size;
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
varying mediump vec2 v_uv;
#if PAVO_FRAGMENT_HIGHP
varying highp vec4 v_color;
#else
varying mediump vec4 v_color;
#endif
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_glint_uv;
varying highp vec2 v_fog_distance;
#else
varying mediump vec2 v_glint_uv;
varying mediump vec2 v_fog_distance;
#endif

void main() {
    // Vertex::light and Vertex::color each carry two normalized u16 values.
    // Decode the color bytes without forming an intermediate above 257, which
    // keeps the fallback mediump path inside GLES2's guaranteed range.
    vec4 bytes = floor(v_color * 255.0 + 0.5);
    vec2 low = vec2(bytes.r, bytes.b) / 255.0;
    vec2 high = vec2(bytes.g, bytes.a) / 255.0;
    vec2 sprite_size = (low + high * 256.0) / 257.0;
    vec2 origin = floor(v_glint_uv * u_atlas_size + vec2(0.5));
    vec2 extent = max(floor(sprite_size * u_atlas_size + vec2(0.5)), vec2(1.0));
    vec2 local = min(floor(fract(v_uv) * extent), extent - vec2(1.0));
    vec2 atlas_uv = (origin + local + vec2(0.5)) / u_atlas_size;
    vec4 texel = texture2D(u_terrain_atlas, atlas_uv);
    if (texel.a < 0.1) discard;
    vec4 color = vec4(texel.rgb * (128.0 / 255.0), texel.a);
    float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);
    float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);
    float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);
    float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);
    float fog = max(environmental_fog, distance_fog) * u_fog_color.a;
    color.rgb = mix(color.rgb, u_fog_color.rgb, fog);
    gl_FragColor = color;
}
)GLSL";

const char* kWaterMaskFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
void main() {
    // Horizon's WATER_MASK fragment shader writes depth only; the native pass
    // disables every colour channel and deliberately performs no alpha test.
    gl_FragColor = vec4(0.0);
}
)GLSL";

const char* kTranslucentFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_terrain_atlas;
uniform sampler2D u_lightmap;
uniform sampler2D u_glint_item;
uniform sampler2D u_glint_armor;
uniform float u_glint_alpha;
uniform float u_glint_offset_u;
uniform float u_glint_offset_v;
uniform vec2 u_atlas_size;
uniform float u_sprite_size;
uniform float u_direct_uv;
uniform vec4 u_end_portal_sprites[2];
uniform float u_shader_game_time;
uniform float u_celestial;
uniform float u_crumbling;
uniform vec2 u_crumbling_sprite;
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
varying mediump vec2 v_uv;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_atlas_origin;
varying highp vec2 v_atlas_scale;
varying highp vec4 v_color;
#else
varying mediump vec2 v_atlas_origin;
varying mediump vec2 v_atlas_scale;
varying mediump vec4 v_color;
#endif
varying mediump vec2 v_light;
varying mediump vec2 v_material;
varying mediump vec2 v_opaque;
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_glint_uv;
#else
varying mediump vec2 v_glint_uv;
#endif
#if PAVO_FRAGMENT_HIGHP
varying highp vec2 v_fog_distance;
varying highp vec3 v_local;
#else
varying mediump vec2 v_fog_distance;
varying mediump vec3 v_local;
#endif
varying mediump vec3 v_colored_light;
uniform float u_section_visibility;

vec3 portal_color(int index) {
    if (index == 0) return vec3(0.022087, 0.098399, 0.110818);
    if (index == 1) return vec3(0.011892, 0.095924, 0.089485);
    if (index == 2) return vec3(0.027636, 0.101689, 0.100326);
    if (index == 3) return vec3(0.046564, 0.109883, 0.114838);
    if (index == 4) return vec3(0.064901, 0.117696, 0.097189);
    if (index == 5) return vec3(0.063761, 0.086895, 0.123646);
    if (index == 6) return vec3(0.084817, 0.111994, 0.166380);
    if (index == 7) return vec3(0.097489, 0.154120, 0.091064);
    if (index == 8) return vec3(0.106152, 0.131144, 0.195191);
    if (index == 9) return vec3(0.097721, 0.110188, 0.187229);
    if (index == 10) return vec3(0.133516, 0.138278, 0.148582);
    if (index == 11) return vec3(0.070006, 0.243332, 0.235792);
    if (index == 12) return vec3(0.196766, 0.142899, 0.214696);
    if (index == 13) return vec3(0.047281, 0.315338, 0.321970);
    if (index == 14) return vec3(0.204675, 0.390010, 0.302066);
    if (index == 15) return vec3(0.080955, 0.314821, 0.661491);
    return vec3(0.0);
}

vec3 portal_sample(vec4 rect, vec4 projected) {
    vec2 st = fract(projected.xy / projected.w);
    return texture2D(u_terrain_atlas, rect.xy + st * rect.zw).rgb;
}

vec4 portal_layer(vec4 p, float layer) {
    // The loop supplies integer layers 1..16. Reduce the vanilla angle
    // modulo 360 before radians(): 8642 mod 360 = 2, 18 mod 360 = 18.
    // This keeps mediump-only GLES2 fragment hardware away from the original
    // ~2.2-million-degree intermediate while preserving the exact rotation.
    float a = radians(mod(layer * layer * 2.0 + layer * 18.0, 360.0));
    float c = cos(a);
    float s = sin(a);
    float k = (4.5 - layer / 4.0) * 2.0;
    vec4 v = vec4(k * (c * p.x - s * p.y),
                  k * (s * p.x + c * p.y), p.z, p.w);
    v = vec4(v.x + 17.0 / layer * v.w,
             v.y + (2.0 + layer / 1.5) * (u_shader_game_time * 1.5) * v.w,
             v.z, v.w);
    return vec4(0.5 * v.x + 0.25 * v.w,
                0.5 * v.y + 0.25 * v.w, v.z, v.w);
}

// OverlayTexture (pinned overlay.rs / entity.wgsl). The entity render type
// applies this texel over the model before multiplying the lightmap.
float white_overlay_alpha(float column) {
    if (column < 0.5) return 242.0 / 255.0;
    if (column < 1.5) return 229.0 / 255.0;
    if (column < 2.5) return 216.0 / 255.0;
    if (column < 3.5) return 203.0 / 255.0;
    if (column < 4.5) return 191.0 / 255.0;
    if (column < 5.5) return 178.0 / 255.0;
    if (column < 6.5) return 165.0 / 255.0;
    if (column < 7.5) return 152.0 / 255.0;
    if (column < 8.5) return 140.0 / 255.0;
    if (column < 9.5) return 127.0 / 255.0;
    if (column < 10.5) return 114.0 / 255.0;
    if (column < 11.5) return 101.0 / 255.0;
    if (column < 12.5) return 89.0 / 255.0;
    if (column < 13.5) return 76.0 / 255.0;
    return 63.0 / 255.0;
}

vec4 entity_overlay_texel(float overlay) {
    if (overlay == 1.0 || overlay == 8.0) {
        return vec4(1.0, 0.0, 0.0, 178.0 / 255.0);
    }
    if (overlay == 5.0) return vec4(1.0, 1.0, 1.0, 63.0 / 255.0);
    if (overlay >= 16.0 && overlay < 32.0) {
        return vec4(1.0, 1.0, 1.0, white_overlay_alpha(overlay - 16.0));
    }
    return vec4(1.0);
}

void main() {
    float overlay = mix(floor(v_material.y * 255.0 + 0.5),
                        floor(v_opaque.x + 0.5), step(0.5, u_direct_uv));
    if (u_direct_uv > 0.5 && (overlay == 9.0 || overlay == 10.0)) {
        // portal_cube emits position-only vertices (zero UV, colour, normal
        // and light). Reconstruct the exact projected texture coordinates
        // before the ordinary atlas sample/alpha-cutout/normal path.
        if (v_local.z <= 0.0001) discard;
        vec4 projected = vec4(v_local.xy, 0.0, v_local.z);
        vec3 portal = portal_sample(u_end_portal_sprites[0], projected) * portal_color(0);
        float layers = overlay == 9.0 ? 15.0 : 16.0;
        for (int i = 0; i < 16; ++i) {
            if (float(i) >= layers) break;
            portal += portal_sample(u_end_portal_sprites[1], portal_layer(projected, float(i + 1))) * portal_color(i);
        }
        vec4 color = vec4(portal, 1.0);
        float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);
        float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);
        float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);
        float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);
        float fog = max(environmental_fog, distance_fog);
        color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);
        gl_FragColor = color;
        return;
    }
    bool is_crumbling = u_crumbling > 0.5 && (overlay == 11.0 || overlay == 12.0);
    vec2 atlas_uv;
    if (u_direct_uv > 0.5) {
        if (is_crumbling) {
            // CRUMBLING_UV_BEGIN: the CPU copies exact stage rectangles into
            // a 4x3 grid of 64px slots. The interpolated stage index is 0..9.
            vec2 extent = max(floor(u_crumbling_sprite * u_atlas_size + 0.5), vec2(1.0));
            float stage = floor(v_glint_uv.x + 0.5);
            vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));
            vec2 origin = slot * 64.0;
            vec2 local = min(floor(fract(v_uv) * extent), extent - vec2(1.0));
            atlas_uv = (origin + local + vec2(0.5)) / u_atlas_size;
            // CRUMBLING_UV_END
        } else if (overlay == 6.0) {
            // BeaconRenderer packs the normalized sprite V origin/range in
            // Vertex::light. The converter preserves it in the spare glint-UV
            // attribute; match entity.wgsl's fract-based scrolling beam wrap.
            atlas_uv = vec2(v_uv.x,
                            v_glint_uv.x + fract(v_uv.y) * v_glint_uv.y);
        } else {
            atlas_uv = v_uv;
        }
    } else {
        vec2 local_uv = v_uv - max(ceil(v_uv) - 1.0, vec2(0.0));
        vec2 half_texel = 0.5 / u_atlas_size;
        vec2 tile_uv = (local_uv * max(u_sprite_size - 1.0, 0.0) + 0.5) / u_atlas_size;
        atlas_uv = clamp(v_atlas_origin + tile_uv,
                         v_atlas_origin + half_texel,
                         v_atlas_origin + v_atlas_scale - half_texel);
    }
    vec4 texel = texture2D(u_terrain_atlas, atlas_uv);
    vec2 light_uv = clamp(vec2(v_light.y, v_light.x) / 256.0 + vec2(0.5 / 16.0),
                          vec2(0.5 / 16.0), vec2(15.5 / 16.0));
    vec3 light = texture2D(u_lightmap, light_uv).rgb;
    // Match entity.wgsl's unlit overlays: celestial bodies, clouds, beacon
    // beams, End portals, breaking cracks and the related screen-space layers.
    if (overlay == 2.0 || overlay == 4.0 || overlay == 6.0 ||
        overlay == 9.0 || overlay == 10.0 || overlay == 11.0 || overlay == 12.0) {
        light = vec3(1.0);
    } else {
        light = min(light + v_colored_light, vec3(1.0));
    }
    // Lightning uses fs_celestial's straight texture * vertex colour * light,
    // retaining the packed alpha for SRC_ALPHA/ONE and bypassing entity fog.
    // Mode 2 is selected only for the validated seeded Frame v1 lightning batch.
    if (u_celestial > 1.5) {
        gl_FragColor = texel * v_color * vec4(light, 1.0);
        return;
    }
    // Match entity.wgsl::fs_sky_celestial. Add premultiplied sprite colour
    // and write the HDR tier mark into destination alpha for the later resolve.
    // This branch bypasses entity tint flags, alpha cutout, glint and fog.
    if (u_celestial > 0.5) {
        vec4 celestial_color = texel * v_color * vec4(light, 1.0);
        vec3 added = celestial_color.rgb * celestial_color.a;
        float tier = floor(v_opaque.y + 0.5);
        float effective_tier = tier > 0.0 ? min(tier, 4.0) : 4.0;
        float mark = 1.0 - 0.7 * (4.0 - effective_tier) / 4.0;
        float alpha = mark * smoothstep(0.1, 0.3,
                                        max(added.r, max(added.g, added.b)));
        gl_FragColor = vec4(added, alpha);
        return;
    }
    // Vertex colour alpha carries packed flags, not entity emission. Horizon
    // transports the HDR tier separately in Vertex::layer bits 16..23.
    // Horizon marks HDR entity pixels in a later alpha-only framebuffer pass;
    // this material pass does not implement that mark or the HDR resolve.
    float emission = clamp(v_material.x * 119.0, 0.0, 1.0) *
                     (1.0 - step(0.5, u_direct_uv));
    light = mix(light, vec3(1.0), emission);
    // Entity face-normal shading is performed per vertex. Direct-UV atlas
    // varyings now carry the back-face colour and flat cull marker.
    // Most direct-UV entity materials use vertex alpha for packed flags, so
    // restore it to one. Beacon overlay 6 is the exception: BeaconRenderer
    // encodes the translucent glow's 32/255 alpha in the vertex colour, and
    // entity.wgsl multiplies that alpha through the sampled beam texel.
    float tint_alpha = v_color.a;
    if (u_direct_uv > 0.5 && overlay != 6.0) tint_alpha = 1.0;
    vec3 entity_vertex_color = v_color.rgb;
    if (u_direct_uv > 0.5 && !gl_FrontFacing) {
        entity_vertex_color = vec3(v_atlas_origin, v_atlas_scale.x);
    }
    vec4 color = vec4(texel.rgb * entity_vertex_color, texel.a * tint_alpha);
    // Horizon entity.wgsl discards entity texels below alpha 0.1; terrain keeps its 0.01 threshold.
    float alpha_cutoff = mix(0.01, 0.1, step(0.5, u_direct_uv));
    if (color.a < alpha_cutoff) discard;
    // This varying is a constant 0/1 for every vertex of the quad (checked
    // before begin_frame), reproducing WGSL's flat Out.cull interpolation.
    if (u_direct_uv > 0.5 && v_atlas_scale.y > 0.5 && !gl_FrontFacing) discard;
    // Hurt (1/8), primed TNT (5), and creeper swelling (16..31) overlays
    // are mixed before the lightmap, exactly as entity.wgsl::entity_color.
    vec4 overlay_color = u_direct_uv > 0.5 ? entity_overlay_texel(overlay) : vec4(1.0);
    color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);
    color.rgb *= light;
    if ((overlay == 7.0 || overlay == 8.0 || overlay == 33.0) && u_glint_alpha > 0.0) {
        vec4 glint = u_glint_alpha * texture2D(u_glint_item, v_glint_uv);
        color.rgb += glint.rgb * glint.rgb;
        color.a = max(color.a, u_glint_alpha);
    }
    else if (overlay == 36.0 && u_glint_alpha > 0.0) {
        float angle = 0.17453292;
        float c = cos(angle);
        float sn = sin(angle);
        vec2 scaled = v_glint_uv * 0.16;
        vec2 armor_uv = vec2(scaled.x * c - scaled.y * sn - u_glint_offset_u,
                             scaled.x * sn + scaled.y * c + u_glint_offset_v);
        vec4 glint = u_glint_alpha * texture2D(u_glint_armor, armor_uv);
        color.rgb += glint.rgb * glint.rgb;
        color.a = max(color.a, u_glint_alpha);
    }
    float environmental_span = max(u_fog_range.y - u_fog_range.x, 0.0001);
    float distance_span = max(u_fog_range.w - u_fog_range.z, 0.0001);
    float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);
    float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);
    float fog = max(environmental_fog, distance_fog);
    color.rgb = mix(u_fog_color.rgb, color.rgb, clamp(u_section_visibility, 0.0, 1.0));
    color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);
    gl_FragColor = color;
}
)GLSL";

GLuint compile_shader(GLenum type, const char* source, bool fragment_highp,
                      char* error, std::size_t error_size) {
    // A stale error from an earlier GLES2 operation must not be attributed to
    // this allocation. Capture the result immediately, before any other GL call.
    clear_gl_errors();
    GLuint shader = glCreateShader(type);
    const GLenum create_error = glGetError();
    if (create_error != GL_NO_ERROR || !shader) {
        std::snprintf(error, error_size, "glCreateShader failed: 0x%x (shader %u)",
                      create_error, static_cast<unsigned>(shader));
        if (shader) glDeleteShader(shader);
        return 0;
    }
    std::string prepared_source(source);
    std::size_t define_at = prepared_source.find('\n');
    if (define_at == std::string::npos) {
        std::snprintf(error, error_size, "Shader source is missing its #version line");
        glDeleteShader(shader);
        return 0;
    }
    ++define_at;
    // Keep any #extension directive ahead of the shared precision define.
    while (prepared_source.compare(define_at, 10, "#extension") == 0) {
        const std::size_t extension_end = prepared_source.find('\n', define_at);
        if (extension_end == std::string::npos) break;
        define_at = extension_end + 1;
    }
    prepared_source.insert(define_at, fragment_highp
        ? "#define PAVO_FRAGMENT_HIGHP 1\n"
        : "#define PAVO_FRAGMENT_HIGHP 0\n");
    const char* prepared_source_ptr = prepared_source.c_str();
    glShaderSource(shader, 1, &prepared_source_ptr, nullptr);
    const GLenum source_error = glGetError();
    if (source_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "glShaderSource failed: 0x%x", source_error);
        glDeleteShader(shader);
        return 0;
    }
    glCompileShader(shader);
    const GLenum compile_error = glGetError();
    if (compile_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "glCompileShader failed: 0x%x", compile_error);
        glDeleteShader(shader);
        return 0;
    }
    GLint ok = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    const GLenum status_error = glGetError();
    if (status_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "glGetShaderiv(GL_COMPILE_STATUS) failed: 0x%x",
                      status_error);
        glDeleteShader(shader);
        return 0;
    }
    if (ok != GL_TRUE) {
        GLsizei written = 0;
        clear_gl_errors();
        glGetShaderInfoLog(shader, static_cast<GLsizei>(error_size), &written, error);
        const GLenum log_error = glGetError();
        if (log_error != GL_NO_ERROR) {
            std::snprintf(error, error_size,
                          "Shader compilation failed and glGetShaderInfoLog failed: 0x%x",
                          log_error);
        } else if (written <= 0) {
            std::snprintf(error, error_size, "Shader compilation failed (no driver log)");
        }
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

GLuint link_program(const char* fragment, bool fragment_highp, char* error, std::size_t error_size) {
    GLuint vertex_shader = compile_shader(GL_VERTEX_SHADER, kVertexShader, fragment_highp, error, error_size);
    if (!vertex_shader) return 0;
    GLuint fragment_shader = compile_shader(GL_FRAGMENT_SHADER, fragment, fragment_highp, error, error_size);
    if (!fragment_shader) {
        glDeleteShader(vertex_shader);
        return 0;
    }
    clear_gl_errors();
    GLuint program = glCreateProgram();
    const GLenum create_error = glGetError();
    if (create_error != GL_NO_ERROR || !program) {
        std::snprintf(error, error_size, "glCreateProgram failed: 0x%x (program %u)",
                      create_error, static_cast<unsigned>(program));
        if (program) glDeleteProgram(program);
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
        return 0;
    }
    glAttachShader(program, vertex_shader);
    glAttachShader(program, fragment_shader);
    glBindAttribLocation(program, 0, "a_position");
    glBindAttribLocation(program, 1, "a_uv");
    glBindAttribLocation(program, 2, "a_atlas_origin");
    glBindAttribLocation(program, 3, "a_atlas_scale");
    glBindAttribLocation(program, 4, "a_color");
    glBindAttribLocation(program, 5, "a_light");
    glBindAttribLocation(program, 6, "a_opaque");
    glBindAttribLocation(program, 7, "a_material");
    const GLenum setup_error = glGetError();
    if (setup_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "GLES2 program setup failed: 0x%x", setup_error);
        glDeleteProgram(program);
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
        return 0;
    }
    glLinkProgram(program);
    const GLenum link_error = glGetError();
    if (link_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "glLinkProgram failed: 0x%x", link_error);
        glDeleteProgram(program);
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
        return 0;
    }
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    const GLenum status_error = glGetError();
    if (status_error != GL_NO_ERROR) {
        std::snprintf(error, error_size, "glGetProgramiv(GL_LINK_STATUS) failed: 0x%x",
                      status_error);
        glDeleteProgram(program);
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
        return 0;
    }
    if (linked != GL_TRUE) {
        clear_gl_errors();
        GLsizei written = 0;
        glGetProgramInfoLog(program, static_cast<GLsizei>(error_size), &written, error);
        const GLenum log_error = glGetError();
        if (log_error != GL_NO_ERROR) {
            std::snprintf(error, error_size,
                          "Program link failed and glGetProgramInfoLog failed: 0x%x",
                          log_error);
        } else if (written <= 0) {
            std::snprintf(error, error_size, "Program link failed (no driver log)");
        }
        glDeleteProgram(program);
        program = 0;
    }
    glDeleteShader(vertex_shader);
    glDeleteShader(fragment_shader);
    return program;
}

}  // namespace

Gles2TerrainRenderer::~Gles2TerrainRenderer() { release(); }

bool Gles2TerrainRenderer::bind_or_check_owner_thread(const char* operation) {
    const std::thread::id current = std::this_thread::get_id();
    if (!owner_thread_set_) {
        owner_thread_ = current;
        owner_thread_set_ = true;
        return true;
    }
    if (owner_thread_ == current) return true;
    std::snprintf(error_, sizeof(error_),
                  "%s must run on the EGL context owner thread", operation ? operation : "GLES2 operation");
    return false;
}

bool Gles2TerrainRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_) {
        std::snprintf(error_, sizeof(error_),
                      "%s requires initialize() on the EGL context owner thread",
                      operation ? operation : "GLES2 operation");
        return false;
    }
    return bind_or_check_owner_thread(operation);
}

bool Gles2TerrainRenderer::create_programs() {
    clear_gl_errors();
    const char* extensions = reinterpret_cast<const char*>(glGetString(GL_EXTENSIONS));
    const GLenum extensions_error = glGetError();
    if (extensions_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "glGetString(GL_EXTENSIONS) failed: 0x%x",
                      extensions_error);
        return false;
    }
    GLint max_varying_vectors = 0;
    clear_gl_errors();
    glGetIntegerv(GL_MAX_VARYING_VECTORS, &max_varying_vectors);
    const GLenum varying_query_error = glGetError();
    if (varying_query_error != GL_NO_ERROR || max_varying_vectors < 12) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 terrain shaders require 12 varying vectors; driver reports %d (query error 0x%x)",
                      max_varying_vectors, varying_query_error);
        return false;
    }
    const bool derivatives = has_gl_extension(extensions, "GL_OES_standard_derivatives");
    GLint fragment_highp_range[2] = {0, 0};
    GLint fragment_highp_precision = 0;
    clear_gl_errors();
    glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT,
                               fragment_highp_range, &fragment_highp_precision);
    const GLenum precision_query_error = glGetError();
    fragment_highp_available_ = precision_query_error == GL_NO_ERROR && fragment_highp_precision > 0;
    const auto prepare_fragment = [derivatives](const char* source) {
        std::string prepared(source);
        const std::size_t version_end = prepared.find('\n');
        if (version_end == std::string::npos) return prepared;
        const char* directive = derivatives
            ? "#extension GL_OES_standard_derivatives : enable\n"
            : "#define PAVO_NO_STANDARD_DERIVATIVES 1\n";
        prepared.insert(version_end + 1, directive);
        return prepared;
    };
    const std::string solid_fragment = prepare_fragment(kSolidFragmentShader);
    std::string opaque_fragment = solid_fragment;
    const std::string cutout_test = "if (texel.a < 0.5 && v_opaque.x < 0.5) discard;";
    const std::size_t cutout_test_at = opaque_fragment.find(cutout_test);
    if (cutout_test_at == std::string::npos) {
        std::snprintf(error_, sizeof(error_), "Could not derive the no-discard opaque terrain shader");
        return false;
    }
    opaque_fragment.erase(cutout_test_at, cutout_test.size());
    const std::string translucent_fragment = prepare_fragment(kTranslucentFragmentShader);
    const std::string water_mask_fragment = prepare_fragment(kWaterMaskFragmentShader);
    const std::string entity_shadow_fragment = prepare_fragment(kEntityShadowFragmentShader);
    const std::string energy_swirl_fragment = prepare_fragment(kEnergySwirlFragmentShader);
    opaque_program_ = link_program(opaque_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!opaque_program_) return false;
    solid_program_ = link_program(solid_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!solid_program_) return false;
    translucent_program_ = link_program(translucent_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!translucent_program_) return false;
    water_mask_program_ = link_program(water_mask_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!water_mask_program_) return false;
    entity_shadow_program_ = link_program(entity_shadow_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!entity_shadow_program_) return false;
    energy_swirl_program_ = link_program(energy_swirl_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));
    if (!energy_swirl_program_) return false;
    if (!cache_uniforms(opaque_program_, &opaque_uniforms_)) return false;
    if (!cache_uniforms(solid_program_, &solid_uniforms_)) return false;
    if (!cache_uniforms(translucent_program_, &translucent_uniforms_)) return false;
    if (translucent_uniforms_.end_portal_sprites < 0 || translucent_uniforms_.shader_game_time < 0) {
        std::snprintf(error_, sizeof(error_), "GLES2 translucent program is missing required End portal uniforms");
        return false;
    }
    if (!cache_uniforms(water_mask_program_, &water_mask_uniforms_)) return false;
    if (!cache_uniforms(entity_shadow_program_, &entity_shadow_uniforms_)) return false;
    if (!cache_uniforms(energy_swirl_program_, &energy_swirl_uniforms_)) return false;
    return true;
}

bool Gles2TerrainRenderer::cache_uniforms(GLuint program, UniformLocations* uniforms) {
    if (!program || !uniforms) {
        std::snprintf(error_, sizeof(error_), "Cannot cache GLES2 uniforms for an invalid program");
        return false;
    }
    clear_gl_errors();
    uniforms->mvp = glGetUniformLocation(program, "u_mvp");
    uniforms->section_origin = glGetUniformLocation(program, "u_section_origin");
    uniforms->camera_position = glGetUniformLocation(program, "u_camera_position");
    uniforms->fog_color = glGetUniformLocation(program, "u_fog_color");
    uniforms->fog_range = glGetUniformLocation(program, "u_fog_range");
    uniforms->atlas_size = glGetUniformLocation(program, "u_atlas_size");
    uniforms->sprite_size = glGetUniformLocation(program, "u_sprite_size");
    uniforms->direct_uv = glGetUniformLocation(program, "u_direct_uv");
    uniforms->nether_lighting = glGetUniformLocation(program, "u_nether_lighting");
    uniforms->terrain_atlas = glGetUniformLocation(program, "u_terrain_atlas");
    uniforms->lightmap = glGetUniformLocation(program, "u_lightmap");
    uniforms->item_glint = glGetUniformLocation(program, "u_glint_item");
    uniforms->armor_glint = glGetUniformLocation(program, "u_glint_armor");
    uniforms->glint_alpha = glGetUniformLocation(program, "u_glint_alpha");
    uniforms->glint_offset_u = glGetUniformLocation(program, "u_glint_offset_u");
    uniforms->glint_offset_v = glGetUniformLocation(program, "u_glint_offset_v");
    uniforms->lod_fade_code = glGetUniformLocation(program, "u_lod_fade_code");
    uniforms->lod_level = glGetUniformLocation(program, "u_lod_level");
    uniforms->section_visibility = glGetUniformLocation(program, "u_section_visibility");
    uniforms->celestial = glGetUniformLocation(program, "u_celestial");
    uniforms->crumbling = glGetUniformLocation(program, "u_crumbling");
    uniforms->crumbling_sprite = glGetUniformLocation(program, "u_crumbling_sprite");
    uniforms->colored_light_count = glGetUniformLocation(program, "u_colored_light_count");
    uniforms->colored_light_position_radius = glGetUniformLocation(program, "u_colored_light_position_radius[0]");
    uniforms->colored_light_color_intensity = glGetUniformLocation(program, "u_colored_light_color_intensity[0]");
    uniforms->colored_lights_revision = 0;
    uniforms->dynamic_light_count = glGetUniformLocation(program, "u_dynamic_light_count");
    uniforms->dynamic_lights = glGetUniformLocation(program, "u_dynamic_lights[0]");
    uniforms->dynamic_lights_revision = 0;
    uniforms->emissive_layer_count = glGetUniformLocation(program, "u_emissive_layer_count");
    uniforms->emissive_layers = glGetUniformLocation(program, "u_emissive_layers[0]");
    uniforms->emissive_layers_revision = 0;
    uniforms->end_portal_sprites = glGetUniformLocation(program, "u_end_portal_sprites[0]");
    uniforms->shader_game_time = glGetUniformLocation(program, "u_shader_game_time");
    const bool colored_count_active = uniforms->colored_light_count >= 0;
    const bool colored_arrays_active = uniforms->colored_light_position_radius >= 0 &&
                                       uniforms->colored_light_color_intensity >= 0;
    if (colored_count_active != colored_arrays_active ||
        (uniforms->colored_light_position_radius >= 0) !=
            (uniforms->colored_light_color_intensity >= 0)) {
        std::snprintf(error_, sizeof(error_), "GLES2 colored-light uniform contract is only partially linked");
        return false;
    }
    const bool dynamic_count_active = uniforms->dynamic_light_count >= 0;
    const bool dynamic_array_active = uniforms->dynamic_lights >= 0;
    if (dynamic_count_active != dynamic_array_active) {
        std::snprintf(error_, sizeof(error_), "GLES2 dynamic-light uniform contract is only partially linked");
        return false;
    }
    const bool emissive_count_active = uniforms->emissive_layer_count >= 0;
    const bool emissive_array_active = uniforms->emissive_layers >= 0;
    if (emissive_count_active != emissive_array_active) {
        std::snprintf(error_, sizeof(error_), "GLES2 emissive-layer uniform contract is only partially linked");
        return false;
    }
    const bool portal_sprites_active = uniforms->end_portal_sprites >= 0;
    const bool portal_time_active = uniforms->shader_game_time >= 0;
    if (portal_sprites_active != portal_time_active) {
        std::snprintf(error_, sizeof(error_), "GLES2 End portal uniform contract is only partially linked");
        return false;
    }
    const GLenum query_error = glGetError();
    if (query_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 uniform-location queries failed: 0x%x", query_error);
        return false;
    }
    return true;
}

bool Gles2TerrainRenderer::upload_texture(GLuint* texture, const std::uint8_t* pixels,
                                          int width, int height, GLint filter) {
    std::size_t byte_size = 0;
    if (!texture || !pixels || !rgba_byte_size(width, height, &byte_size)) {
        std::snprintf(error_, sizeof(error_), "Invalid texture data, dimensions, or byte size");
        return false;
    }
    if (texture == &atlas_texture_ && !packed_terrain_atlas_bytes_within_budget(byte_size)) {
        std::snprintf(error_, sizeof(error_), "Packed GLES2 terrain atlas exceeds the 2 MiB upload budget");
        return false;
    }
    clear_gl_errors();
    GLint max_size = 0;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_size);
    const GLenum limit_error = glGetError();
    if (limit_error != GL_NO_ERROR || max_size <= 0) {
        std::snprintf(error_, sizeof(error_), "Could not query GL_MAX_TEXTURE_SIZE: 0x%x", limit_error);
        return false;
    }
    if (width > max_size || height > max_size) {
        std::snprintf(error_, sizeof(error_), "Texture %dx%d exceeds GL_MAX_TEXTURE_SIZE %d",
                      width, height, max_size);
        return false;
    }
    // Texture creation is part of the shared renderer: preserve the active
    // unit, its previous binding, and unpack alignment for later HUD/world passes.
    TextureUploadState upload_state(GL_TEXTURE0);
    clear_gl_errors();
    glGenTextures(1, texture);
    const GLenum generate_error = glGetError();
    if (generate_error != GL_NO_ERROR || !*texture) {
        std::snprintf(error_, sizeof(error_),
                      "glGenTextures failed: 0x%x (texture %u)",
                      generate_error, static_cast<unsigned>(*texture));
        if (*texture) {
            glDeleteTextures(1, texture);
            *texture = 0;
        }
        return false;
    }
    glBindTexture(GL_TEXTURE_2D, *texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    const GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Texture upload/configuration failed: 0x%x", error);
        glDeleteTextures(1, texture);
        *texture = 0;
        return false;
    }
    (void)byte_size;
    return true;
}

bool Gles2TerrainRenderer::initialize(const std::uint8_t* atlas_rgba, int atlas_width,
                                      int atlas_height, const std::uint8_t* lightmap_rgba,
                                      int lightmap_width, int lightmap_height, int sprite_size) {
    if (!bind_or_check_owner_thread("initialize")) return false;
    // release() deletes resources but intentionally preserves owner_thread_:
    // this renderer is reinitialized on the same current EGL context/thread.
    // A context replacement must use abandon_context() before rebinding.
    release();
    std::size_t atlas_bytes = 0;
    std::size_t lightmap_bytes = 0;
    if (sprite_size <= 0 || sprite_size > atlas_width || sprite_size > atlas_height ||
        !rgba_byte_size(atlas_width, atlas_height, &atlas_bytes) ||
        !rgba_byte_size(lightmap_width, lightmap_height, &lightmap_bytes) ||
        !atlas_rgba || !lightmap_rgba) {
        std::snprintf(error_, sizeof(error_), "Invalid atlas/lightmap pixels, dimensions, or sprite size");
        return false;
    }
    // Fail before shader setup, texture-name allocation, or glTexImage2D.
    if (!packed_terrain_atlas_bytes_within_budget(atlas_bytes)) {
        std::snprintf(error_, sizeof(error_), "Packed GLES2 terrain atlas exceeds the 2 MiB memory budget");
        return false;
    }
    atlas_width_ = atlas_width;
    atlas_height_ = atlas_height;
    sprite_size_ = sprite_size;
    if (!create_programs()) {
        release();
        return false;
    }
    if (!upload_texture(&atlas_texture_, atlas_rgba, atlas_width, atlas_height, GL_LINEAR) ||
        !upload_texture(&lightmap_texture_, lightmap_rgba, lightmap_width, lightmap_height, GL_LINEAR)) {
        release();
        return false;
    }
    error_[0] = '\0';
    (void)atlas_bytes;
    (void)lightmap_bytes;
    return true;
}

bool Gles2TerrainRenderer::update_atlas_layer(std::uint32_t layer,
                                               const std::uint8_t* rgba,
                                               std::size_t byte_count) {
    if (!check_owner_thread("update_atlas_layer")) return false;
    if (!atlas_texture_ || !rgba || sprite_size_ <= 0 || atlas_width_ <= 0 ||
        atlas_height_ <= 0) {
        std::snprintf(error_, sizeof(error_), "Atlas layer update requires an initialized atlas and RGBA pixels");
        return false;
    }

    const std::size_t sprite = static_cast<std::size_t>(sprite_size_);
    if (sprite > std::numeric_limits<std::size_t>::max() / 4 ||
        sprite > std::numeric_limits<std::size_t>::max() / (sprite * 4)) {
        std::snprintf(error_, sizeof(error_), "Animated terrain sprite byte size overflow");
        return false;
    }
    const std::size_t row_bytes = sprite * 4;
    const std::size_t expected_bytes = row_bytes * sprite;
    if (byte_count != expected_bytes) {
        std::snprintf(error_, sizeof(error_), "Animated terrain layer must contain exactly one RGBA sprite");
        return false;
    }

    const std::uint32_t cell_size = static_cast<std::uint32_t>(sprite_size_) + 2u;
    if (cell_size < static_cast<std::uint32_t>(sprite_size_) ||
        cell_size > static_cast<std::uint32_t>(atlas_width_) ||
        cell_size > static_cast<std::uint32_t>(atlas_height_) ||
        atlas_width_ % static_cast<int>(cell_size) != 0 ||
        atlas_height_ % static_cast<int>(cell_size) != 0) {
        std::snprintf(error_, sizeof(error_), "Packed terrain atlas dimensions do not match guttered sprite cells");
        return false;
    }
    const std::uint32_t columns = static_cast<std::uint32_t>(atlas_width_) / cell_size;
    const std::uint32_t rows = static_cast<std::uint32_t>(atlas_height_) / cell_size;
    const std::uint64_t cell_count = static_cast<std::uint64_t>(columns) * rows;
    if (columns == 0 || rows == 0 || layer >= cell_count) {
        std::snprintf(error_, sizeof(error_), "Animated terrain sprite layer is outside the packed atlas");
        return false;
    }

    if (static_cast<std::size_t>(cell_size) > std::numeric_limits<std::size_t>::max() / 4) {
        std::snprintf(error_, sizeof(error_), "Animated terrain padded row byte size overflow");
        return false;
    }
    const std::size_t padded_row_bytes = static_cast<std::size_t>(cell_size) * 4;
    if (static_cast<std::size_t>(cell_size) > std::numeric_limits<std::size_t>::max() / padded_row_bytes) {
        std::snprintf(error_, sizeof(error_), "Animated terrain padded cell byte size overflow");
        return false;
    }
    std::vector<std::uint8_t> padded_cell;
    try {
        padded_cell.resize(padded_row_bytes * static_cast<std::size_t>(cell_size));
    } catch (const std::bad_alloc&) {
        std::snprintf(error_, sizeof(error_), "Not enough memory to stage animated terrain atlas cell");
        return false;
    } catch (const std::length_error&) {
        std::snprintf(error_, sizeof(error_), "Animated terrain atlas cell exceeds vector limits");
        return false;
    }

    for (std::size_t row = 0; row < sprite; ++row) {
        const std::uint8_t* source = rgba + row * row_bytes;
        std::uint8_t* destination = padded_cell.data() + (row + 1) * padded_row_bytes;
        std::memcpy(destination, source, 4);
        std::memcpy(destination + 4, source, row_bytes);
        std::memcpy(destination + 4 + row_bytes, source + row_bytes - 4, 4);
    }
    std::memcpy(padded_cell.data(), padded_cell.data() + padded_row_bytes,
                padded_row_bytes);
    std::memcpy(padded_cell.data() + (static_cast<std::size_t>(cell_size) - 1) * padded_row_bytes,
                padded_cell.data() + (static_cast<std::size_t>(cell_size) - 2) * padded_row_bytes,
                padded_row_bytes);

    const GLint x = static_cast<GLint>((layer % columns) * cell_size);
    const GLint y = static_cast<GLint>((layer / columns) * cell_size);
    clear_gl_errors();
    GLenum error = GL_NO_ERROR;
    {
        TextureUploadState upload_state(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, atlas_texture_);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, x, y, static_cast<GLsizei>(cell_size),
                        static_cast<GLsizei>(cell_size), GL_RGBA, GL_UNSIGNED_BYTE,
                        padded_cell.data());
    }
    error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Animated terrain atlas sub-image upload failed: 0x%x", error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::prepare_crumbling_atlas(
    GLuint entity_atlas_texture, int entity_atlas_width, int entity_atlas_height,
    int sprite_width, int sprite_height, const Gles2TerrainVertex* vertices,
    std::size_t vertex_count) {
    if (!check_owner_thread("prepare_crumbling_atlas")) return false;
    crumbling_stage_count_ = 0;
    if (!entity_atlas_texture || entity_atlas_width <= 0 || entity_atlas_height <= 0 ||
        sprite_width <= 0 || sprite_height <= 0 || sprite_width > 64 || sprite_height > 64 ||
        sprite_width > entity_atlas_width || sprite_height > entity_atlas_height ||
        !vertices || vertex_count == 0 || vertex_count % 6 != 0 ||
        vertex_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        !terrain_vertices_are_finite(vertices, vertex_count)) {
        std::snprintf(error_, sizeof(error_),
                      "Crumbling atlas preparation requires a valid 1..64px sprite and six-vertex quad batches");
        return false;
    }
    for (std::size_t quad = 0; quad < vertex_count; quad += 6) {
        const float overlay = vertices[quad].opaque_layer;
        const float origin_u = vertices[quad].glint_uv[0];
        const float origin_v = vertices[quad].glint_uv[1];
        if ((std::fabs(overlay - 11.0f) > 0.001f && std::fabs(overlay - 12.0f) > 0.001f) ||
            origin_u < 0.0f || origin_u > 1.0f || origin_v < 0.0f || origin_v > 1.0f) {
            std::snprintf(error_, sizeof(error_), "Crumbling preflight found an unsupported overlay or packed stage origin");
            return false;
        }
        for (std::size_t vertex = 0; vertex < 6; ++vertex) {
            const Gles2TerrainVertex& item = vertices[quad + vertex];
            if (std::fabs(item.opaque_layer - overlay) > 0.001f || item.entity_tier != 0.0f ||
                item.light[0] != 0 || item.light[1] != 0 ||
                item.color[0] != 255 || item.color[1] != 255 || item.color[2] != 255 || item.color[3] != 255 ||
                item.atlas_origin[0] != 0.0f || item.atlas_origin[1] != 0.0f ||
                item.atlas_scale[0] != 0.0f || item.atlas_scale[1] != 0.0f ||
                std::fabs(item.uv[0]) > 2.0f || std::fabs(item.uv[1]) > 2.0f ||
                std::fabs(item.glint_uv[0] - origin_u) > 0.000001f ||
                std::fabs(item.glint_uv[1] - origin_v) > 0.000001f) {
                std::snprintf(error_, sizeof(error_), "Crumbling preflight found a mixed stage origin, tint, light or HDR payload");
                return false;
            }
        }
        const int origin_x = static_cast<int>(std::floor(origin_u * entity_atlas_width + 0.5f));
        const int origin_y = static_cast<int>(std::floor(origin_v * entity_atlas_height + 0.5f));
        if (origin_x < 0 || origin_y < 0 ||
            origin_x > entity_atlas_width - sprite_width ||
            origin_y > entity_atlas_height - sprite_height) {
            std::snprintf(error_, sizeof(error_), "Crumbling stage rectangle exceeds the shared entity atlas bounds");
            return false;
        }
        bool known_stage = false;
        for (std::size_t stage = 0; stage < crumbling_stage_count_; ++stage) {
            if (crumbling_stage_origin_x_[stage] == origin_x &&
                crumbling_stage_origin_y_[stage] == origin_y) {
                known_stage = true;
                break;
            }
        }
        if (!known_stage) {
            if (crumbling_stage_count_ >= 10) {
                crumbling_stage_count_ = 0;
                std::snprintf(error_, sizeof(error_), "Frame contains more than the ten vanilla destroy-stage sprites");
                return false;
            }
            crumbling_stage_origin_x_[crumbling_stage_count_] = origin_x;
            crumbling_stage_origin_y_[crumbling_stage_count_] = origin_y;
            ++crumbling_stage_count_;
        }
    }
    clear_gl_errors();
    GLint previous_framebuffer = 0;
    glGetIntegerv(GL_FRAMEBUFFER_BINDING, &previous_framebuffer);
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Could not query framebuffer binding for crumbling atlas: 0x%x", error);
        return false;
    }
    if (!crumbling_framebuffer_) {
        glGenFramebuffers(1, &crumbling_framebuffer_);
        error = glGetError();
        if (error != GL_NO_ERROR || !crumbling_framebuffer_) {
            crumbling_framebuffer_ = 0;
            std::snprintf(error_, sizeof(error_), "Could not allocate crumbling atlas framebuffer: 0x%x", error);
            return false;
        }
    }
    if (!crumbling_stage_texture_) {
        glGenTextures(1, &crumbling_stage_texture_);
        error = glGetError();
        if (error != GL_NO_ERROR || !crumbling_stage_texture_) {
            crumbling_stage_texture_ = 0;
            std::snprintf(error_, sizeof(error_), "Could not allocate packed crumbling stage atlas: 0x%x", error);
            return false;
        }
    }
    if (!crumbling_stage_texture_ready_) {
        TextureUploadState upload_state(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, crumbling_stage_texture_);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, crumbling_stage_texture_width_,
                     crumbling_stage_texture_height_, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        error = glGetError();
        if (error != GL_NO_ERROR) {
            std::snprintf(error_, sizeof(error_), "Could not allocate 256x192 packed crumbling stage atlas: 0x%x", error);
            return false;
        }
        crumbling_stage_texture_ready_ = true;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, crumbling_framebuffer_);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           entity_atlas_texture, 0);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    error = glGetError();
    glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));
    const GLenum restore_error = glGetError();
    if (error != GL_NO_ERROR || restore_error != GL_NO_ERROR || status != GL_FRAMEBUFFER_COMPLETE) {
        crumbling_stage_count_ = 0;
        std::snprintf(error_, sizeof(error_),
                      "Shared entity atlas cannot be used for GLES2 crumbling copies (status 0x%x, GL 0x%x/0x%x)",
                      status, error, restore_error);
        return false;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, crumbling_framebuffer_);
    {
        TextureUploadState upload_state(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, crumbling_stage_texture_);
        for (std::size_t stage = 0; stage < crumbling_stage_count_; ++stage) {
            const GLint destination_x = static_cast<GLint>((stage % 4) * 64);
            const GLint destination_y = static_cast<GLint>((stage / 4) * 64);
            glCopyTexSubImage2D(GL_TEXTURE_2D, 0, destination_x, destination_y,
                                crumbling_stage_origin_x_[stage], crumbling_stage_origin_y_[stage],
                                sprite_width, sprite_height);
            error = glGetError();
            if (error != GL_NO_ERROR) {
                glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));
                crumbling_stage_count_ = 0;
                std::snprintf(error_, sizeof(error_), "Could not pre-copy destroy-stage sprite %u before frame clear: 0x%x",
                              static_cast<unsigned>(stage), error);
                return false;
            }
        }
    }
    glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(previous_framebuffer));
    const GLenum copy_restore_error = glGetError();
    if (copy_restore_error != GL_NO_ERROR) {
        crumbling_stage_count_ = 0;
        std::snprintf(error_, sizeof(error_), "Could not restore framebuffer after pre-copying destroy-stage sprites: 0x%x",
                      copy_restore_error);
        return false;
    }
    crumbling_atlas_texture_ = entity_atlas_texture;
    crumbling_atlas_width_ = entity_atlas_width;
    crumbling_atlas_height_ = entity_atlas_height;
    crumbling_sprite_width_ = sprite_width;
    crumbling_sprite_height_ = sprite_height;
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::upload_buffer(GLuint* buffer, GLsizei* vertex_count,
                                         const Gles2TerrainVertex* vertices, std::size_t count) {
    if (!buffer || !vertex_count || (count && !vertices) || (count % 3) != 0 ||
        count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        count > std::numeric_limits<std::size_t>::max() / sizeof(Gles2TerrainVertex) ||
        count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) / sizeof(Gles2TerrainVertex)) {
        std::snprintf(error_, sizeof(error_), "Terrain vertex count must be a triangle list with a valid buffer size");
        return false;
    }
    if (!terrain_vertices_are_finite(vertices, count)) {
        std::snprintf(error_, sizeof(error_),
                      "Terrain vertex data contains a non-finite position, UV, atlas coordinate, or material value");
        return false;
    }
    if (count == 0) {
        if (*buffer) glDeleteBuffers(1, buffer);
        *buffer = 0;
        *vertex_count = 0;
        error_[0] = '\0';
        return true;
    }

    clear_gl_errors();
    GLuint replacement_buffer = 0;
    glGenBuffers(1, &replacement_buffer);
    const GLenum generate_error = glGetError();
    if (generate_error != GL_NO_ERROR || !replacement_buffer) {
        std::snprintf(error_, sizeof(error_),
                      "Terrain glGenBuffers failed: 0x%x (buffer %u)",
                      generate_error, static_cast<unsigned>(replacement_buffer));
        if (replacement_buffer) {
            glDeleteBuffers(1, &replacement_buffer);
            replacement_buffer = 0;
        }
        return false;
    }
    {
        ArrayBufferUploadState upload_state;
        glBindBuffer(GL_ARRAY_BUFFER, replacement_buffer);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(count * sizeof(Gles2TerrainVertex)),
                     vertices, GL_STATIC_DRAW);
    }
    const GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Terrain VBO upload failed: 0x%x", error);
        glDeleteBuffers(1, &replacement_buffer);
        return false;
    }

    if (*buffer) glDeleteBuffers(1, buffer);
    *buffer = replacement_buffer;
    *vertex_count = static_cast<GLsizei>(count);
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::upload_solid(const Gles2TerrainVertex* vertices, std::size_t count) {
    if (!check_owner_thread("upload_solid")) return false;
    return upload_buffer(&solid_vbo_, &solid_count_, vertices, count);
}

bool Gles2TerrainRenderer::upload_translucent(const Gles2TerrainVertex* vertices, std::size_t count) {
    if (!check_owner_thread("upload_translucent")) return false;
    return upload_buffer(&translucent_vbo_, &translucent_count_, vertices, count);
}

bool Gles2TerrainRenderer::upload_section(const std::int32_t key[3],
                                          const Gles2TerrainVertex* opaque,
                                          std::size_t opaque_count,
                                          const Gles2TerrainVertex* cutout,
                                          std::size_t cutout_count,
                                          const Gles2TerrainVertex* translucent,
                                          std::size_t translucent_count,
                                          const std::uint32_t* opaque_first_count_pairs,
                                          std::size_t opaque_range_count,
                                          const std::uint32_t* cutout_first_count_pairs,
                                          std::size_t cutout_range_count,
                                          bool partitioned,
                                          bool use_solid_ranges) {
    if (!check_owner_thread("upload_section")) return false;
    if (!key || (opaque_range_count != 0 && !opaque_first_count_pairs) ||
        (cutout_range_count != 0 && !cutout_first_count_pairs) ||
        (!use_solid_ranges && (opaque_range_count != 0 || cutout_range_count != 0)) ||
        (!partitioned && cutout_count != 0)) {
        std::snprintf(error_, sizeof(error_), "Section key and valid opaque/cutout batch data are required");
        return false;
    }
    if (((opaque_count != 0) && !opaque) || ((cutout_count != 0) && !cutout) ||
        ((translucent_count != 0) && !translucent) ||
        opaque_count % 3 != 0 || cutout_count % 3 != 0 || translucent_count % 3 != 0) {
        std::snprintf(error_, sizeof(error_), "Section mesh data must contain complete triangles");
        return false;
    }
    if (!terrain_vertices_are_finite(opaque, opaque_count) ||
        !terrain_vertices_are_finite(cutout, cutout_count) ||
        !terrain_vertices_are_finite(translucent, translucent_count)) {
        std::snprintf(error_, sizeof(error_), "Section mesh contains non-finite vertex attributes");
        return false;
    }
    const auto parse_ranges = [this](const std::uint32_t* pairs, std::size_t count,
                                     std::size_t vertex_count,
                                     std::vector<std::pair<GLint, GLsizei>>* output,
                                     const char* label) {
        if (!output || (count != 0 && !pairs) || count > vertex_count / 6) {
            std::snprintf(error_, sizeof(error_), "%s side range count exceeds its triangle batch", label);
            return false;
        }
        try {
            output->reserve(count);
        } catch (const std::bad_alloc&) {
            std::snprintf(error_, sizeof(error_), "Not enough memory to allocate %s side ranges", label);
            return false;
        } catch (const std::length_error&) {
            std::snprintf(error_, sizeof(error_), "%s side range count exceeds the vector allocation limit", label);
            return false;
        }
        std::uint64_t previous_end = 0;
        for (std::size_t i = 0; i < count; ++i) {
            const std::uint64_t first = pairs[i * 2];
            const std::uint64_t length = pairs[i * 2 + 1];
            const std::uint64_t end = first + length;
            if (length == 0 || first % 6 != 0 || length % 6 != 0 ||
                end > vertex_count || end < first || (i != 0 && first < previous_end) ||
                first > static_cast<std::uint64_t>(std::numeric_limits<GLint>::max()) ||
                length > static_cast<std::uint64_t>(std::numeric_limits<GLsizei>::max())) {
                std::snprintf(error_, sizeof(error_), "Incoming %s side range %zu is invalid or overlaps", label, i);
                return false;
            }
            output->emplace_back(static_cast<GLint>(first), static_cast<GLsizei>(length));
            previous_end = end;
        }
        return true;
    };
    std::vector<std::pair<GLint, GLsizei>> opaque_ranges;
    std::vector<std::pair<GLint, GLsizei>> cutout_ranges;
    if (use_solid_ranges &&
        (!parse_ranges(opaque_first_count_pairs, opaque_range_count, opaque_count, &opaque_ranges, "opaque") ||
         !parse_ranges(cutout_first_count_pairs, cutout_range_count, cutout_count, &cutout_ranges, "cutout"))) {
        return false;
    }
    const std::array<std::int32_t, 3> section_key{{key[0], key[1], key[2]}};
    if (opaque_count == 0 && cutout_count == 0 && translucent_count == 0) {
        remove_section(key);
        error_[0] = '\0';
        return true;
    }
    const auto existing = sections_.find(section_key);
    constexpr std::size_t kMaximumResidentSections = 512;
    constexpr std::size_t kMaximumResidentBytes = kMaximumResidentTerrainVboBytes;
    if (existing == sections_.end() && sections_.size() >= kMaximumResidentSections) {
        std::snprintf(error_, sizeof(error_), "GLES2 resident section limit (%zu) reached",
                      kMaximumResidentSections);
        return false;
    }
    constexpr std::size_t vertex_size = sizeof(Gles2TerrainVertex);
    if (opaque_count > std::numeric_limits<std::size_t>::max() / vertex_size ||
        cutout_count > std::numeric_limits<std::size_t>::max() / vertex_size ||
        translucent_count > std::numeric_limits<std::size_t>::max() / vertex_size) {
        std::snprintf(error_, sizeof(error_), "Section VBO byte count overflow");
        return false;
    }
    const std::size_t opaque_bytes = opaque_count * vertex_size;
    const std::size_t cutout_bytes = cutout_count * vertex_size;
    const std::size_t translucent_bytes = translucent_count * vertex_size;
    if (cutout_bytes > std::numeric_limits<std::size_t>::max() - opaque_bytes ||
        translucent_bytes > std::numeric_limits<std::size_t>::max() - opaque_bytes - cutout_bytes) {
        std::snprintf(error_, sizeof(error_), "Combined section VBO byte count overflow");
        return false;
    }
    const std::size_t replacement_bytes = opaque_bytes + cutout_bytes + translucent_bytes;
    if (!terrain_vbo_replacement_peak_within_budget(resident_bytes_, replacement_bytes)) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 section VBO replacement peak exceeds the 48 MiB old+new budget: used %zu, new %zu",
                      resident_bytes_, replacement_bytes);
        return false;
    }
    const std::size_t previous_bytes = existing == sections_.end() ? 0 : existing->second.byte_size;
    if (previous_bytes > resident_bytes_) {
        std::snprintf(error_, sizeof(error_), "GLES2 resident VBO accounting is inconsistent");
        return false;
    }
    const std::size_t retained_bytes = resident_bytes_ - previous_bytes;
    if (retained_bytes > kMaximumResidentBytes ||
        replacement_bytes > kMaximumResidentBytes - retained_bytes) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 temporary plus resident VBO budget exceeded: requested %zu bytes, available %zu",
                      replacement_bytes, retained_bytes > kMaximumResidentBytes
                          ? 0 : kMaximumResidentBytes - retained_bytes);
        return false;
    }

    auto insertion = sections_.end();
    if (existing == sections_.end()) {
        try {
            insertion = sections_.try_emplace(section_key).first;
        } catch (const std::bad_alloc&) {
            std::snprintf(error_, sizeof(error_), "Not enough memory to register the resident GLES2 section");
            return false;
        } catch (const std::length_error&) {
            std::snprintf(error_, sizeof(error_), "Resident GLES2 section table exceeds its allocation limit");
            return false;
        }
    }

    SectionBuffers replacement;
    replacement.byte_size = replacement_bytes;
    const auto uploaded_at = Gles2LodFade::Clock::now();
    replacement.uploaded_at = existing != sections_.end()
        ? existing->second.uploaded_at
        : (lods_.empty() ? uploaded_at : Gles2LodFade::TimePoint{});
    replacement.lod_shown_at = existing != sections_.end()
        ? existing->second.lod_shown_at
        : (lods_.empty() ? Gles2LodFade::TimePoint{} : uploaded_at);
    replacement.center_y = gles2_terrain_mesh_center_y(
        opaque, opaque_count, cutout, cutout_count, translucent, translucent_count, 8.0f);
    replacement.bounds = gles2_terrain_mesh_bounds(
        opaque, opaque_count, cutout, cutout_count, translucent, translucent_count);
    replacement.partitioned_solid = partitioned;
    replacement.has_solid_ranges = use_solid_ranges;
    replacement.opaque_ranges = std::move(opaque_ranges);
    replacement.cutout_ranges = std::move(cutout_ranges);
    if (!upload_buffer(&replacement.opaque_vbo, &replacement.opaque_count, opaque, opaque_count) ||
        !upload_buffer(&replacement.cutout_vbo, &replacement.cutout_count, cutout, cutout_count) ||
        !upload_buffer(&replacement.translucent_vbo, &replacement.translucent_count,
                       translucent, translucent_count)) {
        if (replacement.opaque_vbo) glDeleteBuffers(1, &replacement.opaque_vbo);
        if (replacement.cutout_vbo) glDeleteBuffers(1, &replacement.cutout_vbo);
        if (replacement.translucent_vbo) glDeleteBuffers(1, &replacement.translucent_vbo);
        if (insertion != sections_.end()) sections_.erase(insertion);
        return false;
    }

    if (existing != sections_.end()) {
        if (existing->second.opaque_vbo) glDeleteBuffers(1, &existing->second.opaque_vbo);
        if (existing->second.cutout_vbo) glDeleteBuffers(1, &existing->second.cutout_vbo);
        if (existing->second.translucent_vbo) glDeleteBuffers(1, &existing->second.translucent_vbo);
        existing->second = std::move(replacement);
    } else {
        insertion->second = std::move(replacement);
    }
    resident_bytes_ = retained_bytes + replacement_bytes;
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::set_section_solid_ranges(
    const std::int32_t key[3], const std::uint32_t* first_count_pairs,
    std::size_t range_count) {
    if (!check_owner_thread("set_section_solid_ranges")) return false;
    if (!key || (range_count && !first_count_pairs)) {
        std::snprintf(error_, sizeof(error_), "Section key and solid range data are required");
        return false;
    }
    const std::array<std::int32_t, 3> section_key{{key[0], key[1], key[2]}};
    const auto it = sections_.find(section_key);
    if (it == sections_.end()) {
        std::snprintf(error_, sizeof(error_), "Cannot set solid ranges for a nonresident section");
        return false;
    }
    if (it->second.cutout_count != 0 ||
        range_count > std::numeric_limits<std::size_t>::max() / 2 ||
        range_count > static_cast<std::size_t>(it->second.opaque_count) / 6) {
        std::snprintf(error_, sizeof(error_), "Solid side range count exceeds the resident triangle list or packed-index limit");
        return false;
    }
    std::vector<std::pair<GLint, GLsizei>> ranges;
    try {
        ranges.reserve(range_count);
    } catch (const std::bad_alloc&) {
        std::snprintf(error_, sizeof(error_), "Not enough memory to allocate solid side ranges");
        return false;
    } catch (const std::length_error&) {
        std::snprintf(error_, sizeof(error_), "Solid side range count exceeds the vector allocation limit");
        return false;
    }
    std::uint64_t previous_end = 0;
    for (std::size_t i = 0; i < range_count; ++i) {
        const std::uint64_t first = first_count_pairs[i * 2];
        const std::uint64_t count = first_count_pairs[i * 2 + 1];
        const std::uint64_t end = first + count;
        if (count == 0 || first % 6 != 0 || count % 6 != 0 ||
            end > static_cast<std::uint64_t>(it->second.opaque_count) ||
            end < first || (i != 0 && first < previous_end) ||
            first > static_cast<std::uint64_t>(std::numeric_limits<GLint>::max()) ||
            count > static_cast<std::uint64_t>(std::numeric_limits<GLsizei>::max())) {
            std::snprintf(error_, sizeof(error_), "Solid side range %zu is invalid or overlaps", i);
            return false;
        }
        ranges.emplace_back(static_cast<GLint>(first), static_cast<GLsizei>(count));
        previous_end = end;
    }
    it->second.opaque_ranges = std::move(ranges);
    it->second.cutout_ranges.clear();
    it->second.has_solid_ranges = true;
    error_[0] = '\0';
    return true;
}


bool Gles2TerrainRenderer::upload_lod(const std::int32_t key[3],
                                      const Gles2TerrainVertex* opaque,
                                      std::size_t opaque_count,
                                      const Gles2TerrainVertex* cutout,
                                      std::size_t cutout_count,
                                      const Gles2TerrainVertex* translucent,
                                      std::size_t translucent_count) {
    if (!check_owner_thread("upload_lod")) return false;
    if (!key || key[2] < 0 || key[2] > 22) {
        std::snprintf(error_, sizeof(error_), "LOD key requires x/z coordinates and a level from 0 to 22");
        return false;
    }
    if ((opaque_count && !opaque) || (cutout_count && !cutout) ||
        (translucent_count && !translucent) ||
        opaque_count % 3 != 0 || cutout_count % 3 != 0 || translucent_count % 3 != 0) {
        std::snprintf(error_, sizeof(error_), "LOD mesh data must contain complete triangles");
        return false;
    }
    if (!terrain_vertices_are_finite(opaque, opaque_count) ||
        !terrain_vertices_are_finite(cutout, cutout_count) ||
        !terrain_vertices_are_finite(translucent, translucent_count)) {
        std::snprintf(error_, sizeof(error_), "LOD mesh contains non-finite vertex attributes");
        return false;
    }
    const std::array<std::int32_t, 3> lod_key{{key[0], key[1], key[2]}};
    if (opaque_count == 0 && cutout_count == 0 && translucent_count == 0) {
        remove_lod(key);
        error_[0] = '\0';
        return true;
    }
    const auto existing = lods_.find(lod_key);
    constexpr std::size_t kMaximumResidentLods = 256;
    constexpr std::size_t kMaximumResidentBytes = kMaximumResidentTerrainVboBytes;
    if (existing == lods_.end() && lods_.size() >= kMaximumResidentLods) {
        std::snprintf(error_, sizeof(error_), "GLES2 resident LOD tile limit (%zu) reached",
                      kMaximumResidentLods);
        return false;
    }
    constexpr std::size_t vertex_size = sizeof(Gles2TerrainVertex);
    if (opaque_count > std::numeric_limits<std::size_t>::max() / vertex_size ||
        cutout_count > std::numeric_limits<std::size_t>::max() / vertex_size ||
        translucent_count > std::numeric_limits<std::size_t>::max() / vertex_size) {
        std::snprintf(error_, sizeof(error_), "LOD VBO byte count overflow");
        return false;
    }
    const std::size_t opaque_bytes = opaque_count * vertex_size;
    const std::size_t cutout_bytes = cutout_count * vertex_size;
    const std::size_t translucent_bytes = translucent_count * vertex_size;
    if (cutout_bytes > std::numeric_limits<std::size_t>::max() - opaque_bytes ||
        translucent_bytes > std::numeric_limits<std::size_t>::max() - opaque_bytes - cutout_bytes) {
        std::snprintf(error_, sizeof(error_), "Combined LOD VBO byte count overflow");
        return false;
    }
    const std::size_t replacement_bytes = opaque_bytes + cutout_bytes + translucent_bytes;
    if (!terrain_vbo_replacement_peak_within_budget(resident_bytes_, replacement_bytes)) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 LOD VBO replacement peak exceeds the 48 MiB old+new budget: used %zu, new %zu",
                      resident_bytes_, replacement_bytes);
        return false;
    }
    const std::size_t previous_bytes = existing == lods_.end() ? 0 : existing->second.byte_size;
    if (previous_bytes > resident_bytes_) {
        std::snprintf(error_, sizeof(error_), "GLES2 resident VBO accounting is inconsistent");
        return false;
    }
    const std::size_t retained_bytes = resident_bytes_ - previous_bytes;
    if (retained_bytes > kMaximumResidentBytes ||
        replacement_bytes > kMaximumResidentBytes - retained_bytes) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 temporary plus resident VBO budget exceeded for LOD: requested %zu bytes, available %zu",
                      replacement_bytes, retained_bytes > kMaximumResidentBytes
                          ? 0 : kMaximumResidentBytes - retained_bytes);
        return false;
    }
    auto insertion = lods_.end();
    if (existing == lods_.end()) {
        try {
            insertion = lods_.try_emplace(lod_key).first;
        } catch (const std::bad_alloc&) {
            std::snprintf(error_, sizeof(error_), "Not enough memory to register resident GLES2 LOD tile");
            return false;
        } catch (const std::length_error&) {
            std::snprintf(error_, sizeof(error_), "Resident GLES2 LOD table exceeds its allocation limit");
            return false;
        }
    }
    SectionBuffers replacement;
    replacement.byte_size = replacement_bytes;
    replacement.center_y = gles2_terrain_mesh_center_y(
        opaque, opaque_count, cutout, cutout_count, translucent, translucent_count, 8.0f);
    replacement.bounds = gles2_terrain_mesh_bounds(
        opaque, opaque_count, cutout, cutout_count, translucent, translucent_count);
    replacement.partitioned_solid = cutout_count != 0;
    replacement.lod_shown_at = Gles2LodFade::Clock::now();
    if (!upload_buffer(&replacement.opaque_vbo, &replacement.opaque_count, opaque, opaque_count) ||
        !upload_buffer(&replacement.cutout_vbo, &replacement.cutout_count, cutout, cutout_count) ||
        !upload_buffer(&replacement.translucent_vbo, &replacement.translucent_count,
                       translucent, translucent_count)) {
        if (replacement.opaque_vbo) glDeleteBuffers(1, &replacement.opaque_vbo);
        if (replacement.cutout_vbo) glDeleteBuffers(1, &replacement.cutout_vbo);
        if (replacement.translucent_vbo) glDeleteBuffers(1, &replacement.translucent_vbo);
        if (insertion != lods_.end()) lods_.erase(insertion);
        return false;
    }
    if (existing != lods_.end()) {
        if (existing->second.opaque_vbo) glDeleteBuffers(1, &existing->second.opaque_vbo);
        if (existing->second.cutout_vbo) glDeleteBuffers(1, &existing->second.cutout_vbo);
        if (existing->second.translucent_vbo) glDeleteBuffers(1, &existing->second.translucent_vbo);
        existing->second = std::move(replacement);
    } else {
        insertion->second = std::move(replacement);
    }
    resident_bytes_ = resident_bytes_ - previous_bytes + replacement_bytes;
    error_[0] = '\0';
    return true;
}

void Gles2TerrainRenderer::remove_lod(const std::int32_t key[3]) {
    if (!check_owner_thread("remove_lod") || !key) return;
    const std::array<std::int32_t, 3> lod_key{{key[0], key[1], key[2]}};
    const auto it = lods_.find(lod_key);
    if (it == lods_.end() || it->second.lod_dying) return;
    it->second.lod_dying = true;
    it->second.lod_dying_at = Gles2LodFade::Clock::now();
}

void Gles2TerrainRenderer::clear_lods() {
    if (!check_owner_thread("clear_lods")) return;
    for (auto& entry : lods_) {
        if (entry.second.opaque_vbo) glDeleteBuffers(1, &entry.second.opaque_vbo);
        if (entry.second.cutout_vbo) glDeleteBuffers(1, &entry.second.cutout_vbo);
        if (entry.second.translucent_vbo) glDeleteBuffers(1, &entry.second.translucent_vbo);
    }
    for (const auto& entry : lods_) resident_bytes_ -= entry.second.byte_size;
    lods_.clear();
}

void Gles2TerrainRenderer::remove_section(const std::int32_t key[3]) {
    if (!check_owner_thread("remove_section")) return;
    if (!key) return;
    const std::array<std::int32_t, 3> section_key{{key[0], key[1], key[2]}};
    const auto it = sections_.find(section_key);
    if (it == sections_.end()) return;
    if (it->second.opaque_vbo) glDeleteBuffers(1, &it->second.opaque_vbo);
    if (it->second.cutout_vbo) glDeleteBuffers(1, &it->second.cutout_vbo);
    if (it->second.translucent_vbo) glDeleteBuffers(1, &it->second.translucent_vbo);
    resident_bytes_ -= it->second.byte_size;
    sections_.erase(it);
}

bool Gles2TerrainRenderer::set_lod_cutout(const std::int32_t* columns, std::size_t count) {
    if (!check_owner_thread("set_lod_cutout")) return false;
    if (count && !columns) {
        std::snprintf(error_, sizeof(error_), "LOD cutout columns require x/z pairs");
        return false;
    }
    std::set<std::pair<std::int32_t, std::int32_t>> replacement;
    try {
        for (std::size_t i = 0; i < count; ++i) replacement.emplace(columns[i * 2], columns[i * 2 + 1]);
    } catch (const std::bad_alloc&) {
        std::snprintf(error_, sizeof(error_), "Not enough memory to retain LOD cutout columns");
        return false;
    } catch (const std::length_error&) {
        std::snprintf(error_, sizeof(error_), "LOD cutout column set exceeds its allocation limit");
        return false;
    }
    lod_cutout_.swap(replacement);
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::set_section_lod_retiring(const std::int32_t key[3], bool retiring) {
    if (!check_owner_thread("set_section_lod_retiring")) return false;
    if (!key) {
        std::snprintf(error_, sizeof(error_), "Retiring section key is required");
        return false;
    }
    const std::array<std::int32_t, 3> section_key{{key[0], key[1], key[2]}};
    const auto it = sections_.find(section_key);
    if (it == sections_.end()) {
        std::snprintf(error_, sizeof(error_), "Cannot retire a nonresident GLES2 section");
        return false;
    }
    if (retiring) {
        it->second.lod_dying = true;
        it->second.lod_dying_at = Gles2LodFade::Clock::now();
    } else {
        it->second.lod_dying = false;
        it->second.lod_dying_at = Gles2LodFade::TimePoint{};
        it->second.lod_shown_at = Gles2LodFade::Clock::now();
    }
    error_[0] = '\0';
    return true;
}

void Gles2TerrainRenderer::remove_column(std::int32_t section_x, std::int32_t section_z) {
    if (!check_owner_thread("remove_column")) return;
    for (auto it = sections_.begin(); it != sections_.end();) {
        if (it->first[0] == section_x && it->first[2] == section_z) {
            if (it->second.opaque_vbo) glDeleteBuffers(1, &it->second.opaque_vbo);
            if (it->second.cutout_vbo) glDeleteBuffers(1, &it->second.cutout_vbo);
            if (it->second.translucent_vbo) glDeleteBuffers(1, &it->second.translucent_vbo);
            resident_bytes_ -= it->second.byte_size;
            it = sections_.erase(it);
        } else {
            ++it;
        }
    }
}

void Gles2TerrainRenderer::clear_sections() {
    if (!check_owner_thread("clear_sections")) return;
    lod_cutout_.clear();
    for (auto& entry : sections_) {
        if (entry.second.opaque_vbo) glDeleteBuffers(1, &entry.second.opaque_vbo);
        if (entry.second.cutout_vbo) glDeleteBuffers(1, &entry.second.cutout_vbo);
        if (entry.second.translucent_vbo) glDeleteBuffers(1, &entry.second.translucent_vbo);
    }
    sections_.clear();
    resident_bytes_ = 0;
    for (const auto& entry : lods_) resident_bytes_ += entry.second.byte_size;
}

bool Gles2TerrainRenderer::set_dynamic_lights(const float* records, std::size_t count) {
    if (!check_owner_thread("set_dynamic_lights")) return false;
    Gles2DynamicLightArray next{};
    const auto validation = decode_gles2_dynamic_light_records(records, count, next);
    if (validation != Gles2DynamicLightDecodeError::None) {
        const char* reason = validation == Gles2DynamicLightDecodeError::TooMany ? "count exceeds 16" :
            validation == Gles2DynamicLightDecodeError::MissingRecords ? "record pointer is null" :
            validation == Gles2DynamicLightDecodeError::NonFinite ? "record contains a non-finite value" :
            "record level is not an integer in 1..=15";
        std::snprintf(error_, sizeof(error_), "Frame v1 dynamic-light %s", reason);
        return false;
    }
    if (dynamic_light_count_ == count && dynamic_lights_ == next) {
        error_[0] = '\0';
        return true;
    }
    dynamic_lights_ = next;
    dynamic_light_count_ = count;
    if (++dynamic_lights_revision_ == 0) {
        dynamic_lights_revision_ = 1;
        opaque_uniforms_.dynamic_lights_revision = 0;
        solid_uniforms_.dynamic_lights_revision = 0;
        translucent_uniforms_.dynamic_lights_revision = 0;
        water_mask_uniforms_.dynamic_lights_revision = 0;
        entity_shadow_uniforms_.dynamic_lights_revision = 0;
        energy_swirl_uniforms_.dynamic_lights_revision = 0;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::set_colored_lights(const float* records, std::size_t count) {
    if (!check_owner_thread("set_colored_lights")) return false;
    std::array<std::array<float, 4>, kMaxColoredLights> positions{};
    std::array<std::array<float, 4>, kMaxColoredLights> colors{};
    const auto validation = decode_gles2_colored_light_records(records, count, positions, colors);
    if (validation != Gles2ColoredLightDecodeError::None) {
        const char* reason = validation == Gles2ColoredLightDecodeError::TooMany ? "count exceeds 16" :
            validation == Gles2ColoredLightDecodeError::MissingRecords ? "record pointer is null" :
            validation == Gles2ColoredLightDecodeError::NonFinite ? "record contains a non-finite value" :
            "record is outside the native visual-light range";
        std::snprintf(error_, sizeof(error_), "Frame v1 colored-light %s", reason);
        return false;
    }
    colored_light_position_radius_ = positions;
    colored_light_color_intensity_ = colors;
    colored_light_count_ = count;
    if (++colored_lights_revision_ == 0) {
        colored_lights_revision_ = 1;
        opaque_uniforms_.colored_lights_revision = 0;
        solid_uniforms_.colored_lights_revision = 0;
        translucent_uniforms_.colored_lights_revision = 0;
        water_mask_uniforms_.colored_lights_revision = 0;
        entity_shadow_uniforms_.colored_lights_revision = 0;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::set_emissive_layers(
    const std::uint32_t* records, std::size_t count, std::size_t atlas_layer_count) {
    if (!check_owner_thread("set_emissive_layers")) return false;
    Gles2EmissiveLayerArray next{};
    const auto validation = decode_gles2_emissive_layer_records(
        records, count, atlas_layer_count, next);
    if (validation != Gles2EmissiveLayerDecodeError::None) {
        const char* reason = validation == Gles2EmissiveLayerDecodeError::TooMany ? "count exceeds 32" :
            validation == Gles2EmissiveLayerDecodeError::MissingRecords ? "record pointer is null" :
            validation == Gles2EmissiveLayerDecodeError::AtlasRange ? "atlas layer count is outside the 15-bit range" :
            validation == Gles2EmissiveLayerDecodeError::ReservedWords ? "record has nonzero reserved words" :
            validation == Gles2EmissiveLayerDecodeError::LayerRange ? "base or overlay layer is outside the atlas" :
            "base layers are not strictly increasing";
        std::snprintf(error_, sizeof(error_), "Frame v1 emissive layers %s", reason);
        return false;
    }
    if (!gles2_emissive_layers_highp_supported(
            count, atlas_width_, atlas_height_, fragment_highp_available_)) {
        std::snprintf(error_, sizeof(error_), "Frame v1 emissive layers disabled: fragment highp unavailable for atlas %ux%u (mediump limit 512 px)", atlas_width_, atlas_height_);
        return false;
    }
    if (!gles2_emissive_layers_changed(emissive_layer_count_, emissive_layers_, count, next)) {
        error_[0] = '\0';
        return true;
    }
    emissive_layers_ = next;
    emissive_layer_count_ = count;
    if (++emissive_layers_revision_ == 0) {
        emissive_layers_revision_ = 1;
        opaque_uniforms_.emissive_layers_revision = 0;
        solid_uniforms_.emissive_layers_revision = 0;
        translucent_uniforms_.emissive_layers_revision = 0;
        water_mask_uniforms_.emissive_layers_revision = 0;
        entity_shadow_uniforms_.emissive_layers_revision = 0;
    }
    error_[0] = '\0';
    return true;
}

void Gles2TerrainRenderer::draw_sections(const float* mvp, const double camera_position[3],
                                         const float fog_color[4], const float fog_range[4],
                                         float max_section_distance, std::uint64_t chunk_fade_ms,
                                         std::int32_t world_min_y,
                                         const std::int32_t (*visible_keys)[3],
                                         std::size_t visible_key_count, bool apply_visibility,
                                         bool draw_solid, bool draw_translucent) {
    if (!check_owner_thread("draw_sections")) return;
    error_[0] = '\0';
    for (int stale_error = 0; stale_error < 16; ++stale_error) {
        if (glGetError() == GL_NO_ERROR) break;
    }
    if (!opaque_program_ || !solid_program_ || !translucent_program_ || !mvp || !camera_position ||
        !fog_color || !fog_range) {
        std::snprintf(error_, sizeof(error_), "Terrain renderer or draw parameters are not initialized");
        return;
    }
    if (visible_key_count > 0 && !visible_keys) {
        std::snprintf(error_, sizeof(error_), "Cave-occlusion visible-section keys are inconsistent");
        return;
    }
    const auto finite_floats = [](const float* values, std::size_t count) {
        return std::all_of(values, values + count,
                           [](float value) { return std::isfinite(value); });
    };
    const auto finite_doubles = [](const double* values, std::size_t count) {
        return std::all_of(values, values + count,
                           [](double value) { return std::isfinite(value); });
    };
    if (!finite_floats(mvp, 16) || !finite_doubles(camera_position, 3) ||
        !finite_floats(fog_color, 4) || !finite_floats(fog_range, 4) ||
        !std::isfinite(max_section_distance)) {
        std::snprintf(error_, sizeof(error_), "Terrain draw parameters must contain only finite values");
        return;
    }
    const Gles2LodFade::TimePoint lod_now = Gles2LodFade::Clock::now();
    for (auto it = lods_.begin(); it != lods_.end();) {
        if (it->second.lod_dying &&
            Gles2LodFade::progress(it->second.lod_dying_at, lod_now) >= Gles2LodFade::kSteps) {
            if (it->second.opaque_vbo) glDeleteBuffers(1, &it->second.opaque_vbo);
            if (it->second.cutout_vbo) glDeleteBuffers(1, &it->second.cutout_vbo);
            if (it->second.translucent_vbo) glDeleteBuffers(1, &it->second.translucent_vbo);
            resident_bytes_ -= it->second.byte_size;
            it = lods_.erase(it);
        } else {
            ++it;
        }
    }
    auto& visible = visible_scratch_;
    visible.clear();
    const std::size_t visible_capacity_needed = sections_.size() + lods_.size();
    try {
        if (visible.capacity() < visible_capacity_needed) {
            visible.reserve(visible_capacity_needed);
        }
    } catch (const std::bad_alloc&) {
        std::snprintf(error_, sizeof(error_), "Not enough memory to grow the visible GLES2 section scratch list");
        return;
    } catch (const std::length_error&) {
        std::snprintf(error_, sizeof(error_), "Visible GLES2 section scratch list exceeds the vector allocation limit");
        return;
    }
    constexpr double kSectionCullRadius = 13.85640646;
    const double max_cull_distance = max_section_distance > 0.0f
        ? static_cast<double>(max_section_distance) + kSectionCullRadius : 0.0;
    const double max_section_distance_squared = max_cull_distance * max_cull_distance;
    constexpr double kSectionSize = 16.0;
    const float relative_camera[3] = {0.0f, 0.0f, 0.0f};
    const auto section_is_visible = [&](const std::array<std::int32_t, 3>& key) {
        return !apply_visibility || pavo::section_key_is_visible(
            visible_keys, visible_key_count, key.data());
    };
    for (const auto& entry : sections_) {
        if (!section_is_visible(entry.first)) continue;
        if (lod_cutout_.find({entry.first[0], entry.first[2]}) != lod_cutout_.end()) continue;
        // Keep world coordinates in double until after subtracting the f64 Frame camera.
        const double world_origin[3] = {
            static_cast<double>(entry.first[0]) * kSectionSize,
            static_cast<double>(world_min_y) + static_cast<double>(entry.first[1]) * kSectionSize,
            static_cast<double>(entry.first[2]) * kSectionSize
        };
        const double dx = world_origin[0] + 8.0 - camera_position[0];
        const double dy = world_origin[1] + entry.second.center_y - camera_position[1];
        const double dz = world_origin[2] + 8.0 - camera_position[2];
        const double distance_squared = dx * dx + dy * dy + dz * dz;
        if (max_section_distance_squared > 0.0 &&
            distance_squared > max_section_distance_squared) continue;
        float relative_origin[3];
        if (!gles2_camera_relative_origin(world_origin, camera_position, relative_origin)) {
            std::snprintf(error_, sizeof(error_), "Section camera-relative origin is outside the finite GLES2 coordinate range");
            return;
        }
        if (!gles2_aabb_intersects_clip(mvp, relative_origin, entry.second.bounds)) continue;
        float visibility = 1.0f;
        if (chunk_fade_ms > 0) {
            const auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                lod_now - entry.second.uploaded_at).count();
            visibility = static_cast<float>(std::clamp(
                static_cast<double>(elapsed_ms) / static_cast<double>(chunk_fade_ms), 0.0, 1.0));
        }
        // Store camera-relative origins for clip-space draws; shader fog distance
        // is the length of the same camera-relative vertex position.
        const std::uint32_t fade_code = entry.second.lod_dying
            ? Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now)
            : (entry.second.lod_shown_at != Gles2LodFade::TimePoint{}
                ? Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now) : 0u);
        visible.push_back({distance_squared, &entry.second,
                           {relative_origin[0], relative_origin[1], relative_origin[2]},
                           entry.first, fade_code, 0u, visibility, false});
    }

    // Horizon TileKey is {x, z, level}; its world origin is
    // {x * (16 << level), 0, z * (16 << level)}.
    for (const auto& entry : lods_) {
        const double tile_size = 16.0 * static_cast<double>(1u << entry.first[2]);
        const double world_origin[3] = {
            static_cast<double>(entry.first[0]) * tile_size,
            0.0,
            static_cast<double>(entry.first[1]) * tile_size
        };
        const double dx = world_origin[0] + tile_size * 0.5 - camera_position[0];
        const double dy = world_origin[1] + entry.second.center_y - camera_position[1];
        const double dz = world_origin[2] + tile_size * 0.5 - camera_position[2];
        const double distance_squared = dx * dx + dy * dy + dz * dz;
        float relative_origin[3];
        if (!gles2_camera_relative_origin(world_origin, camera_position, relative_origin)) {
            std::snprintf(error_, sizeof(error_), "LOD camera-relative origin is outside the finite GLES2 coordinate range");
            return;
        }
        if (!gles2_aabb_intersects_clip(mvp, relative_origin, entry.second.bounds)) continue;
        const std::uint32_t fade_code = entry.second.lod_dying
            ? Gles2LodFade::fade_out(entry.second.lod_dying_at,
                static_cast<std::uint8_t>(entry.first[2]), lod_now)
            : Gles2LodFade::fade_in(entry.second.lod_shown_at,
                static_cast<std::uint8_t>(entry.first[2]), lod_now);
        visible.push_back({distance_squared, &entry.second,
                           {relative_origin[0], relative_origin[1], relative_origin[2]},
                           entry.first, fade_code, static_cast<std::uint32_t>(entry.first[2]), 1.0f, true});
    }

    // Draw coarse LOD first, finer LOD next, and near sections last. This
    // leaves the previous terrain visible through the new tile's dither holes
    // and prevents far terrain from overwriting nearby sections.
    // The comparator fully orders distinct map keys, so stable_sort's
    // temporary allocation is unnecessary on this memory-constrained target.
    std::sort(visible.begin(), visible.end(),
              [](const VisibleSection& a, const VisibleSection& b) {
        if (a.is_lod != b.is_lod) return a.is_lod;
        if (a.is_lod && a.fade_level != b.fade_level) return a.fade_level > b.fade_level;
        return a.key < b.key;
    });
    TerrainDrawBindings draw_bindings;
    VertexAttribState vertex_attrib_state;
    clear_gl_errors();
    // Establish a deterministic GLES2 baseline for this pass. The HUD,
    // launcher and Android system overlays may have left unrelated state
    // active on the same EGL context; terrain must not inherit it.
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glEnable(GL_CULL_FACE);
    glCullFace(GL_BACK);
    glFrontFace(GL_CCW);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthRangef(0.0f, 1.0f);
    glEnable(GL_DEPTH_TEST);
    // Horizon's world projection is reversed-Z: near=1, far=0.
    glDepthFunc(GL_GEQUAL);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    glBlendEquation(GL_FUNC_ADD);
    if (draw_solid) {
        const auto draw_batch = [&](const VisibleSection& section, GLuint program,
                                    const UniformLocations& uniforms, GLuint vbo,
                                    GLsizei vertex_count,
                                    const std::vector<std::pair<GLint, GLsizei>>& ranges) {
            if (section.buffers->has_solid_ranges) {
                for (const auto& range : ranges) {
                    draw_section_range(program, uniforms, vbo, range.first, range.second,
                                       mvp, section.origin, relative_camera, fog_color, fog_range,
                                       section.fade_code, section.fade_level, section.visibility);
                }
            } else {
                draw_section_range(program, uniforms, vbo, 0, vertex_count,
                                   mvp, section.origin, relative_camera, fog_color, fog_range,
                                   section.fade_code, section.fade_level, section.visibility);
            }
        };
        const bool has_visible_lods = std::any_of(
            visible.begin(), visible.end(), [](const VisibleSection& section) { return section.is_lod; });
        if (has_visible_lods) {
            // WGPU disables split_terrain globally while any LOD is visible.
            // Preserve each section's original Part::All order and shader.
            for (const auto& section : visible) {
                const auto& buffers = *section.buffers;
                const auto mode = terrain_section_draw_mode(
                    buffers.partitioned_solid, section.fade_code, true);
                if (mode == TerrainSectionDrawMode::CombinedOpaqueCutout) {
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.opaque_vbo,
                               buffers.opaque_count, buffers.opaque_ranges);
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.cutout_vbo,
                               buffers.cutout_count, buffers.cutout_ranges);
                } else {
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.opaque_vbo,
                               buffers.opaque_count, buffers.opaque_ranges);
                }
            }
        } else {
            // Match gfx.rs [Part::Opaque, Part::Cutout, Part::All]. Stable
            // grouped sections use the fast opaque/cutout pipelines. Fading
            // grouped sections are Part::All and must stay adjacent in the
            // cutout phase; legacy interleaved meshes remain last.
            for (const auto& section : visible) {
                const auto& buffers = *section.buffers;
                const auto mode = terrain_section_draw_mode(
                    buffers.partitioned_solid, section.fade_code, false);
                if (mode == TerrainSectionDrawMode::SplitOpaqueCutout) {
                    draw_batch(section, opaque_program_, opaque_uniforms_, buffers.opaque_vbo,
                               buffers.opaque_count, buffers.opaque_ranges);
                }
            }
            for (const auto& section : visible) {
                const auto& buffers = *section.buffers;
                const auto mode = terrain_section_draw_mode(
                    buffers.partitioned_solid, section.fade_code, false);
                if (mode == TerrainSectionDrawMode::SplitOpaqueCutout) {
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.cutout_vbo,
                               buffers.cutout_count, buffers.cutout_ranges);
                } else if (mode == TerrainSectionDrawMode::CombinedOpaqueCutout) {
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.opaque_vbo,
                               buffers.opaque_count, buffers.opaque_ranges);
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.cutout_vbo,
                               buffers.cutout_count, buffers.cutout_ranges);
                }
            }
            for (const auto& section : visible) {
                const auto& buffers = *section.buffers;
                if (terrain_section_draw_mode(buffers.partitioned_solid, section.fade_code, false)
                    == TerrainSectionDrawMode::LegacyAll) {
                    draw_batch(section, solid_program_, solid_uniforms_, buffers.opaque_vbo,
                               buffers.opaque_count, buffers.opaque_ranges);
                }
            }
        }
    }

    if (draw_translucent) {
        std::sort(visible.begin(), visible.end(),
                  [](const VisibleSection& a, const VisibleSection& b) {
                      if (a.distance_squared != b.distance_squared) {
                          return a.distance_squared > b.distance_squared;
                      }
                      return a.key < b.key;
                  });
        glEnable(GL_BLEND);
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,
                            GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        // Horizon's pinned translucent pipeline retains depth writes.
        glDepthMask(GL_TRUE);
        for (const auto& section : visible) {
            draw_section_range(translucent_program_, translucent_uniforms_,
                               section.buffers->translucent_vbo, 0,
                               section.buffers->translucent_count, mvp, section.origin,
                               relative_camera, fog_color, fog_range,
                               section.fade_code, section.fade_level, section.visibility);
        }
        glDepthMask(GL_TRUE);
        glDisable(GL_BLEND);
    }
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(0);
    const GLenum draw_error = glGetError();
    if (draw_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Terrain draw failed (GL 0x%x)", draw_error);
        return;
    }
    error_[0] = '\0';
}

bool Gles2TerrainRenderer::update_lightmap(const std::uint8_t* rgba, std::size_t byte_count) {
    if (!check_owner_thread("update_lightmap")) return false;
    if (!lightmap_texture_ || !rgba || byte_count != 16u * 16u * 4u) {
        std::snprintf(error_, sizeof(error_), "Lightmap update requires exactly 16x16 RGBA pixels");
        return false;
    }
    clear_gl_errors();
    GLenum error = GL_NO_ERROR;
    {
        TextureUploadState upload_state(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, lightmap_texture_);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    }
    error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Lightmap texture update failed (GL 0x%x)", error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

void Gles2TerrainRenderer::draw_buffer_range(GLuint program, const UniformLocations& uniforms,
                                             GLuint buffer, GLint first, GLsizei count, const float* mvp,
                                       const float section_origin[3], const float camera_position[3],
                                       const float fog_color[4], const float fog_range[4],
                                             std::uint32_t lod_fade_code, std::uint32_t lod_level,
                                             bool direct_uv, bool nether_lighting,
                                              GLuint item_glint_texture, GLuint armor_glint_texture,
                                             float glint_alpha, float glint_ticks,
                                             GLuint atlas_override, int atlas_width_override,
                                             int atlas_height_override, float celestial_mode,
                                             bool crumbling, const float crumbling_sprite_size[2],
                                             float section_visibility,
                                             const float end_portal_sprites[8],
                                             float shader_game_time) {
    if (!program || !buffer || count <= 0) return;
    glUseProgram(program);
    if (uniforms.dynamic_light_count >= 0 &&
        uniforms.dynamic_lights_revision != dynamic_lights_revision_) {
        glUniform1i(uniforms.dynamic_light_count, static_cast<GLint>(dynamic_light_count_));
        if (dynamic_light_count_ != 0) {
            glUniform4fv(uniforms.dynamic_lights, static_cast<GLsizei>(dynamic_light_count_),
                         dynamic_lights_[0].data());
        }
        uniforms.dynamic_lights_revision = dynamic_lights_revision_;
    }
    if (uniforms.colored_light_count >= 0 &&
        uniforms.colored_lights_revision != colored_lights_revision_) {
        glUniform1i(uniforms.colored_light_count, static_cast<GLint>(colored_light_count_));
        if (colored_light_count_ != 0) {
            glUniform4fv(uniforms.colored_light_position_radius,
                         static_cast<GLsizei>(colored_light_count_),
                         colored_light_position_radius_[0].data());
            glUniform4fv(uniforms.colored_light_color_intensity,
                         static_cast<GLsizei>(colored_light_count_),
                         colored_light_color_intensity_[0].data());
        }
        uniforms.colored_lights_revision = colored_lights_revision_;
    }
    if (uniforms.emissive_layer_count >= 0 &&
        uniforms.emissive_layers_revision != emissive_layers_revision_) {
        glUniform1i(uniforms.emissive_layer_count, static_cast<GLint>(emissive_layer_count_));
        if (emissive_layer_count_ != 0) {
            glUniform2fv(uniforms.emissive_layers, static_cast<GLsizei>(emissive_layer_count_),
                         emissive_layers_[0].data());
        }
        uniforms.emissive_layers_revision = emissive_layers_revision_;
    }
    if (uniforms.mvp >= 0) glUniformMatrix4fv(uniforms.mvp, 1, GL_FALSE, mvp);
    if (uniforms.section_origin >= 0) glUniform3fv(uniforms.section_origin, 1, section_origin);
    if (uniforms.camera_position >= 0) glUniform3fv(uniforms.camera_position, 1, camera_position);
    if (uniforms.fog_color >= 0) glUniform4fv(uniforms.fog_color, 1, fog_color);
    if (uniforms.fog_range >= 0) glUniform4fv(uniforms.fog_range, 1, fog_range);
    if (uniforms.lod_fade_code >= 0) glUniform1f(uniforms.lod_fade_code, static_cast<float>(lod_fade_code));
    if (uniforms.lod_level >= 0) glUniform1f(uniforms.lod_level, static_cast<float>(lod_level));
    if (uniforms.section_visibility >= 0) {
        glUniform1f(uniforms.section_visibility, std::clamp(section_visibility, 0.0f, 1.0f));
    }
    const int draw_atlas_width = atlas_width_override > 0 ? atlas_width_override : atlas_width_;
    const int draw_atlas_height = atlas_height_override > 0 ? atlas_height_override : atlas_height_;
    if (uniforms.atlas_size >= 0) glUniform2f(uniforms.atlas_size,
                static_cast<float>(draw_atlas_width), static_cast<float>(draw_atlas_height));
    if (uniforms.sprite_size >= 0) glUniform1f(uniforms.sprite_size, static_cast<float>(sprite_size_));
    if (uniforms.direct_uv >= 0) glUniform1f(uniforms.direct_uv, direct_uv ? 1.0f : 0.0f);
    if (uniforms.nether_lighting >= 0) glUniform1f(uniforms.nether_lighting, nether_lighting ? 1.0f : 0.0f);
    if (uniforms.celestial >= 0) glUniform1f(uniforms.celestial, celestial_mode);
    if (uniforms.crumbling >= 0) glUniform1f(uniforms.crumbling, crumbling ? 1.0f : 0.0f);
    if (uniforms.crumbling_sprite >= 0) {
        glUniform2f(uniforms.crumbling_sprite,
                    crumbling && crumbling_sprite_size ? crumbling_sprite_size[0] : 0.0f,
                    crumbling && crumbling_sprite_size ? crumbling_sprite_size[1] : 0.0f);
    }
    if (end_portal_sprites != nullptr) {
        if (uniforms.end_portal_sprites >= 0) glUniform4fv(uniforms.end_portal_sprites, 2, end_portal_sprites);
        if (uniforms.shader_game_time >= 0) glUniform1f(uniforms.shader_game_time, shader_game_time);
    }
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, atlas_override ? atlas_override : atlas_texture_);
    if (uniforms.terrain_atlas >= 0) glUniform1i(uniforms.terrain_atlas, 0);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, lightmap_texture_);
    if (uniforms.lightmap >= 0) glUniform1i(uniforms.lightmap, 1);
    if (uniforms.item_glint >= 0) {
        glActiveTexture(GL_TEXTURE2);
        glBindTexture(GL_TEXTURE_2D, item_glint_texture);
        glUniform1i(uniforms.item_glint, 2);
    }
    if (uniforms.glint_alpha >= 0) glUniform1f(uniforms.glint_alpha, glint_alpha);
    if (uniforms.armor_glint >= 0) {
        glActiveTexture(GL_TEXTURE3);
        glBindTexture(GL_TEXTURE_2D, armor_glint_texture);
        glUniform1i(uniforms.armor_glint, 3);
    }
    // Keep scroll uniforms in [0, 1]: GLES2 only guarantees mediump
    // fragment precision, whose range cannot represent the 110000/30000 ms
    // source clock. Compute the exact repeating phases on the CPU instead.
    const float glint_offset_u = normalized_glint_phase(glint_ticks, 110000.0f);
    const float glint_offset_v = normalized_glint_phase(glint_ticks, 30000.0f);
    if (uniforms.glint_offset_u >= 0) glUniform1f(uniforms.glint_offset_u, glint_offset_u);
    if (uniforms.glint_offset_v >= 0) glUniform1f(uniforms.glint_offset_v, glint_offset_v);

    glBindBuffer(GL_ARRAY_BUFFER, buffer);
    const GLsizei stride = sizeof(Gles2TerrainVertex);
    glEnableVertexAttribArray(0);
    glEnableVertexAttribArray(1);
    glEnableVertexAttribArray(2);
    glEnableVertexAttribArray(3);
    glEnableVertexAttribArray(4);
    glEnableVertexAttribArray(5);
    glEnableVertexAttribArray(6);
    glEnableVertexAttribArray(7);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, position)));
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, uv)));
    glVertexAttribPointer(2, 2, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, atlas_origin)));
    glVertexAttribPointer(3, 2, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, atlas_scale)));
    glVertexAttribPointer(4, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, color)));
    glVertexAttribPointer(5, 2, GL_UNSIGNED_BYTE, GL_TRUE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, light)));
    // For entity vertices the adjacent pair is {overlay id, HDR tier}; terrain
    // shaders consume only x. This keeps the GLES2 attribute budget at eight.
    glVertexAttribPointer(6, 2, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, opaque_layer)));
    if (direct_uv) {
        glVertexAttribPointer(7, 2, GL_FLOAT, GL_FALSE, stride,
                              reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, glint_uv)));
    } else {
        glVertexAttribPointer(7, 2, GL_UNSIGNED_BYTE, GL_TRUE, stride,
                              reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, emission)));
    }
    glDrawArrays(GL_TRIANGLES, first, count);
    for (GLuint index = 0; index <= 7; ++index) glDisableVertexAttribArray(index);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
}

void Gles2TerrainRenderer::draw_section_range(
    GLuint program, const UniformLocations& uniforms, GLuint buffer, GLint first, GLsizei count,
    const float* mvp, const float section_origin[3], const float camera_position[3],
    const float fog_color[4], const float fog_range[4], std::uint32_t lod_fade_code,
    std::uint32_t lod_level, float section_visibility) {
    draw_buffer_range(program, uniforms, buffer, first, count, mvp, section_origin,
                      camera_position, fog_color, fog_range, lod_fade_code, lod_level,
                      false, false, 0, 0, 0.0f, 0.0f, 0, 0, 0, false, false,
                      nullptr, section_visibility);
}

bool Gles2TerrainRenderer::supports_energy_swirl(int atlas_width, int atlas_height) const {
    if (atlas_width <= 0 || atlas_height <= 0) return false;
    // Without fragment highp, mediump cannot address every texel of larger
    // atlases. 512px is the conservative limit for exact texel-centre sampling.
    return fragment_highp_available_ || (atlas_width <= 512 && atlas_height <= 512);
}

bool Gles2TerrainRenderer::draw_entity_batch(
    const Gles2TerrainVertex* vertices, std::size_t count, const float* mvp,
    const float camera_position[3], const float fog_color[4], const float fog_range[4],
    GLuint entity_atlas_texture, int entity_atlas_width, int entity_atlas_height,
    GLuint item_glint_texture, GLuint armor_glint_texture,
    float glint_alpha, float glint_ticks,
    bool additive, bool see_through, bool polygon_offset, bool water_mask,
    bool entity_shadow, bool translucent_item, bool nether_lighting, bool celestial,
    bool crumbling, bool translucent_crumbling, const float crumbling_sprite_size[2],
    const float end_portal_sprites[8], float shader_game_time) {
    if (!check_owner_thread("draw_entity_batch")) return false;
    error_[0] = '\0';
    if ((count && !vertices) || count % 3 != 0 || ((celestial || crumbling) && count % 6 != 0) || !mvp || !camera_position ||
        !fog_color || !fog_range || !solid_program_ || !translucent_program_ ||
        !item_glint_texture || !armor_glint_texture || !std::isfinite(glint_alpha) || !std::isfinite(glint_ticks) ||
        (count && !water_mask && (!entity_atlas_texture || entity_atlas_width <= 0 || entity_atlas_height <= 0)) ||
        (water_mask && !water_mask_program_) ||
        (entity_shadow && !entity_shadow_program_) ||
        (additive && (see_through || polygon_offset || water_mask || entity_shadow || translucent_item)) ||
        (see_through && (polygon_offset || water_mask || entity_shadow || translucent_item)) ||
        (polygon_offset && (water_mask || entity_shadow || translucent_item)) ||
        (water_mask && (entity_shadow || translucent_item)) || (entity_shadow && translucent_item) ||
        (celestial && (additive || see_through || polygon_offset || water_mask || entity_shadow || translucent_item || crumbling)) ||
        (crumbling && (additive || see_through || water_mask || entity_shadow || translucent_item || celestial ||
                       !crumbling_sprite_size || !std::isfinite(crumbling_sprite_size[0]) ||
                       !std::isfinite(crumbling_sprite_size[1]) || crumbling_sprite_size[0] <= 0.0f ||
                       crumbling_sprite_size[1] <= 0.0f || crumbling_sprite_size[0] > 1.0f ||
                       crumbling_sprite_size[1] > 1.0f || polygon_offset)) ||
        (!crumbling && translucent_crumbling)) {
        std::snprintf(error_, sizeof(error_), "Invalid GLES2 entity batch or renderer state");
        return false;
    }
    if (count == 0) return true;
    if (count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) /
                    sizeof(Gles2TerrainVertex) ||
        count > std::numeric_limits<std::size_t>::max() / sizeof(Gles2TerrainVertex)) {
        std::snprintf(error_, sizeof(error_), "GLES2 entity batch exceeds the draw or allocation limit");
        return false;
    }
    const auto finite = [](const float* values, std::size_t n) {
        return std::all_of(values, values + n,
                           [](float value) { return std::isfinite(value); });
    };
    if (!finite(mvp, 16) || !finite(camera_position, 3) ||
        !finite(fog_color, 4) || !finite(fog_range, 2)) {
        std::snprintf(error_, sizeof(error_), "GLES2 entity frame contains non-finite camera or fog values");
        return false;
    }
    if (!terrain_vertices_are_finite(vertices, count)) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 entity batch contains a non-finite position, UV, atlas coordinate, or material value");
        return false;
    }
    bool has_energy_swirl = false;
    for (std::size_t index = 0; index < count; ++index) {
        if (std::fabs(vertices[index].opaque_layer - 34.0f) <= 0.001f) {
            has_energy_swirl = true;
            break;
        }
    }
    if (has_energy_swirl) {
        if (count % 6 != 0 || !energy_swirl_program_ || additive || see_through ||
            polygon_offset || water_mask || entity_shadow || translucent_item ||
            celestial || crumbling || !supports_energy_swirl(entity_atlas_width, entity_atlas_height)) {
            std::snprintf(error_, sizeof(error_), "Invalid GLES2 energy-swirl batch, atlas precision, or render state");
            return false;
        }
        for (std::size_t quad = 0; quad < count; quad += 6) {
            const auto& first = vertices[quad];
            const std::uint32_t packed_size =
                static_cast<std::uint32_t>(first.color[0]) |
                (static_cast<std::uint32_t>(first.color[1]) << 8u) |
                (static_cast<std::uint32_t>(first.color[2]) << 16u) |
                (static_cast<std::uint32_t>(first.color[3]) << 24u);
            const pavo::gles2_energy_swirl::Vec2 origin{first.glint_uv[0], first.glint_uv[1]};
            if (!pavo::gles2_energy_swirl::valid_sprite_rect(
                    origin, packed_size, entity_atlas_width, entity_atlas_height)) {
                std::snprintf(error_, sizeof(error_), "Energy-swirl sprite rectangle is outside the live shared atlas");
                return false;
            }
            for (std::size_t vertex = 0; vertex < 6; ++vertex) {
                const auto& current = vertices[quad + vertex];
                if (std::fabs(current.opaque_layer - 34.0f) > 0.001f ||
                    current.entity_tier != 0.0f || current.material_flags != 34 ||
                    current.emission != 0 ||
                    current.light[0] != 0 || current.light[1] != 0 ||
                    current.atlas_origin[0] != 0.0f || current.atlas_origin[1] != 0.0f ||
                    current.atlas_scale[0] != 0.0f || current.atlas_scale[1] != 0.0f ||
                    std::fabs(current.glint_uv[0] - origin.x) > 0.000001f ||
                    std::fabs(current.glint_uv[1] - origin.y) > 0.000001f ||
                    std::memcmp(current.color, first.color, sizeof(first.color)) != 0 ||
                    std::fabs(current.uv[0]) > 2.0f || std::fabs(current.uv[1]) > 2.0f) {
                    std::snprintf(error_, sizeof(error_), "Energy-swirl quad has mixed packed sprite metadata or unsupported material flags");
                    return false;
                }
            }
        }
    }
    bool has_end_portal = false;
    for (std::size_t index = 0; index < count; ++index) {
        if (gles2_end_portal::layer_count(vertices[index].opaque_layer) != 0) {
            has_end_portal = true;
            break;
        }
    }
    if (has_end_portal && has_energy_swirl) {
        std::snprintf(error_, sizeof(error_), "End portals and energy swirls require separate ordered entity batches");
        return false;
    }
    if (has_end_portal) {
        if (count % 6 != 0 || additive || see_through || polygon_offset || water_mask ||
            entity_shadow || translucent_item || celestial || crumbling ||
            !gles2_end_portal::valid_sprites(end_portal_sprites) ||
            !gles2_end_portal::valid_time(shader_game_time)) {
            std::snprintf(error_, sizeof(error_), "Invalid GLES2 End portal batch, atlas rectangles, or game time");
            return false;
        }
        for (int sprite = 0; sprite < 2; ++sprite) {
            const float pixel_width = end_portal_sprites[sprite * 4 + 2] * static_cast<float>(entity_atlas_width);
            const float pixel_height = end_portal_sprites[sprite * 4 + 3] * static_cast<float>(entity_atlas_height);
            if (pixel_width < 1.0f || pixel_height < 1.0f) {
                std::snprintf(error_, sizeof(error_), "GLES2 End portal sprite rectangle is smaller than one atlas texel");
                return false;
            }
        }
        for (std::size_t base = 0; base < count; base += 6) {
            int portal_layers = 0;
            for (std::size_t corner = 0; corner < 6; ++corner) {
                portal_layers = std::max(portal_layers,
                    gles2_end_portal::layer_count(vertices[base + corner].opaque_layer));
            }
            if (portal_layers == 0) continue;
            const float expected_overlay = portal_layers == 15 ? 9.0f : 10.0f;
            for (std::size_t corner = 0; corner < 6; ++corner) {
                const auto& vertex = vertices[base + corner];
                if (std::fabs(vertex.opaque_layer - expected_overlay) > 0.001f ||
                    vertex.entity_tier != 0.0f ||
                    vertex.uv[0] != 0.0f || vertex.uv[1] != 0.0f ||
                    vertex.color[0] != 0 || vertex.color[1] != 0 ||
                    vertex.color[2] != 0 || vertex.color[3] != 0 ||
                    vertex.light[0] != 0 || vertex.light[1] != 0 ||
                    vertex.atlas_origin[0] != 0.0f || vertex.atlas_origin[1] != 0.0f ||
                    vertex.atlas_scale[0] != 0.0f || vertex.atlas_scale[1] != 0.0f ||
                    vertex.glint_uv[0] != 0.0f || vertex.glint_uv[1] != 0.0f) {
                    std::snprintf(error_, sizeof(error_),
                                  "GLES2 End portal quad violates the position-only vanilla vertex contract");
                    return false;
                }
            }
        }
    }
    bool lightning = false;
    if (additive) {
        const bool has_lightning_tag = gles2_has_vanilla_lightning_tag(vertices, count);
        if (has_lightning_tag) {
            const bool valid_lightning = gles2_is_vanilla_lightning_batch(vertices, count);
            if (!valid_lightning || celestial) {
                std::snprintf(error_, sizeof(error_),
                              "GLES2 additive lightning batch has an invalid vanilla vertex contract");
                return false;
            }
            lightning = true;
        }
    }
    const float celestial_mode = celestial ? 1.0f : (lightning ? 2.0f : 0.0f);
    if (celestial) {
        for (std::size_t i = 0; i < count; ++i) {
            const float overlay = vertices[i].opaque_layer;
            const float tier = vertices[i].entity_tier;
            if (std::fabs(overlay - 2.0f) > 0.001f ||
                vertices[i].light[0] != 0 || vertices[i].light[1] != 0 ||
                !std::isfinite(tier) || tier < 0.0f || tier > 4.0f ||
                std::fabs(tier - std::floor(tier + 0.5f)) > 0.001f) {
                std::snprintf(error_, sizeof(error_),
                              "GLES2 celestial batch contains an unsupported overlay or HDR tier");
                return false;
            }
        }
    }
    if (crumbling) {
        const float expected_overlay = translucent_crumbling ? 12.0f : 11.0f;
        for (std::size_t i = 0; i < count; ++i) {
            if (std::fabs(vertices[i].opaque_layer - expected_overlay) > 0.001f ||
                vertices[i].entity_tier != 0.0f || vertices[i].light[0] != 0 || vertices[i].light[1] != 0 ||
                vertices[i].color[0] != 255 || vertices[i].color[1] != 255 ||
                vertices[i].color[2] != 255 || vertices[i].color[3] != 255 ||
                vertices[i].atlas_origin[0] != 0.0f || vertices[i].atlas_origin[1] != 0.0f ||
                vertices[i].atlas_scale[0] != 0.0f || vertices[i].atlas_scale[1] != 0.0f ||
                std::fabs(vertices[i].uv[0]) > 2.0f || std::fabs(vertices[i].uv[1]) > 2.0f ||
                vertices[i].glint_uv[0] < 0.0f || vertices[i].glint_uv[0] > 1.0f ||
                vertices[i].glint_uv[1] < 0.0f || vertices[i].glint_uv[1] > 1.0f) {
                std::snprintf(error_, sizeof(error_), "GLES2 crumbling batch contains an unsupported overlay, light, normal or HDR tier");
                return false;
            }
        }
        for (std::size_t quad = 0; quad < count; quad += 6) {
            const float origin_u = vertices[quad].glint_uv[0];
            const float origin_v = vertices[quad].glint_uv[1];
            for (std::size_t vertex = 1; vertex < 6; ++vertex) {
                if (std::fabs(vertices[quad + vertex].glint_uv[0] - origin_u) > 0.000001f ||
                    std::fabs(vertices[quad + vertex].glint_uv[1] - origin_v) > 0.000001f) {
                    std::snprintf(error_, sizeof(error_), "GLES2 crumbling quad has mixed destroy-stage atlas origins");
                    return false;
                }
            }
        }
    }
    std::vector<Gles2TerrainVertex> crumbling_vertices;
    const Gles2TerrainVertex* upload_vertices = vertices;
    int crumbling_sprite_width = 0;
    int crumbling_sprite_height = 0;
    if (crumbling) {
        crumbling_sprite_width = static_cast<int>(std::floor(
            crumbling_sprite_size[0] * entity_atlas_width + 0.5f));
        crumbling_sprite_height = static_cast<int>(std::floor(
            crumbling_sprite_size[1] * entity_atlas_height + 0.5f));
        if (crumbling_sprite_width <= 0 || crumbling_sprite_height <= 0 ||
            crumbling_sprite_width > 64 || crumbling_sprite_height > 64 ||
            crumbling_sprite_width > entity_atlas_width || crumbling_sprite_height > entity_atlas_height) {
            std::snprintf(error_, sizeof(error_), "Crumbling sprite extent is outside the mediump-safe 1..64px range");
            return false;
        }
        if (crumbling_stage_count_ == 0 || crumbling_atlas_texture_ != entity_atlas_texture ||
            crumbling_atlas_width_ != entity_atlas_width || crumbling_atlas_height_ != entity_atlas_height ||
            crumbling_sprite_width_ != crumbling_sprite_width || crumbling_sprite_height_ != crumbling_sprite_height ||
            !crumbling_stage_texture_ || !crumbling_stage_texture_ready_) {
            std::snprintf(error_, sizeof(error_), "Crumbling stage sprites were not pre-copied from this frame's shared atlas");
            return false;
        }
        try {
            crumbling_vertices.reserve(count);
            for (std::size_t quad = 0; quad < count; quad += 6) {
                const int origin_x = static_cast<int>(std::floor(
                    vertices[quad].glint_uv[0] * entity_atlas_width + 0.5f));
                const int origin_y = static_cast<int>(std::floor(
                    vertices[quad].glint_uv[1] * entity_atlas_height + 0.5f));
                if (origin_x < 0 || origin_y < 0 ||
                    origin_x > entity_atlas_width - crumbling_sprite_width ||
                    origin_y > entity_atlas_height - crumbling_sprite_height) {
                    std::snprintf(error_, sizeof(error_), "Crumbling stage origin is outside the shared entity atlas");
                    return false;
                }
                std::size_t stage_index = crumbling_stage_count_;
                for (std::size_t stage = 0; stage < crumbling_stage_count_; ++stage) {
                    if (crumbling_stage_origin_x_[stage] == origin_x &&
                        crumbling_stage_origin_y_[stage] == origin_y) {
                        stage_index = stage;
                        break;
                    }
                }
                if (stage_index >= crumbling_stage_count_) {
                    std::snprintf(error_, sizeof(error_), "Crumbling stage origin was not prepared before frame clear");
                    return false;
                }
                for (std::size_t vertex = 0; vertex < 6; ++vertex) {
                    Gles2TerrainVertex local = vertices[quad + vertex];
                    // The 16-bit origin is mapped to one of ten fixed 64px
                    // slots in a compact mediump-safe texture. A per-vertex
                    // integer stage index preserves original draw order.
                    local.glint_uv[0] = static_cast<float>(stage_index);
                    local.glint_uv[1] = 0.0f;
                    crumbling_vertices.push_back(local);
                }
            }
        } catch (const std::bad_alloc&) {
            std::snprintf(error_, sizeof(error_), "Not enough memory to group GLES2 destroy-stage quads");
            return false;
        } catch (const std::length_error&) {
            std::snprintf(error_, sizeof(error_), "GLES2 destroy-stage grouping exceeds vector limits");
            return false;
        }
        if (crumbling_vertices.size() != count) {
            std::snprintf(error_, sizeof(error_), "GLES2 destroy-stage grouping did not preserve the complete triangle list");
            return false;
        }
        upload_vertices = crumbling_vertices.data();
    }
    // Reuse one event-thread-owned VBO across the entity and additive batches.
    // Allocate a replacement only when this frame exceeds the retained capacity;
    // keep the old buffer intact until the replacement upload has succeeded.
    const GLsizeiptr required_bytes =
        static_cast<GLsizeiptr>(count * sizeof(Gles2TerrainVertex));
    clear_gl_errors();
    if (!entity_vbo_ || static_cast<std::size_t>(required_bytes) > entity_vbo_capacity_bytes_) {
        GLuint replacement_buffer = 0;
        glGenBuffers(1, &replacement_buffer);
        const GLenum allocation_error = glGetError();
        if (!replacement_buffer || allocation_error != GL_NO_ERROR) {
            if (replacement_buffer) glDeleteBuffers(1, &replacement_buffer);
            std::snprintf(error_, sizeof(error_),
                          "Could not allocate reusable GLES2 entity buffer (GL 0x%x)",
                          allocation_error);
            return false;
        }
        {
            ArrayBufferUploadState upload_state;
            glBindBuffer(GL_ARRAY_BUFFER, replacement_buffer);
            glBufferData(GL_ARRAY_BUFFER, required_bytes, upload_vertices, GL_STREAM_DRAW);
        }
        const GLenum upload_error = glGetError();
        if (upload_error != GL_NO_ERROR) {
            glDeleteBuffers(1, &replacement_buffer);
            std::snprintf(error_, sizeof(error_),
                          "GLES2 entity buffer growth upload failed: 0x%x", upload_error);
            return false;
        }
        if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);
        entity_vbo_ = replacement_buffer;
        entity_vbo_capacity_bytes_ = static_cast<std::size_t>(required_bytes);
    } else {
        {
            ArrayBufferUploadState upload_state;
            glBindBuffer(GL_ARRAY_BUFFER, entity_vbo_);
            // Orphan the previous store before refilling: the preceding draw may
            // still be consuming it asynchronously on the GPU.
            glBufferData(GL_ARRAY_BUFFER,
                         static_cast<GLsizeiptr>(entity_vbo_capacity_bytes_),
                         nullptr, GL_STREAM_DRAW);
            glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices);
        }
        const GLenum upload_error = glGetError();
        if (upload_error != GL_NO_ERROR) {
            std::snprintf(error_, sizeof(error_),
                          "GLES2 entity buffer sub-update failed: 0x%x", upload_error);
            return false;
        }
    }
    const float origin[3] = {0.0f, 0.0f, 0.0f};
    {
        TerrainDrawBindings draw_bindings;
        VertexAttribState vertex_attrib_state;
        clear_gl_errors();
        if (see_through || polygon_offset || entity_shadow || crumbling) {
            glEnable(GL_CULL_FACE);
            glCullFace(GL_BACK);
        } else {
            glDisable(GL_CULL_FACE);
        }
        if (polygon_offset || entity_shadow || crumbling) {
            glEnable(GL_POLYGON_OFFSET_FILL);
            if (entity_shadow) glPolygonOffset(0.015f, 128.0f);
            else glPolygonOffset(1.0f, 10.0f);
        } else {
            glDisable(GL_POLYGON_OFFSET_FILL);
        }
        glEnable(GL_DEPTH_TEST);
        glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);
        glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);
        glColorMask(!water_mask, !water_mask, !water_mask, !water_mask);
        if (has_energy_swirl) {
            glEnable(GL_BLEND);
            glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
            glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ONE, GL_ONE);
        } else if (celestial) {
            glDisable(GL_SCISSOR_TEST);
            glEnable(GL_BLEND);
            glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
            glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ZERO, GL_ONE_MINUS_SRC_ALPHA);
        } else if (crumbling) {
            glEnable(GL_BLEND);
            glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
            glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO);
        } else if (water_mask) {
            glDisable(GL_BLEND);
        } else {
            glEnable(GL_BLEND);
            glBlendEquation(GL_FUNC_ADD);
            glBlendFunc(GL_SRC_ALPHA, additive ? GL_ONE : GL_ONE_MINUS_SRC_ALPHA);
        }
        const GLuint entity_program = water_mask ? water_mask_program_ :
            (entity_shadow ? entity_shadow_program_ :
             (has_energy_swirl ? energy_swirl_program_ : translucent_program_));
        const UniformLocations& entity_uniforms = water_mask ? water_mask_uniforms_ :
            (entity_shadow ? entity_shadow_uniforms_ :
             (has_energy_swirl ? energy_swirl_uniforms_ : translucent_uniforms_));
        if (crumbling) {
            const float local_sprite_size[2] = {
                static_cast<float>(crumbling_sprite_width) / crumbling_stage_texture_width_,
                static_cast<float>(crumbling_sprite_height) / crumbling_stage_texture_height_,
            };
            draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0,
                              static_cast<GLsizei>(count), mvp, origin, camera_position,
                              fog_color, fog_range, 0u, 0u, true, nether_lighting,
                              item_glint_texture, armor_glint_texture,
                              std::clamp(glint_alpha, 0.0f, 1.0f), glint_ticks,
                              crumbling_stage_texture_, crumbling_stage_texture_width_,
                              crumbling_stage_texture_height_, false, true, local_sprite_size);
        } else {
            draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0,
                              static_cast<GLsizei>(count), mvp, origin, camera_position,
                              fog_color, fog_range, 0u, 0u, true, nether_lighting,
                              item_glint_texture, armor_glint_texture,
                              std::clamp(glint_alpha, 0.0f, 1.0f), glint_ticks,
                              entity_atlas_texture, entity_atlas_width, entity_atlas_height,
                              celestial_mode, false, nullptr, 1.0f,
                              has_end_portal ? end_portal_sprites : nullptr,
                              has_end_portal ? shader_game_time : 0.0f);
        }
    }
    // The scoped draw-state guard restores depth, blend and program state.
    const GLenum draw_error = glGetError();
    if (draw_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 entity draw failed: 0x%x", draw_error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2TerrainRenderer::clear_depth_for_hand() {
    if (!check_owner_thread("clear_depth_for_hand")) return false;
    clear_gl_errors();
    GLboolean previous_depth_mask = GL_TRUE;
    GLfloat previous_depth_clear = 1.0f;
    const GLboolean previous_scissor = glIsEnabled(GL_SCISSOR_TEST);
    glGetBooleanv(GL_DEPTH_WRITEMASK, &previous_depth_mask);
    glGetFloatv(GL_DEPTH_CLEAR_VALUE, &previous_depth_clear);
    const GLenum query_error = glGetError();
    if (query_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "Could not query GLES2 depth-clear state for first-person hand (GL 0x%x)", query_error);
        return false;
    }

    // WGPU's hand pass clears depth to 0 (reversed-Z) with no scissor. Keep
    // colour untouched and restore every state changed by this clear.
    glDisable(GL_SCISSOR_TEST);
    glDepthMask(GL_TRUE);
    glClearDepthf(0.0f);
    glClear(GL_DEPTH_BUFFER_BIT);
    const GLenum clear_error = glGetError();

    glClearDepthf(previous_depth_clear);
    glDepthMask(previous_depth_mask);
    if (previous_scissor) glEnable(GL_SCISSOR_TEST);
    else glDisable(GL_SCISSOR_TEST);
    const GLenum restore_error = glGetError();
    if (clear_error != GL_NO_ERROR || restore_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_),
                      "GLES2 first-person depth clear failed (clear 0x%x, restore 0x%x)",
                      clear_error, restore_error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

void Gles2TerrainRenderer::draw(const float* mvp, const float section_origin[3],
                                const float camera_position[3], const float fog_color[4],
                                const float fog_range[4]) {
    if (!check_owner_thread("draw")) return;
    if (!solid_program_ || !translucent_program_ || !mvp || !section_origin ||
        !camera_position || !fog_color || !fog_range) return;
    TerrainDrawBindings draw_bindings;
    VertexAttribState vertex_attrib_state;
    clear_gl_errors();
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_GEQUAL);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    draw_buffer_range(solid_program_, solid_uniforms_, solid_vbo_, 0, solid_count_, mvp,
                      section_origin, camera_position, fog_color, fog_range);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    glDepthMask(GL_FALSE);
    draw_buffer_range(translucent_program_, translucent_uniforms_, translucent_vbo_, 0,
                      translucent_count_, mvp, section_origin, camera_position, fog_color, fog_range);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(0);
}

void Gles2TerrainRenderer::abandon_context() noexcept {
    solid_vbo_ = 0;
    translucent_vbo_ = 0;
    entity_vbo_ = 0;
    entity_vbo_capacity_bytes_ = 0;
    atlas_texture_ = 0;
    lightmap_texture_ = 0;
    crumbling_framebuffer_ = 0;
    crumbling_stage_texture_ = 0;
    crumbling_stage_texture_ready_ = false;
    crumbling_atlas_texture_ = 0;
    crumbling_atlas_width_ = crumbling_atlas_height_ = 0;
    crumbling_sprite_width_ = crumbling_sprite_height_ = 0;
    crumbling_stage_count_ = 0;
    std::fill(std::begin(crumbling_stage_origin_x_), std::end(crumbling_stage_origin_x_), 0);
    std::fill(std::begin(crumbling_stage_origin_y_), std::end(crumbling_stage_origin_y_), 0);
    opaque_program_ = 0;
    solid_program_ = 0;
    translucent_program_ = 0;
    water_mask_program_ = 0;
    entity_shadow_program_ = 0;
    energy_swirl_program_ = 0;
    opaque_uniforms_ = {};
    solid_uniforms_ = {};
    translucent_uniforms_ = {};
    water_mask_uniforms_ = {};
    entity_shadow_uniforms_ = {};
    energy_swirl_uniforms_ = {};
    dynamic_lights_ = {};
    dynamic_light_count_ = 0;
    dynamic_lights_revision_ = 1;
    colored_light_position_radius_ = {};
    colored_light_color_intensity_ = {};
    colored_light_count_ = 0;
    colored_lights_revision_ = 1;
    solid_count_ = 0;
    translucent_count_ = 0;
    sections_.clear();
    lods_.clear();
    resident_bytes_ = 0;
    atlas_width_ = 0;
    atlas_height_ = 0;
    sprite_size_ = 0;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

void Gles2TerrainRenderer::release() {
    if (!owner_thread_set_) return;
    if (!check_owner_thread("release")) return;
    clear_sections();
    clear_lods();
    glActiveTexture(GL_TEXTURE0);
    if (solid_vbo_) glDeleteBuffers(1, &solid_vbo_);
    if (translucent_vbo_) glDeleteBuffers(1, &translucent_vbo_);
    if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);
    if (atlas_texture_) glDeleteTextures(1, &atlas_texture_);
    if (lightmap_texture_) glDeleteTextures(1, &lightmap_texture_);
    if (crumbling_framebuffer_) glDeleteFramebuffers(1, &crumbling_framebuffer_);
    if (crumbling_stage_texture_) glDeleteTextures(1, &crumbling_stage_texture_);
    if (opaque_program_) glDeleteProgram(opaque_program_);
    if (solid_program_) glDeleteProgram(solid_program_);
    if (translucent_program_) glDeleteProgram(translucent_program_);
    if (water_mask_program_) glDeleteProgram(water_mask_program_);
    if (entity_shadow_program_) glDeleteProgram(entity_shadow_program_);
    if (energy_swirl_program_) glDeleteProgram(energy_swirl_program_);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(0);
    solid_vbo_ = translucent_vbo_ = atlas_texture_ = lightmap_texture_ = 0;
    entity_vbo_ = 0;
    entity_vbo_capacity_bytes_ = 0;
    crumbling_framebuffer_ = 0;
    crumbling_stage_texture_ = 0;
    crumbling_stage_texture_ready_ = false;
    crumbling_atlas_texture_ = 0;
    crumbling_atlas_width_ = crumbling_atlas_height_ = 0;
    crumbling_sprite_width_ = crumbling_sprite_height_ = 0;
    crumbling_stage_count_ = 0;
    std::fill(std::begin(crumbling_stage_origin_x_), std::end(crumbling_stage_origin_x_), 0);
    std::fill(std::begin(crumbling_stage_origin_y_), std::end(crumbling_stage_origin_y_), 0);
    opaque_program_ = solid_program_ = translucent_program_ = water_mask_program_ = entity_shadow_program_ = energy_swirl_program_ = 0;
    opaque_uniforms_ = {};
    solid_uniforms_ = {};
    translucent_uniforms_ = {};
    water_mask_uniforms_ = {};
    entity_shadow_uniforms_ = {};
    energy_swirl_uniforms_ = {};
    dynamic_lights_ = {};
    dynamic_light_count_ = 0;
    dynamic_lights_revision_ = 1;
    colored_light_position_radius_ = {};
    colored_light_color_intensity_ = {};
    colored_light_count_ = 0;
    colored_lights_revision_ = 1;
    solid_count_ = translucent_count_ = 0;
    atlas_width_ = atlas_height_ = sprite_size_ = 0;
}

}  // namespace pavo
