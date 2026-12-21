#include "gles2_entity_outline_renderer.h"

#include <algorithm>
#include <array>
#include <cstdio>
#include <limits>
#include <new>
#include <vector>

namespace pavo {
namespace {

constexpr GLuint kPositionAttribute = 0u;
constexpr GLuint kUvAttribute = 1u;
constexpr GLuint kColorAttribute = 2u;

const char* kSilhouetteVertexShader = R"GLSL(#version 100
precision highp float;
attribute vec3 a_position;
attribute vec2 a_uv;
attribute vec4 a_color;
uniform mat4 u_mvp;
varying mediump vec2 v_uv;
varying mediump vec3 v_color;
void main() {
    vec4 clip = u_mvp * vec4(a_position, 1.0);
    // Horizon's WGPU projection is [0,1] in Z; GLES2 clips in [-1,1].
    clip.z = 2.0 * clip.z - clip.w;
    gl_Position = clip;
    v_uv = a_uv;
    v_color = a_color.rgb;
}
)GLSL";

const char* kSilhouetteFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_atlas;
varying mediump vec2 v_uv;
varying mediump vec3 v_color;
void main() {
    // Horizon entity.wgsl::fs_outline / rendertype_outline.fsh.
    if (texture2D(u_atlas, v_uv).a == 0.0) discard;
    gl_FragColor = vec4(v_color, 1.0);
}
)GLSL";

const char* kFullscreenVertexShader = R"GLSL(#version 100
precision highp float;
attribute vec2 a_position;
varying mediump vec2 v_uv;
void main() {
    gl_Position = vec4(a_position, 0.0, 1.0);
    v_uv = a_position * 0.5 + 0.5;
}
)GLSL";

const char* kSobelFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_source;
uniform vec2 u_texel;
varying mediump vec2 v_uv;
void main() {
    vec4 center = texture2D(u_source, v_uv);
    vec4 left = texture2D(u_source, v_uv - vec2(u_texel.x, 0.0));
    vec4 right = texture2D(u_source, v_uv + vec2(u_texel.x, 0.0));
    vec4 up = texture2D(u_source, v_uv + vec2(0.0, u_texel.y));
    vec4 down = texture2D(u_source, v_uv - vec2(0.0, u_texel.y));
    float edge = clamp(abs(center.a - left.a) + abs(center.a - right.a)
                     + abs(center.a - up.a) + abs(center.a - down.a), 0.0, 1.0);
    vec3 color = center.rgb * center.a + left.rgb * left.a + right.rgb * right.a
               + up.rgb * up.a + down.rgb * down.a;
    gl_FragColor = vec4(color * 0.2, edge);
}
)GLSL";

const char* kBlurXFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_source;
uniform vec2 u_texel;
varying mediump vec2 v_uv;
void main() {
    vec4 blurred = texture2D(u_source, v_uv + u_texel * -1.5)
                 + texture2D(u_source, v_uv + u_texel * 0.5)
                 + texture2D(u_source, v_uv + u_texel * 2.0) * 0.5;
    gl_FragColor = vec4(blurred.rgb / 2.5, blurred.a);
}
)GLSL";

const char* kBlurYFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_source;
uniform vec2 u_texel;
varying mediump vec2 v_uv;
void main() {
    vec4 blurred = texture2D(u_source, v_uv + u_texel * -1.5)
                 + texture2D(u_source, v_uv + u_texel * 0.5)
                 + texture2D(u_source, v_uv + u_texel * 2.0) * 0.5;
    gl_FragColor = vec4(blurred.rgb / 2.5, blurred.a);
}
)GLSL";

const char* kBlitFragmentShader = R"GLSL(#version 100
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform sampler2D u_source;
varying mediump vec2 v_uv;
void main() { gl_FragColor = texture2D(u_source, v_uv); }
)GLSL";

void clear_gl_errors() {
    for (int index = 0; index < 16; ++index) {
        if (glGetError() == GL_NO_ERROR) break;
    }
}

