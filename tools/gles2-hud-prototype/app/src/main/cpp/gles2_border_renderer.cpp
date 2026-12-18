#include "gles2_border_renderer.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <limits>

namespace pavo {
namespace {
const char* kBorderVertexShader = R"GLSL(#version 100
precision highp float;
attribute vec3 a_position;
attribute vec2 a_uv;
uniform mat4 u_mvp;
uniform vec3 u_model_offset;
uniform float u_texture_offset;
varying highp vec2 v_uv;
void main() {
    vec4 clip = u_mvp * vec4(a_position + u_model_offset, 1.0);
    clip.z = 2.0 * clip.z - clip.w;
    gl_Position = clip;
    v_uv = a_uv + vec2(u_texture_offset);
}
)GLSL";
const char* kBorderFragmentShader = R"GLSL(#version 100
precision highp float;
uniform sampler2D u_forcefield;
uniform vec4 u_color;
varying highp vec2 v_uv;
void main() {
    vec4 texel = texture2D(u_forcefield, v_uv);
    if (texel.a == 0.0) discard;
    gl_FragColor = texel * u_color;
}
)GLSL";

void clear_gl_errors() {
    for (int i = 0; i < 16 && glGetError() != GL_NO_ERROR; ++i) {}
}

GLuint compile_shader(GLenum type, const char* source, char* error, std::size_t size) {
    clear_gl_errors();
    const GLuint shader = glCreateShader(type);
    if (!shader || glGetError() != GL_NO_ERROR) {
        std::snprintf(error, size, "Border glCreateShader failed");
        if (shader) glDeleteShader(shader);
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE || glGetError() != GL_NO_ERROR) {
        GLsizei written = 0;
        glGetShaderInfoLog(shader, static_cast<GLsizei>(size), &written, error);
        if (written <= 0) std::snprintf(error, size, "Border shader compilation failed");
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

bool power_of_two(std::uint32_t value) { return value && (value & (value - 1u)) == 0u; }

class BorderDrawState {
public:
    BorderDrawState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &element_buffer_);
        glGetIntegerv(GL_UNPACK_ALIGNMENT, &unpack_alignment_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetFloatv(GL_DEPTH_RANGE, depth_range_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &polygon_factor_);
        glGetFloatv(GL_POLYGON_OFFSET_UNITS, &polygon_units_);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        polygon_enabled_ = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
        alpha_to_coverage_enabled_ = glIsEnabled(GL_SAMPLE_ALPHA_TO_COVERAGE);
        sample_coverage_enabled_ = glIsEnabled(GL_SAMPLE_COVERAGE);
        for (GLuint i = 0; i < 2; ++i) {
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &enabled_[i]);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_SIZE, &size_[i]);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_TYPE, &type_[i]);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &normalized_[i]);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &stride_[i]);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &buffer_[i]);
            glGetVertexAttribPointerv(i, GL_VERTEX_ATTRIB_ARRAY_POINTER, &pointer_[i]);
        }
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }
    ~BorderDrawState() {
        for (GLuint i = 0; i < 2; ++i) {
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(buffer_[i]));
            glVertexAttribPointer(i, size_[i], static_cast<GLenum>(type_[i]),
                static_cast<GLboolean>(normalized_[i]), stride_[i], pointer_[i]);
            if (enabled_[i]) glEnableVertexAttribArray(i); else glDisableVertexAttribArray(i);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(element_buffer_));
        glPixelStorei(GL_UNPACK_ALIGNMENT, unpack_alignment_);
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture_));
        glActiveTexture(static_cast<GLenum>(active_texture_));
        glDepthFunc(static_cast<GLenum>(depth_func_)); glDepthMask(depth_mask_);
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glDepthRangef(depth_range_[0], depth_range_[1]);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_), static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_), static_cast<GLenum>(blend_dst_rgb_),
            static_cast<GLenum>(blend_src_alpha_), static_cast<GLenum>(blend_dst_alpha_));
        glPolygonOffset(polygon_factor_, polygon_units_);
        restore(GL_DEPTH_TEST, depth_enabled_); restore(GL_BLEND, blend_enabled_);
        restore(GL_CULL_FACE, cull_enabled_); restore(GL_POLYGON_OFFSET_FILL, polygon_enabled_);
        restore(GL_SCISSOR_TEST, scissor_enabled_); restore(GL_STENCIL_TEST, stencil_enabled_);
        restore(GL_SAMPLE_ALPHA_TO_COVERAGE, alpha_to_coverage_enabled_);
        restore(GL_SAMPLE_COVERAGE, sample_coverage_enabled_);
        glUseProgram(static_cast<GLuint>(program_));
    }
