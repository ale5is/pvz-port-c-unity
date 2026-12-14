#include "gles2-stars-renderer.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>

namespace pavo {
namespace {

constexpr char kVertexShader[] = R"GLSL(#version 100
attribute vec3 a_position;
uniform mat4 u_clip_from_sky;
void main() {
    gl_Position = u_clip_from_sky * vec4(a_position, 1.0);
}
)GLSL";

constexpr char kFragmentShader[] = R"GLSL(#version 100
precision mediump float;
uniform vec4 u_color;
void main() {
    gl_FragColor = u_color;
}
)GLSL";

void clear_gl_errors() {
    while (glGetError() != GL_NO_ERROR) {}
}

GLuint compile_shader(GLenum type, const char* source, char* error, std::size_t error_size) {
    const GLuint shader = glCreateShader(type);
    if (!shader) {
        std::snprintf(error, error_size, "Could not allocate GLES2 stars shader");
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE) {
        GLchar log[192]{};
        GLsizei length = 0;
        glGetShaderInfoLog(shader, sizeof(log), &length, log);
        std::snprintf(error, error_size, "GLES2 stars shader compile failed: %.*s", int(length), log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

class StarsDrawState {
public:
    StarsDrawState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &attribute_buffer_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_SIZE, &attribute_size_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_TYPE, &attribute_type_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &attribute_normalized_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &attribute_stride_);
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &attribute_enabled_);
        glGetVertexAttribPointerv(0, GL_VERTEX_ATTRIB_ARRAY_POINTER, &attribute_pointer_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
    }

    ~StarsDrawState() {
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(attribute_buffer_));
        glVertexAttribPointer(0, attribute_size_, static_cast<GLenum>(attribute_type_),
                              static_cast<GLboolean>(attribute_normalized_), attribute_stride_,
                              attribute_pointer_);
        if (attribute_enabled_) glEnableVertexAttribArray(0); else glDisableVertexAttribArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glDepthFunc(static_cast<GLenum>(depth_func_));
        glDepthMask(depth_mask_);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_),
                                static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_), static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_), static_cast<GLenum>(blend_dst_alpha_));
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        restore(GL_DEPTH_TEST, depth_enabled_);
        restore(GL_BLEND, blend_enabled_);
        restore(GL_CULL_FACE, cull_enabled_);
        restore(GL_SCISSOR_TEST, scissor_enabled_);
        restore(GL_STENCIL_TEST, stencil_enabled_);
        glUseProgram(static_cast<GLuint>(program_));
    }

    StarsDrawState(const StarsDrawState&) = delete;
    StarsDrawState& operator=(const StarsDrawState&) = delete;

private:
    static void restore(GLenum capability, GLboolean enabled) {
        if (enabled) glEnable(capability); else glDisable(capability);
    }

    GLint program_ = 0;
    GLint array_buffer_ = 0;
    GLint attribute_buffer_ = 0;
    GLint attribute_size_ = 4;
    GLint attribute_type_ = GL_FLOAT;
    GLint attribute_normalized_ = GL_FALSE;
    GLint attribute_stride_ = 0;
    GLint attribute_enabled_ = GL_FALSE;
    void* attribute_pointer_ = nullptr;
    GLint depth_func_ = GL_LESS;
    GLint blend_equation_rgb_ = GL_FUNC_ADD;
    GLint blend_equation_alpha_ = GL_FUNC_ADD;
    GLint blend_src_rgb_ = GL_ONE;
    GLint blend_dst_rgb_ = GL_ZERO;
    GLint blend_src_alpha_ = GL_ONE;
    GLint blend_dst_alpha_ = GL_ZERO;
    GLboolean depth_mask_ = GL_TRUE;
    GLboolean depth_enabled_ = GL_FALSE;
    GLboolean blend_enabled_ = GL_FALSE;
    GLboolean cull_enabled_ = GL_FALSE;
    GLboolean scissor_enabled_ = GL_FALSE;
    GLboolean stencil_enabled_ = GL_FALSE;
    GLboolean color_mask_[4]{GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
};

} // namespace

Gles2StarsRenderer::~Gles2StarsRenderer() { release(); }

bool Gles2StarsRenderer::bind_or_check_owner_thread(const char* operation) {
    const auto current = std::this_thread::get_id();
    if (!owner_thread_set_) {
        owner_thread_ = current;
        owner_thread_set_ = true;
        return true;
    }
    if (owner_thread_ == current) return true;
    std::snprintf(error_, sizeof(error_), "%s must run on the EGL context owner thread", operation);
    return false;
}

bool Gles2StarsRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_) {
        std::snprintf(error_, sizeof(error_), "%s requires stars preparation on the EGL owner thread", operation);
        return false;
    }
    return bind_or_check_owner_thread(operation);
}