GLuint compile_shader(GLenum type, const char* source, char* error, std::size_t error_size) {
    GLuint shader = glCreateShader(type);
    if (!shader) {
        std::snprintf(error, error_size, "glCreateShader(0x%x) failed (GL 0x%x)",
                      type, glGetError());
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE) {
        GLint length = 0;
        glGetShaderiv(shader, GL_INFO_LOG_LENGTH, &length);
        std::array<char, 384> log{};
        GLsizei written = 0;
        if (length > 1) glGetShaderInfoLog(shader, static_cast<GLsizei>(log.size()), &written, log.data());
        std::snprintf(error, error_size, "GLSL ES 1.00 shader compile failed: %.360s", log.data());
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

GLuint link_program(const char* vertex_source, const char* fragment_source,
                    bool silhouette, char* error, std::size_t error_size) {
    GLuint vertex = compile_shader(GL_VERTEX_SHADER, vertex_source, error, error_size);
    if (!vertex) return 0;
    GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, fragment_source, error, error_size);
    if (!fragment) {
        glDeleteShader(vertex);
        return 0;
    }
    GLuint program = glCreateProgram();
    if (!program) {
        std::snprintf(error, error_size, "glCreateProgram failed (GL 0x%x)", glGetError());
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        return 0;
    }
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    if (silhouette) {
        glBindAttribLocation(program, kPositionAttribute, "a_position");
        glBindAttribLocation(program, kUvAttribute, "a_uv");
        glBindAttribLocation(program, kColorAttribute, "a_color");
    } else {
        glBindAttribLocation(program, 0u, "a_position");
    }
    glLinkProgram(program);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (linked != GL_TRUE) {
        GLint length = 0;
        glGetProgramiv(program, GL_INFO_LOG_LENGTH, &length);
        std::array<char, 384> log{};
        GLsizei written = 0;
        if (length > 1) glGetProgramInfoLog(program, static_cast<GLsizei>(log.size()), &written, log.data());
        std::snprintf(error, error_size, "GLES2 outline program link failed: %.360s", log.data());
        glDeleteProgram(program);
        return 0;
    }
    return program;
}

struct AttributeState {
    GLint enabled = GL_FALSE;
    GLint size = 4;
    GLint type = GL_FLOAT;
    GLint normalized = GL_FALSE;
    GLint stride = 0;
    GLint buffer = 0;
    void* pointer = nullptr;
};

// Captures every piece of GLES2 state this pass changes, including the three
// vertex attributes and both buffer bindings. No extension state is required.
class OutlineGlState {
public:
    OutlineGlState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &framebuffer_);
        glGetIntegerv(GL_VIEWPORT, viewport_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &element_buffer_);
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture0_);
        glActiveTexture(static_cast<GLenum>(active_texture_));
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetFloatv(GL_COLOR_CLEAR_VALUE, clear_color_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode_);
        glGetIntegerv(GL_FRONT_FACE, &front_face_);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
        dither_enabled_ = glIsEnabled(GL_DITHER);
        for (GLuint index = 0; index < attributes_.size(); ++index) {
            auto& state = attributes_[index];
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &state.enabled);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_SIZE, &state.size);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_TYPE, &state.type);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &state.normalized);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &state.stride);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &state.buffer);
            glGetVertexAttribPointerv(index, GL_VERTEX_ATTRIB_ARRAY_POINTER, &state.pointer);
        }
    }

    ~OutlineGlState() {
        glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(framebuffer_));
        glViewport(viewport_[0], viewport_[1], viewport_[2], viewport_[3]);
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(element_buffer_));
        for (GLuint index = 0; index < attributes_.size(); ++index) {
            const auto& state = attributes_[index];
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(state.buffer));
            glVertexAttribPointer(index, state.size, static_cast<GLenum>(state.type),
                                  static_cast<GLboolean>(state.normalized), state.stride,
                                  state.pointer);
            if (state.enabled) glEnableVertexAttribArray(index);
            else glDisableVertexAttribArray(index);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture0_));
        glActiveTexture(static_cast<GLenum>(active_texture_));
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glDepthMask(depth_mask_);
        glClearColor(clear_color_[0], clear_color_[1], clear_color_[2], clear_color_[3]);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_),
                                static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_), static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_), static_cast<GLenum>(blend_dst_alpha_));
        glCullFace(static_cast<GLenum>(cull_mode_));
        glFrontFace(static_cast<GLenum>(front_face_));
        restore(GL_DEPTH_TEST, depth_enabled_);
        restore(GL_BLEND, blend_enabled_);
        restore(GL_CULL_FACE, cull_enabled_);
        restore(GL_SCISSOR_TEST, scissor_enabled_);
        restore(GL_STENCIL_TEST, stencil_enabled_);
        restore(GL_DITHER, dither_enabled_);
        glUseProgram(static_cast<GLuint>(program_));
    }

    GLint framebuffer() const noexcept { return framebuffer_; }
    const GLint* viewport() const noexcept { return viewport_; }

    OutlineGlState(const OutlineGlState&) = delete;
    OutlineGlState& operator=(const OutlineGlState&) = delete;