private:
    static void restore(GLenum cap, GLboolean enabled) { if (enabled) glEnable(cap); else glDisable(cap); }
    GLint program_=0, active_texture_=GL_TEXTURE0, texture_=0, array_buffer_=0, element_buffer_=0;
    GLint unpack_alignment_=4;
    GLint depth_func_=GL_LEQUAL, blend_equation_rgb_=GL_FUNC_ADD, blend_equation_alpha_=GL_FUNC_ADD;
    GLint blend_src_rgb_=GL_ONE, blend_dst_rgb_=GL_ZERO, blend_src_alpha_=GL_ONE, blend_dst_alpha_=GL_ZERO;
    GLfloat depth_range_[2]={0.0f,1.0f};
    GLint enabled_[2]{}, size_[2]{4,4}, type_[2]{GL_FLOAT,GL_FLOAT}, normalized_[2]{}, stride_[2]{}, buffer_[2]{};
    void* pointer_[2]{};
    GLfloat polygon_factor_=0.0f, polygon_units_=0.0f;
    GLboolean depth_mask_=GL_TRUE, color_mask_[4]{GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE};
    GLboolean depth_enabled_=GL_FALSE, blend_enabled_=GL_FALSE, cull_enabled_=GL_FALSE;
    GLboolean polygon_enabled_=GL_FALSE, scissor_enabled_=GL_FALSE, stencil_enabled_=GL_FALSE;
    GLboolean alpha_to_coverage_enabled_=GL_FALSE;
    GLboolean sample_coverage_enabled_=GL_FALSE;
};
} // namespace

Gles2BorderRenderer::~Gles2BorderRenderer() { release(); }

bool Gles2BorderRenderer::bind_or_check_owner_thread(const char* operation) {
    const auto current = std::this_thread::get_id();
    if (!owner_thread_set_) { owner_thread_ = current; owner_thread_set_ = true; return true; }
    if (owner_thread_ == current) return true;
    std::snprintf(error_, sizeof(error_), "%s must run on the EGL context owner thread", operation);
    return false;
}
bool Gles2BorderRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_) { std::snprintf(error_, sizeof(error_), "%s requires border initialization", operation); return false; }
    return bind_or_check_owner_thread(operation);
}

bool Gles2BorderRenderer::create_program() {
    GLuint vertex = compile_shader(GL_VERTEX_SHADER, kBorderVertexShader, error_, sizeof(error_));
    if (!vertex) return false;
    GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, kBorderFragmentShader, error_, sizeof(error_));
    if (!fragment) { glDeleteShader(vertex); return false; }
    GLuint program = glCreateProgram();
    if (!program) { std::snprintf(error_, sizeof(error_), "Border glCreateProgram failed"); glDeleteShader(vertex); glDeleteShader(fragment); return false; }
    glAttachShader(program, vertex); glAttachShader(program, fragment);
    glBindAttribLocation(program, 0, "a_position"); glBindAttribLocation(program, 1, "a_uv");
    glLinkProgram(program);
    GLint linked = GL_FALSE; glGetProgramiv(program, GL_LINK_STATUS, &linked);
    glDeleteShader(vertex); glDeleteShader(fragment);
    if (linked != GL_TRUE || glGetError() != GL_NO_ERROR) {
        GLsizei written = 0; glGetProgramInfoLog(program, sizeof(error_), &written, error_);
        if (written <= 0) std::snprintf(error_, sizeof(error_), "Border program link failed");
        glDeleteProgram(program); return false;
    }
    program_ = program;
    mvp_ = glGetUniformLocation(program_, "u_mvp");
    color_ = glGetUniformLocation(program_, "u_color");
    offset_ = glGetUniformLocation(program_, "u_model_offset");
    texture_offset_ = glGetUniformLocation(program_, "u_texture_offset");
    sampler_ = glGetUniformLocation(program_, "u_forcefield");
    if (mvp_ < 0 || color_ < 0 || offset_ < 0 || texture_offset_ < 0 || sampler_ < 0) {
        std::snprintf(error_, sizeof(error_), "Border shader is missing a required uniform");
        glDeleteProgram(program_); program_ = 0; return false;
    }
    return true;
}