bool Gles2StarsRenderer::create_program() {
    if (program_) return true;
    clear_gl_errors();
    const GLuint vertex = compile_shader(GL_VERTEX_SHADER, kVertexShader, error_, sizeof(error_));
    if (!vertex) return false;
    const GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, kFragmentShader, error_, sizeof(error_));
    if (!fragment) {
        glDeleteShader(vertex);
        return false;
    }
    const GLuint program = glCreateProgram();
    if (!program) {
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        std::snprintf(error_, sizeof(error_), "Could not allocate GLES2 stars program");
        return false;
    }
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glBindAttribLocation(program, 0, "a_position");
    glLinkProgram(program);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (linked != GL_TRUE) {
        GLchar log[192]{};
        GLsizei length = 0;
        glGetProgramInfoLog(program, sizeof(log), &length, log);
        std::snprintf(error_, sizeof(error_), "GLES2 stars program link failed: %.*s", int(length), log);
        glDeleteProgram(program);
        return false;
    }
    const GLint matrix = glGetUniformLocation(program, "u_clip_from_sky");
    const GLint color = glGetUniformLocation(program, "u_color");
    if (matrix < 0 || color < 0 || glGetError() != GL_NO_ERROR) {
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "GLES2 stars program is missing a required uniform");
        return false;
    }
    program_ = program;
    clip_from_sky_ = matrix;
    color_ = color;
    return true;
}

bool Gles2StarsRenderer::prepare(const float* xyz, std::size_t vertex_count) {
    if (!bind_or_check_owner_thread("prepare stars")) return false;
    error_[0] = '\0';
    if (!xyz || vertex_count < 6 || vertex_count % 3 != 0 || vertex_count > 9000 ||
        vertex_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        vertex_count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) / (3 * sizeof(float))) {
        std::snprintf(error_, sizeof(error_), "Invalid GLES2 star triangle count or payload");
        return false;
    }
    for (std::size_t i = 0; i < vertex_count; ++i) {
        const float x = xyz[i * 3];
        const float y = xyz[i * 3 + 1];
        const float z = xyz[i * 3 + 2];
        const float radius = std::sqrt(x * x + y * y + z * z);
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) ||
            !std::isfinite(radius) || radius < 99.9f || radius > 100.1f) {
            std::snprintf(error_, sizeof(error_), "GLES2 star vertex is non-finite or outside the radius-100 sky sphere");
            return false;
        }
    }
    if (vertex_buffer_ && vertex_count_ == static_cast<GLsizei>(vertex_count)) return true;
    if (!create_program()) return false;

    GLint previous_array_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    clear_gl_errors();
    GLuint replacement = 0;
    glGenBuffers(1, &replacement);
    if (!replacement || glGetError() != GL_NO_ERROR) {
        if (replacement) glDeleteBuffers(1, &replacement);
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
        std::snprintf(error_, sizeof(error_), "GLES2 stars VBO allocation failed");
        return false;
    }
    glBindBuffer(GL_ARRAY_BUFFER, replacement);
    glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(vertex_count * 3 * sizeof(float)), xyz, GL_STATIC_DRAW);
    const GLenum code = glGetError();
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    if (code != GL_NO_ERROR) {
        glDeleteBuffers(1, &replacement);
        std::snprintf(error_, sizeof(error_), "GLES2 stars VBO upload failed: 0x%x", code);
        return false;
    }
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    vertex_buffer_ = replacement;
    vertex_count_ = static_cast<GLsizei>(vertex_count);
    error_[0] = '\0';
    return true;
}

bool Gles2StarsRenderer::draw(const float clip_from_sky[16], float brightness) {
    if (!check_owner_thread("draw stars")) return false;
    if (!program_ || !vertex_buffer_ || vertex_count_ <= 0 || !clip_from_sky || !std::isfinite(brightness)) {
        std::snprintf(error_, sizeof(error_), "GLES2 stars draw requires a prepared mesh and finite frame uniforms");
        return false;
    }
    for (int i = 0; i < 16; ++i) {
        if (!std::isfinite(clip_from_sky[i])) {
            std::snprintf(error_, sizeof(error_), "GLES2 stars matrix contains a non-finite value");
            return false;
        }
    }
    const float b = std::clamp(brightness, 0.0f, 1.0f);
    clear_gl_errors();
    {
        StarsDrawState state;
        glEnable(GL_DEPTH_TEST);
        glDepthFunc(GL_ALWAYS);
        glDepthMask(GL_FALSE);
        glDisable(GL_CULL_FACE);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_STENCIL_TEST);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glEnable(GL_BLEND);
        glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
        // Match WGPU STARS: (SRC_ALPHA, ONE) for RGB and OVER for alpha.
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(program_);
        glUniformMatrix4fv(clip_from_sky_, 1, GL_FALSE, clip_from_sky);
        glUniform4f(color_, b, b, b, b);
        glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
        glEnableVertexAttribArray(0);
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 3 * sizeof(float), nullptr);
        glDrawArrays(GL_TRIANGLES, 0, vertex_count_);
    }
    const GLenum code = glGetError();
    if (code != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 stars draw failed: 0x%x", code);
        return false;
    }
    error_[0] = '\0';
    return true;
}

void Gles2StarsRenderer::abandon_context() noexcept {
    program_ = 0;
    vertex_buffer_ = 0;
    vertex_count_ = 0;
    clip_from_sky_ = color_ = -1;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

void Gles2StarsRenderer::release() {
    if (!owner_thread_set_ || !check_owner_thread("release stars")) return;
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (program_) glDeleteProgram(program_);
    vertex_buffer_ = program_ = 0;
    vertex_count_ = 0;
    clip_from_sky_ = color_ = -1;
    error_[0] = '\0';
}

} // namespace pavo