private:
    static void restore(GLenum capability, GLboolean enabled) {
        if (enabled) glEnable(capability);
        else glDisable(capability);
    }
    GLint program_ = 0;
    GLint framebuffer_ = 0;
    GLint viewport_[4] = {0, 0, 0, 0};
    GLint array_buffer_ = 0;
    GLint element_buffer_ = 0;
    GLint active_texture_ = GL_TEXTURE0;
    GLint texture0_ = 0;
    GLint blend_equation_rgb_ = GL_FUNC_ADD;
    GLint blend_equation_alpha_ = GL_FUNC_ADD;
    GLint blend_src_rgb_ = GL_ONE;
    GLint blend_dst_rgb_ = GL_ZERO;
    GLint blend_src_alpha_ = GL_ONE;
    GLint blend_dst_alpha_ = GL_ZERO;
    GLint cull_mode_ = GL_BACK;
    GLint front_face_ = GL_CCW;
    GLboolean color_mask_[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    GLboolean depth_mask_ = GL_TRUE;
    GLfloat clear_color_[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    GLboolean depth_enabled_ = GL_FALSE;
    GLboolean blend_enabled_ = GL_FALSE;
    GLboolean cull_enabled_ = GL_FALSE;
    GLboolean scissor_enabled_ = GL_FALSE;
    GLboolean stencil_enabled_ = GL_FALSE;
    GLboolean dither_enabled_ = GL_FALSE;
    std::array<AttributeState, 3> attributes_{};
};

bool attach_target(GLuint framebuffer, GLuint texture, char* error, std::size_t error_size) {
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    const GLenum gl_error = glGetError();
    if (gl_error != GL_NO_ERROR || status != GL_FRAMEBUFFER_COMPLETE) {
        std::snprintf(error, error_size,
                      "Entity-outline RGBA8 framebuffer incomplete (status 0x%x, GL 0x%x)",
                      status, gl_error);
        return false;
    }
    return true;
}

void configure_target_filter(GLuint texture, GLint filter) {
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter);
}

}  // namespace

Gles2EntityOutlineRenderer::~Gles2EntityOutlineRenderer() {
    if (!owner_thread_set_) return;
    if (std::this_thread::get_id() == owner_thread_) release();
    else abandon_context();
}

void Gles2EntityOutlineRenderer::set_error(const char* message) {
    std::snprintf(error_, sizeof(error_), "%s", message ? message : "Unknown entity-outline error");
}

bool Gles2EntityOutlineRenderer::check_gl(const char* operation) {
    const GLenum error = glGetError();
    if (error == GL_NO_ERROR) return true;
    std::snprintf(error_, sizeof(error_), "%s failed with GLES2 error 0x%x", operation, error);
    return false;
}

bool Gles2EntityOutlineRenderer::bind_or_check_owner_thread(const char* operation) {
    if (!owner_thread_set_) {
        owner_thread_ = std::this_thread::get_id();
        owner_thread_set_ = true;
        return true;
    }
    return check_owner_thread(operation);
}