bool Gles2BorderRenderer::initialize(const std::uint8_t* mip_chain, std::size_t mip_bytes,
                                     std::uint32_t width, std::uint32_t height,
                                     std::uint32_t levels) {
    if (!bind_or_check_owner_thread("Border initialize")) return false;
    if (program_ || vertex_buffer_ || index_buffer_ || forcefield_texture_) {
        release();
        if (!bind_or_check_owner_thread("Border reinitialize")) return false;
    }
    if (!mip_chain || !power_of_two(width) || width != height || width > static_cast<std::uint32_t>(std::numeric_limits<GLsizei>::max())) {
        std::snprintf(error_, sizeof(error_), "Forcefield must be a non-null square power-of-two RGBA mip chain"); return false;
    }
    // Vanilla border UVs span the full depth range (typically ~1000 texture
    // units). Mediump fragment interpolation loses the repeat fraction at
    // that magnitude, so require real fragment highp before compiling.
    GLint highp_range[2] = {0, 0};
    GLint highp_precision = 0;
    clear_gl_errors();
    glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT, highp_range, &highp_precision);
    if (glGetError() != GL_NO_ERROR || highp_precision < 20 || highp_range[1] < 10) {
        std::snprintf(error_, sizeof(error_), "Exact vanilla border UV sampling requires GLES2 fragment highp precision");
        return false;
    }
    std::uint32_t expected_levels = 1u;
    std::uint64_t expected_bytes = static_cast<std::uint64_t>(width) * height * 4u;
    for (std::uint32_t edge = width; edge > 1u; edge >>= 1u) {
        ++expected_levels;
        const auto next = edge >> 1u;
        expected_bytes += static_cast<std::uint64_t>(next) * next * 4u;
    }
    if (levels != expected_levels || expected_bytes != mip_bytes || expected_bytes > 16u * 1024u * 1024u) {
        std::snprintf(error_, sizeof(error_), "Forcefield mip chain has an invalid level count or exceeds the 16 MiB budget"); return false;
    }
    GLint max_size = 0; glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_size);
    if (max_size <= 0 || width > static_cast<std::uint32_t>(max_size)) { std::snprintf(error_, sizeof(error_), "Forcefield texture exceeds GL_MAX_TEXTURE_SIZE"); return false; }
    clear_gl_errors();
    [[maybe_unused]] BorderDrawState state;
    if (!create_program()) return false;
    const GLushort indices[24] = {
        0,1,2,0,2,3, 4,5,6,4,6,7, 8,9,10,8,10,11, 12,13,14,12,14,15
    };
    clear_gl_errors();
    glGenBuffers(1, &vertex_buffer_); glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    glBufferData(GL_ARRAY_BUFFER, 16 * 5 * sizeof(float), nullptr, GL_DYNAMIC_DRAW);
    glGenBuffers(1, &index_buffer_); glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER, sizeof(indices), indices, GL_STATIC_DRAW);
    glActiveTexture(GL_TEXTURE0);
    glGenTextures(1, &forcefield_texture_); glBindTexture(GL_TEXTURE_2D, forcefield_texture_);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    const std::uint8_t* level_pixels = mip_chain;
    std::uint32_t edge = width;
    for (std::uint32_t level = 0; level < levels; ++level) {
        glTexImage2D(GL_TEXTURE_2D, static_cast<GLint>(level), GL_RGBA,
            static_cast<GLsizei>(edge), static_cast<GLsizei>(edge), 0,
            GL_RGBA, GL_UNSIGNED_BYTE, level_pixels);
        level_pixels += static_cast<std::size_t>(edge) * edge * 4u;
        edge = std::max(1u, edge >> 1u);
    }
    if (glGetError() != GL_NO_ERROR || !vertex_buffer_ || !index_buffer_ || !forcefield_texture_) {
        std::snprintf(error_, sizeof(error_), "Border GL resource creation or forcefield upload failed"); release(); return false;
    }
    resident_vertices_ = false;
    error_[0] = '\0'; return true;
}

bool Gles2BorderRenderer::prepare(const float* vertices, bool rebuilt) {
    if (!check_owner_thread("Border prepare") || !vertex_buffer_ || !vertices) {
        if (!error_[0]) {
            std::snprintf(error_, sizeof(error_), "Border vertex buffer is unavailable");
        }
        return false;
    }
    if (!rebuilt && resident_vertices_) return true;
    resident_vertices_ = false;
    for (std::size_t i = 0; i < 16u * 5u; ++i) {
        if (!std::isfinite(vertices[i])) {
            std::snprintf(error_, sizeof(error_), "Border vertex contains a non-finite component");
            return false;
        }
    }
    GLint previous_array_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    clear_gl_errors(); glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    glBufferSubData(GL_ARRAY_BUFFER, 0, 16 * 5 * sizeof(float), vertices);
    const GLenum error = glGetError();
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    if (error != GL_NO_ERROR) { std::snprintf(error_, sizeof(error_), "Border vertex upload failed: 0x%x", error); return false; }
    resident_vertices_ = true; return true;
}