bool Gles2EntityOutlineRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_ || std::this_thread::get_id() != owner_thread_) {
        std::snprintf(error_, sizeof(error_),
                      "Entity-outline %s must run on the EGL context owner thread", operation);
        return false;
    }
    return true;
}

bool Gles2EntityOutlineRenderer::create_programs() {
    silhouette_program_ = link_program(kSilhouetteVertexShader, kSilhouetteFragmentShader,
                                       true, error_, sizeof(error_));
    if (!silhouette_program_) return false;
    sobel_program_ = link_program(kFullscreenVertexShader, kSobelFragmentShader,
                                  false, error_, sizeof(error_));
    if (!sobel_program_) return false;
    blur_x_program_ = link_program(kFullscreenVertexShader, kBlurXFragmentShader,
                                   false, error_, sizeof(error_));
    if (!blur_x_program_) return false;
    blur_y_program_ = link_program(kFullscreenVertexShader, kBlurYFragmentShader,
                                   false, error_, sizeof(error_));
    if (!blur_y_program_) return false;
    blit_program_ = link_program(kFullscreenVertexShader, kBlitFragmentShader,
                                 false, error_, sizeof(error_));
    if (!blit_program_) return false;

    silhouette_mvp_ = glGetUniformLocation(silhouette_program_, "u_mvp");
    silhouette_atlas_ = glGetUniformLocation(silhouette_program_, "u_atlas");
    sobel_source_ = glGetUniformLocation(sobel_program_, "u_source");
    sobel_texel_ = glGetUniformLocation(sobel_program_, "u_texel");
    blur_x_source_ = glGetUniformLocation(blur_x_program_, "u_source");
    blur_x_texel_ = glGetUniformLocation(blur_x_program_, "u_texel");
    blur_y_source_ = glGetUniformLocation(blur_y_program_, "u_source");
    blur_y_texel_ = glGetUniformLocation(blur_y_program_, "u_texel");
    blit_source_ = glGetUniformLocation(blit_program_, "u_source");
    if (silhouette_mvp_ < 0 || silhouette_atlas_ < 0 || sobel_source_ < 0 ||
        sobel_texel_ < 0 || blur_x_source_ < 0 || blur_x_texel_ < 0 ||
        blur_y_source_ < 0 || blur_y_texel_ < 0 || blit_source_ < 0) {
        set_error("Entity-outline shader is missing a required uniform");
        return false;
    }
    return check_gl("outline shader/program initialization");
}

bool Gles2EntityOutlineRenderer::initialize() {
    if (!bind_or_check_owner_thread("initialize")) return false;
    if (initialized_) return true;
    clear_gl_errors();
    OutlineGlState state;
    const auto fail_and_release = [this]() {
        char failure[sizeof(error_)];
        std::snprintf(failure, sizeof(failure), "%s", error_);
        release();
        std::snprintf(error_, sizeof(error_), "%s", failure);
        return false;
    };
    if (!create_programs()) {
        return fail_and_release();
    }

    glGenBuffers(1, &vertex_buffer_);
    glGenBuffers(1, &quad_buffer_);
    glGenBuffers(1, &index_buffer_);
    if (!vertex_buffer_ || !quad_buffer_ || !index_buffer_ || !check_gl("outline buffer allocation")) {
        set_error("Could not allocate entity-outline vertex/index buffers");
        return fail_and_release();
    }

    const GLfloat fullscreen_triangle[6] = {-1.0f, -1.0f, 3.0f, -1.0f, -1.0f, 3.0f};
    glBindBuffer(GL_ARRAY_BUFFER, quad_buffer_);
    glBufferData(GL_ARRAY_BUFFER, sizeof(fullscreen_triangle), fullscreen_triangle, GL_STATIC_DRAW);

    std::vector<GLushort> indices;
    try {
        const std::size_t quad_count = kEntityOutlineMaxVertices / 4u;
        indices.resize(quad_count * 6u);
    } catch (const std::bad_alloc&) {
        set_error("Not enough host memory to prepare bounded entity-outline quad indices");
        return fail_and_release();
    }
    for (std::size_t quad = 0; quad < indices.size() / 6u; ++quad) {
        const std::size_t vertex = quad * 4u;
        const std::size_t index = quad * 6u;
        indices[index + 0] = static_cast<GLushort>(vertex + 0u);
        indices[index + 1] = static_cast<GLushort>(vertex + 1u);
        indices[index + 2] = static_cast<GLushort>(vertex + 2u);
        indices[index + 3] = static_cast<GLushort>(vertex + 0u);
        indices[index + 4] = static_cast<GLushort>(vertex + 2u);
        indices[index + 5] = static_cast<GLushort>(vertex + 3u);
    }
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,
                 static_cast<GLsizeiptr>(indices.size() * sizeof(GLushort)),
                 indices.data(), GL_STATIC_DRAW);
    if (!check_gl("outline static geometry upload")) {
        return fail_and_release();
    }
    vertex_capacity_ = 0;
    initialized_ = true;
    error_[0] = '\0';
    return true;
}

bool Gles2EntityOutlineRenderer::create_targets(int width, int height) {
    Gles2EntityOutlineSize size;
    if (!gles2_entity_outline_size(width, height, &size) ||
        size.bytes_per_target > kEntityOutlineMaxTargetBytes) {
        set_error("Entity-outline target dimensions exceed the 4096 / 16 MiB-per-target budget");
        return false;
    }
    GLint max_texture_size = 0;
    GLint max_viewport[2] = {0, 0};
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture_size);
    if (!check_gl("query GL_MAX_TEXTURE_SIZE")) return false;
    glGetIntegerv(GL_MAX_VIEWPORT_DIMS, max_viewport);
    if (!check_gl("query GL_MAX_VIEWPORT_DIMS") || max_texture_size <= 0 ||
        max_viewport[0] <= 0 || max_viewport[1] <= 0 ||
        width > max_texture_size || height > max_texture_size ||
        width > max_viewport[0] || height > max_viewport[1]) {
        set_error("Entity-outline target exceeds GLES2 texture or viewport limits");
        return false;
    }

    GLuint new_framebuffer = 0;
    GLuint new_outline = 0;
    GLuint new_swap = 0;
    glGenFramebuffers(1, &new_framebuffer);
    glGenTextures(1, &new_outline);
    glGenTextures(1, &new_swap);
    if (!new_framebuffer || !new_outline || !new_swap || !check_gl("outline target name allocation")) {
        if (new_framebuffer) glDeleteFramebuffers(1, &new_framebuffer);
        if (new_outline) glDeleteTextures(1, &new_outline);
        if (new_swap) glDeleteTextures(1, &new_swap);
        set_error("Could not allocate entity-outline framebuffer and RGBA8 textures");
        return false;
    }

    const GLuint textures[2] = {new_outline, new_swap};
    bool complete = true;
    for (GLuint texture : textures) {
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0,
                     GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        if (!check_gl("allocate RGBA8 entity-outline target") ||
            !attach_target(new_framebuffer, texture, error_, sizeof(error_))) {
            complete = false;
            break;
        }
    }
    if (!complete) {
        glDeleteFramebuffers(1, &new_framebuffer);
        glDeleteTextures(1, &new_outline);
        glDeleteTextures(1, &new_swap);
        return false;
    }

    // Commit only after both replacement attachments are complete. A failed
    // resize therefore leaves the previous drawable-sized targets usable.
    const GLuint old_framebuffer = framebuffer_;
    const GLuint old_outline = outline_texture_;
    const GLuint old_swap = swap_texture_;
    framebuffer_ = new_framebuffer;
    outline_texture_ = new_outline;
    swap_texture_ = new_swap;
    target_width_ = width;
    target_height_ = height;
    if (old_framebuffer) glDeleteFramebuffers(1, &old_framebuffer);
    if (old_outline) glDeleteTextures(1, &old_outline);
    if (old_swap) glDeleteTextures(1, &old_swap);
    return check_gl("commit resized entity-outline targets");
}