bool Gles2BorderRenderer::draw(const float* mvp, const Gles2BorderTransforms& transforms,
                               const std::uint32_t* sides, std::size_t side_count) {
    if (!check_owner_thread("Border draw") || !program_ || !forcefield_texture_ || !resident_vertices_ || !mvp || (side_count && !sides) || side_count > 4) {
        if (!error_[0]) {
            std::snprintf(error_, sizeof(error_), "Border draw resources or side list are invalid");
        }
        return false;
    }
    for (std::size_t i=0;i<side_count;++i) {
        if (sides[i] >= 4) { std::snprintf(error_, sizeof(error_), "Border side index is outside 0..3"); return false; }
        for (std::size_t j=0;j<i;++j) if (sides[i] == sides[j]) { std::snprintf(error_, sizeof(error_), "Border side list contains duplicates"); return false; }
    }
    for (std::size_t i = 0; i < 16; ++i) {
        if (!std::isfinite(mvp[i])) { std::snprintf(error_, sizeof(error_), "Border MVP contains a non-finite component"); return false; }
    }
    for (float value : transforms.color) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Border color contains a non-finite component"); return false; }
    for (float value : transforms.model_offset) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Border model offset contains a non-finite component"); return false; }
    if (!std::isfinite(transforms.texture_offset)) { std::snprintf(error_, sizeof(error_), "Border texture offset is non-finite"); return false; }
    if (side_count == 0) { error_[0] = '\0'; return true; }
    clear_gl_errors();
    [[maybe_unused]] BorderDrawState state;
    glUseProgram(program_); glUniformMatrix4fv(mvp_, 1, GL_FALSE, mvp);
    glUniform4fv(color_, 1, transforms.color); glUniform3fv(offset_, 1, transforms.model_offset);
    glUniform1f(texture_offset_, transforms.texture_offset); glUniform1i(sampler_, 0);
    glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, forcefield_texture_);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_); glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
    glEnableVertexAttribArray(0); glEnableVertexAttribArray(1);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 5 * sizeof(float), nullptr);
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 5 * sizeof(float), reinterpret_cast<const void*>(3 * sizeof(float)));
    glEnable(GL_DEPTH_TEST); glDepthFunc(GL_GEQUAL); glDepthMask(GL_TRUE);
    glDepthRangef(0.0f, 1.0f);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDisable(GL_CULL_FACE); glEnable(GL_BLEND);
    glDisable(GL_SCISSOR_TEST); glDisable(GL_STENCIL_TEST);
    glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE); glDisable(GL_SAMPLE_COVERAGE);
    glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ZERO);
    glEnable(GL_POLYGON_OFFSET_FILL); glPolygonOffset(3.0f, 3.0f);
    for (std::size_t i=0;i<side_count;++i) {
        const std::uintptr_t byte_offset = static_cast<std::uintptr_t>(sides[i]) * 6u * sizeof(GLushort);
        glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, reinterpret_cast<const void*>(byte_offset));
    }
    if (glGetError() != GL_NO_ERROR) { std::snprintf(error_, sizeof(error_), "Border draw failed with a GLES2 error"); return false; }
    error_[0] = '\0'; return true;
}

void Gles2BorderRenderer::release() {
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (index_buffer_) glDeleteBuffers(1, &index_buffer_);
    if (forcefield_texture_) glDeleteTextures(1, &forcefield_texture_);
    if (program_) glDeleteProgram(program_);
    vertex_buffer_=index_buffer_=forcefield_texture_=program_=0;
    mvp_=color_=offset_=texture_offset_=sampler_=-1;
    resident_vertices_=false; owner_thread_set_=false;
}
void Gles2BorderRenderer::abandon_context() noexcept {
    program_=vertex_buffer_=index_buffer_=forcefield_texture_=0;
    mvp_=color_=offset_=texture_offset_=sampler_=-1;
    resident_vertices_=false; owner_thread_set_=false;
}

} // namespace pavo