bool Gles2EntityOutlineRenderer::resize(int drawable_width, int drawable_height) {
    if (!bind_or_check_owner_thread("resize")) return false;
    if (!initialized_) {
        set_error("Entity-outline renderer must be initialized before resize");
        return false;
    }
    Gles2EntityOutlineSize size;
    if (!gles2_entity_outline_size(drawable_width, drawable_height, &size) ||
        size.bytes_per_target > kEntityOutlineMaxTargetBytes) {
        set_error("Entity-outline resize dimensions are invalid or exceed the bounded RGBA8 budget");
        return false;
    }
    if (size.bytes_per_target > kEntityOutlineMaxTargetBytes) {
        set_error("Entity-outline target byte size exceeds its RGBA8 allocation budget");
        return false;
    }
    if (target_width_ == drawable_width && target_height_ == drawable_height &&
        framebuffer_ && outline_texture_ && swap_texture_) return true;
    clear_gl_errors();
    OutlineGlState state;
    return create_targets(drawable_width, drawable_height);
}

bool Gles2EntityOutlineRenderer::ensure_vertex_capacity(std::size_t count) {
    if (count == 0 || count > kEntityOutlineMaxVertices ||
        count > std::numeric_limits<std::size_t>::max() / sizeof(Gles2TerrainVertex) ||
        count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) /
                    sizeof(Gles2TerrainVertex)) {
        set_error("Entity-outline vertex upload exceeds the bounded VBO size");
        return false;
    }
    const std::size_t required = count * sizeof(Gles2TerrainVertex);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    if (required > vertex_capacity_) {
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(required), nullptr, GL_STREAM_DRAW);
        if (!check_gl("grow entity-outline vertex buffer")) return false;
        vertex_capacity_ = required;
    } else {
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(vertex_capacity_), nullptr, GL_STREAM_DRAW);
    }
    return check_gl("orphan entity-outline vertex buffer");
}

bool Gles2EntityOutlineRenderer::prepare(const Gles2TerrainVertex* vertices,
                                         std::size_t vertex_count,
                                         GLuint entity_atlas_texture,
                                         int entity_atlas_width, int entity_atlas_height,
                                         int drawable_width, int drawable_height,
                                         const float* entity_mvp) {
    if (!check_owner_thread("prepare")) return false;
    // A failed/empty prepare must never leave the preceding frame's batch live.
    prepared_vertex_count_ = 0;
    prepared_atlas_texture_ = 0;
    if (!initialized_) {
        set_error("Entity-outline renderer is not initialized");
        return false;
    }
    if (!gles2_entity_outline_vertices_valid(vertices, vertex_count)) {
        set_error("Entity-outline input must contain finite complete quads (max 65,536 vertices)");
        return false;
    }
    if (vertex_count == 0) {
        error_[0] = '\0';
        return true;
    }
    if (!gles2_entity_outline_matrix_valid(entity_mvp)) {
        set_error("Entity-outline MVP is null or contains non-finite values");
        return false;
    }
    if (!entity_atlas_texture || entity_atlas_width <= 0 || entity_atlas_height <= 0) {
        set_error("Entity-outline silhouettes require the shared entity atlas and positive dimensions");
        return false;
    }
    clear_gl_errors();
    GLint max_atlas_size = 0;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_atlas_size);
    const GLboolean atlas_is_texture = glIsTexture(entity_atlas_texture);
    if (!check_gl("validate shared entity atlas") || atlas_is_texture != GL_TRUE ||
        max_atlas_size <= 0 || entity_atlas_width > max_atlas_size ||
        entity_atlas_height > max_atlas_size) {
        set_error("Entity-outline atlas is not a live GLES2 texture or exceeds GL_MAX_TEXTURE_SIZE");
        return false;
    }
    Gles2EntityOutlineSize size;
    if (!gles2_entity_outline_size(drawable_width, drawable_height, &size)) {
        set_error("Entity-outline drawable dimensions are invalid or exceed the bounded RGBA8 budget");
        return false;
    }
    if (!resize(drawable_width, drawable_height)) return false;

    clear_gl_errors();
    OutlineGlState state;
    if (!ensure_vertex_capacity(vertex_count)) return false;
    const std::size_t vertex_bytes = vertex_count * sizeof(Gles2TerrainVertex);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    glBufferSubData(GL_ARRAY_BUFFER, 0, static_cast<GLsizeiptr>(vertex_bytes), vertices);
    if (!check_gl("upload field-40 entity-outline vertices")) return false;

    prepared_vertex_count_ = vertex_count;
    prepared_atlas_texture_ = entity_atlas_texture;
    error_[0] = '\0';
    return true;
}

bool Gles2EntityOutlineRenderer::draw(const float* entity_mvp) {
    if (!check_owner_thread("draw")) return false;
    if (!initialized_) {
        set_error("Entity-outline renderer is not initialized");
        return false;
    }
    if (prepared_vertex_count_ == 0) {
        error_[0] = '\0';
        return true;
    }
    if (!gles2_entity_outline_matrix_valid(entity_mvp)) {
        set_error("Entity-outline draw requires a finite entity MVP matrix");
        return false;
    }
    if (!framebuffer_ || !outline_texture_ || !swap_texture_ || !prepared_atlas_texture_ ||
        target_width_ <= 0 || target_height_ <= 0) {
        set_error("Entity-outline draw has no prepared atlas or complete render targets");
        return false;
    }

    clear_gl_errors();
    if (glIsTexture(prepared_atlas_texture_) != GL_TRUE || !check_gl("validate prepared entity atlas")) {
        set_error("Entity-outline prepared atlas was deleted before the draw pass");
        return false;
    }
    OutlineGlState state;

    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glDisable(GL_DITHER);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glViewport(0, 0, target_width_, target_height_);
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer_);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           outline_texture_, 0);
    const GLenum silhouette_status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    const GLenum silhouette_error = glGetError();
    if (silhouette_status != GL_FRAMEBUFFER_COMPLETE || silhouette_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_),
                      "Entity-outline silhouette framebuffer incomplete (status 0x%x, GL 0x%x)",
                      silhouette_status, silhouette_error);
        return false;
    }
    glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
    glClear(GL_COLOR_BUFFER_BIT);

    glUseProgram(silhouette_program_);
    glUniformMatrix4fv(silhouette_mvp_, 1, GL_FALSE, entity_mvp);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, prepared_atlas_texture_);
    glUniform1i(silhouette_atlas_, 0);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
    const GLsizei stride = static_cast<GLsizei>(sizeof(Gles2TerrainVertex));
    glEnableVertexAttribArray(kPositionAttribute);
    glEnableVertexAttribArray(kUvAttribute);
    glEnableVertexAttribArray(kColorAttribute);
    glVertexAttribPointer(kPositionAttribute, 3, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, position)));
    glVertexAttribPointer(kUvAttribute, 2, GL_FLOAT, GL_FALSE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, uv)));
    glVertexAttribPointer(kColorAttribute, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride,
                          reinterpret_cast<const void*>(offsetof(Gles2TerrainVertex, color)));
    const GLsizei index_count = static_cast<GLsizei>((prepared_vertex_count_ / 4u) * 6u);
    glDrawElements(GL_TRIANGLES, index_count, GL_UNSIGNED_SHORT, nullptr);
    if (!check_gl("draw entity-outline silhouettes")) return false;

    const GLfloat texel_x = 1.0f / static_cast<GLfloat>(target_width_);
    const GLfloat texel_y = 1.0f / static_cast<GLfloat>(target_height_);
    const auto draw_post = [&](GLuint destination, GLuint source, GLuint program,
                               GLint source_uniform, GLint texel_uniform, GLint filter,
                               bool use_texel, const char* operation) -> bool {
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                               destination, 0);
        const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
        if (status != GL_FRAMEBUFFER_COMPLETE) {
            std::snprintf(error_, sizeof(error_), "%s framebuffer incomplete (0x%x)", operation, status);
            return false;
        }
        glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        glUseProgram(program);
        glActiveTexture(GL_TEXTURE0);
        configure_target_filter(source, filter);
        glUniform1i(source_uniform, 0);
        if (use_texel) glUniform2f(texel_uniform, texel_x, texel_y);
        glBindBuffer(GL_ARRAY_BUFFER, quad_buffer_);
        glEnableVertexAttribArray(0);
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        if (!check_gl(operation)) return false;
        return true;
    };

    // entity_outline.rs / entity_outline.wgsl: nearest Sobel, bilinear X,
    // bilinear Y, then nearest alpha-blit onto the frame after the hand.
    if (!draw_post(swap_texture_, outline_texture_, sobel_program_, sobel_source_,
                   sobel_texel_, GL_NEAREST, true, "entity-outline Sobel pass")) return false;
    if (!draw_post(outline_texture_, swap_texture_, blur_x_program_, blur_x_source_,
                   blur_x_texel_, GL_LINEAR, true, "entity-outline horizontal blur pass")) return false;
    if (!draw_post(swap_texture_, outline_texture_, blur_y_program_, blur_y_source_,
                   blur_y_texel_, GL_LINEAR, true, "entity-outline vertical blur pass")) return false;

    glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(state.framebuffer()));
    glViewport(state.viewport()[0], state.viewport()[1], state.viewport()[2], state.viewport()[3]);
    glUseProgram(blit_program_);
    glActiveTexture(GL_TEXTURE0);
    configure_target_filter(swap_texture_, GL_NEAREST);
    glUniform1i(blit_source_, 0);
    glBindBuffer(GL_ARRAY_BUFFER, quad_buffer_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
    glEnable(GL_BLEND);
    glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
    // WGPU ENTITY_OUTLINE_BLIT: SrcAlpha / OneMinusSrcAlpha for RGB;
    // Zero / One for alpha so the existing frame alpha is preserved.
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ZERO, GL_ONE);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    if (!check_gl("entity-outline alpha blit")) return false;
    error_[0] = '\0';
    return true;
}

void Gles2EntityOutlineRenderer::release() {
    if (!owner_thread_set_) return;
    if (!check_owner_thread("release")) return;
    clear_gl_errors();
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (quad_buffer_) glDeleteBuffers(1, &quad_buffer_);
    if (index_buffer_) glDeleteBuffers(1, &index_buffer_);
    if (framebuffer_) glDeleteFramebuffers(1, &framebuffer_);
    if (outline_texture_) glDeleteTextures(1, &outline_texture_);
    if (swap_texture_) glDeleteTextures(1, &swap_texture_);
    const GLuint programs[] = {silhouette_program_, sobel_program_, blur_x_program_, blur_y_program_, blit_program_};
    for (GLuint program : programs) if (program) glDeleteProgram(program);
    vertex_buffer_ = quad_buffer_ = index_buffer_ = framebuffer_ = 0;
    outline_texture_ = swap_texture_ = 0;
    silhouette_program_ = sobel_program_ = blur_x_program_ = blur_y_program_ = blit_program_ = 0;
    silhouette_mvp_ = silhouette_atlas_ = sobel_source_ = sobel_texel_ = -1;
    blur_x_source_ = blur_x_texel_ = blur_y_source_ = blur_y_texel_ = blit_source_ = -1;
    vertex_capacity_ = 0;
    target_width_ = target_height_ = 0;
    prepared_vertex_count_ = 0;
    prepared_atlas_texture_ = 0;
    initialized_ = false;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

void Gles2EntityOutlineRenderer::abandon_context() noexcept {
    // EGL context is already gone: deliberately do not issue any GL deletes.
    vertex_buffer_ = quad_buffer_ = index_buffer_ = framebuffer_ = 0;
    outline_texture_ = swap_texture_ = 0;
    silhouette_program_ = sobel_program_ = blur_x_program_ = blur_y_program_ = blit_program_ = 0;
    silhouette_mvp_ = silhouette_atlas_ = sobel_source_ = sobel_texel_ = -1;
    blur_x_source_ = blur_x_texel_ = blur_y_source_ = blur_y_texel_ = blit_source_ = -1;
    vertex_capacity_ = 0;
    target_width_ = target_height_ = 0;
    prepared_vertex_count_ = 0;
    prepared_atlas_texture_ = 0;
    initialized_ = false;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

}  // namespace pavo
