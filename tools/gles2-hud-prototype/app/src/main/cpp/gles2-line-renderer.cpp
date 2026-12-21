#include "gles2-line-renderer.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <new>
#include <vector>

namespace pavo {
namespace {
constexpr std::size_t kMaxLineRecords = 16'384;

struct LineVertex {
    float start[3];
    float end[3];
    std::uint32_t argb;
    float width;
    float corner;
};
static_assert(offsetof(LineVertex, start) == 0);
static_assert(offsetof(LineVertex, end) == 12);
static_assert(offsetof(LineVertex, argb) == 24);
static_assert(offsetof(LineVertex, width) == 28);
static_assert(offsetof(LineVertex, corner) == 32);
static_assert(sizeof(LineVertex) == 36);

const char* kVertexShader = R"GLSL(
attribute vec3 a_start;
attribute vec3 a_end;
attribute vec4 a_argb;
attribute float a_width;
attribute float a_corner;
uniform mat4 u_mvp;
uniform vec2 u_screen;
uniform float u_layer_scale;
uniform float u_outline;
varying float v_spherical;
varying float v_cylindrical;
varying vec4 v_color;
void main() {
    vec3 position = a_corner >= 2.0 ? a_end : a_start;
    vec3 normal = normalize(a_end - a_start);
    float view_shrink = 1.0 - 1.0 / 256.0;
    vec3 start_position = position * u_layer_scale;
    vec3 end_position = u_outline > 0.5
        ? (position + normal) * u_layer_scale
        : (position + (a_end - a_start)) * u_layer_scale;
    vec4 line_start = u_mvp * vec4(start_position * view_shrink, 1.0);
    vec4 line_end = u_mvp * vec4(end_position * view_shrink, 1.0);
    vec3 ndc1 = line_start.xyz / line_start.w;
    vec3 ndc2 = line_end.xyz / line_end.w;
    vec2 direction = normalize((ndc2.xy - ndc1.xy) * u_screen);
    vec2 offset = vec2(-direction.y, direction.x) * a_width / u_screen;
    if (offset.x < 0.0) offset = -offset;
    if (mod(a_corner, 2.0) > 0.5) offset = -offset;
    gl_Position = vec4((ndc1 + vec3(offset, 0.0)) * line_start.w,
        2.0 * line_start.z - line_start.w, line_start.w);
    v_spherical = length(position);
    v_cylindrical = max(length(position.xz), abs(position.y));
    // Frame v1 stores the vanilla little-endian ARGB word as packed bytes.
    v_color = a_argb.bgra;
}
)GLSL";

const char* kFragmentShader = R"GLSL(
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
uniform float u_fog_enabled;
varying float v_spherical;
varying float v_cylindrical;
varying vec4 v_color;
float linear_fog(float d, float start, float end) {
    if (d <= start) return 0.0;
    if (d >= end) return 1.0;
    return (d - start) / (end - start);
}
void main() {
    vec4 color = v_color;
    if (u_fog_enabled > 0.5) {
        float f = max(linear_fog(v_spherical, u_fog_range.x, u_fog_range.y),
                      linear_fog(v_cylindrical, u_fog_range.z, u_fog_range.w));
        color.rgb = mix(color.rgb, u_fog_color.rgb, f * u_fog_color.a);
    }
    gl_FragColor = color;
}
)GLSL";

bool compile_shader(GLenum type, const char* source, GLuint* output, char* error, std::size_t error_size) {
    GLuint shader = glCreateShader(type);
    if (!shader) {
        std::snprintf(error, error_size, "Could not allocate GLES2 line shader");
        return false;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled != GL_TRUE) {
        GLint length = 0;
        glGetShaderiv(shader, GL_INFO_LOG_LENGTH, &length);
        std::vector<char> log(static_cast<std::size_t>(std::max(length, 1)), '\0');
        glGetShaderInfoLog(shader, length, nullptr, log.data());
        std::snprintf(error, error_size, "GLES2 line shader compile failed: %s", log.data());
        glDeleteShader(shader);
        return false;
    }
    *output = shader;
    return true;
}

class LineDrawState {
public:
    LineDrawState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        blend_ = glIsEnabled(GL_BLEND);
        depth_ = glIsEnabled(GL_DEPTH_TEST);
        cull_ = glIsEnabled(GL_CULL_FACE);
        scissor_ = glIsEnabled(GL_SCISSOR_TEST);
        polygon_offset_ = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        stencil_ = glIsEnabled(GL_STENCIL_TEST);
        for (GLuint i = 0; i < 5; ++i) {
            auto& a = attributes_[i];
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &a.enabled);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_SIZE, &a.size);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_TYPE, &a.type);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &a.normalized);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &a.stride);
            glGetVertexAttribiv(i, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &a.buffer);
            glGetVertexAttribPointerv(i, GL_VERTEX_ATTRIB_ARRAY_POINTER, &a.pointer);
        }
    }
    ~LineDrawState() {
        GLint current_buffer = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &current_buffer);
        for (GLuint i = 0; i < 5; ++i) {
            const auto& a = attributes_[i];
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(a.buffer));
            glVertexAttribPointer(i, a.size, static_cast<GLenum>(a.type),
                                  static_cast<GLboolean>(a.normalized), a.stride, a.pointer);
            if (a.enabled) glEnableVertexAttribArray(i);
            else glDisableVertexAttribArray(i);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(current_buffer));
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glUseProgram(static_cast<GLuint>(program_));
        glDepthFunc(static_cast<GLenum>(depth_func_));
        glDepthMask(depth_mask_);
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_),
                                static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_), static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_), static_cast<GLenum>(blend_dst_alpha_));
        restore(GL_BLEND, blend_);
        restore(GL_DEPTH_TEST, depth_);
        restore(GL_CULL_FACE, cull_);
        restore(GL_SCISSOR_TEST, scissor_);
        restore(GL_POLYGON_OFFSET_FILL, polygon_offset_);
        restore(GL_STENCIL_TEST, stencil_);
    }
    LineDrawState(const LineDrawState&) = delete;
    LineDrawState& operator=(const LineDrawState&) = delete;
private:
    struct Attribute { GLint enabled=0,size=4,type=GL_FLOAT,normalized=0,stride=0,buffer=0; void* pointer=nullptr; };
    static void restore(GLenum cap, GLboolean enabled) { if (enabled) glEnable(cap); else glDisable(cap); }
    GLint program_=0, array_buffer_=0, depth_func_=GL_LEQUAL;
    GLint blend_equation_rgb_=GL_FUNC_ADD, blend_equation_alpha_=GL_FUNC_ADD;
    GLint blend_src_rgb_=GL_ONE, blend_dst_rgb_=GL_ZERO, blend_src_alpha_=GL_ONE, blend_dst_alpha_=GL_ZERO;
    GLboolean blend_=GL_FALSE, depth_=GL_FALSE, depth_mask_=GL_TRUE, cull_=GL_FALSE, scissor_=GL_FALSE, polygon_offset_=GL_FALSE, stencil_=GL_FALSE;
    GLboolean color_mask_[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    Attribute attributes_[5];
};

}  // namespace

Gles2LineRenderer::~Gles2LineRenderer() { release(); }

bool Gles2LineRenderer::bind_or_check_owner(const char* operation) {
    if (!owner_thread_set_) {
        owner_thread_ = std::this_thread::get_id();
        owner_thread_set_ = true;
        return true;
    }
    return check_owner(operation);
}

bool Gles2LineRenderer::check_owner(const char* operation) {
    if (owner_thread_set_ && owner_thread_ == std::this_thread::get_id()) return true;
    std::snprintf(error_, sizeof(error_), "GLES2 line %s called outside the EGL owner thread", operation);
    return false;
}

bool Gles2LineRenderer::initialize() {
    if (!bind_or_check_owner("initialize")) return false;
    if (program_ && vbo_) return true;
    error_[0] = '\0';
    GLuint vertex = 0, fragment = 0;
    if (!compile_shader(GL_VERTEX_SHADER, kVertexShader, &vertex, error_, sizeof(error_))) return false;
    if (!compile_shader(GL_FRAGMENT_SHADER, kFragmentShader, &fragment, error_, sizeof(error_))) {
        glDeleteShader(vertex);
        return false;
    }
    GLuint program = glCreateProgram();
    if (!program) {
        glDeleteShader(vertex); glDeleteShader(fragment);
        std::snprintf(error_, sizeof(error_), "Could not allocate GLES2 line program");
        return false;
    }
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glBindAttribLocation(program, 0, "a_start");
    glBindAttribLocation(program, 1, "a_end");
    glBindAttribLocation(program, 2, "a_argb");
    glBindAttribLocation(program, 3, "a_width");
    glBindAttribLocation(program, 4, "a_corner");
    glLinkProgram(program);
    glDeleteShader(vertex); glDeleteShader(fragment);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (linked != GL_TRUE) {
        GLint length = 0; glGetProgramiv(program, GL_INFO_LOG_LENGTH, &length);
        std::vector<char> log(static_cast<std::size_t>(std::max(length, 1)), '\0');
        glGetProgramInfoLog(program, length, nullptr, log.data());
        std::snprintf(error_, sizeof(error_), "GLES2 line program link failed: %s", log.data());
        glDeleteProgram(program);
        return false;
    }
    GLuint buffer = 0;
    glGenBuffers(1, &buffer);
    const GLenum allocation_error = glGetError();
    if (!buffer || allocation_error != GL_NO_ERROR) {
        if (buffer) glDeleteBuffers(1, &buffer);
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "Could not allocate GLES2 line VBO (GL 0x%x)", allocation_error);
        return false;
    }
    program_ = program;
    vbo_ = buffer;
    mvp_ = glGetUniformLocation(program_, "u_mvp");
    screen_ = glGetUniformLocation(program_, "u_screen");
    layer_scale_ = glGetUniformLocation(program_, "u_layer_scale");
    outline_ = glGetUniformLocation(program_, "u_outline");
    fog_color_ = glGetUniformLocation(program_, "u_fog_color");
    fog_range_ = glGetUniformLocation(program_, "u_fog_range");
    fog_enabled_ = glGetUniformLocation(program_, "u_fog_enabled");
    if (mvp_ < 0 || screen_ < 0 || layer_scale_ < 0 || outline_ < 0 ||
        fog_color_ < 0 || fog_range_ < 0 || fog_enabled_ < 0) {
        std::snprintf(error_, sizeof(error_), "GLES2 line shader is missing a required uniform");
        release();
        return false;
    }
    return true;
}

bool Gles2LineRenderer::reserve(std::size_t line_count) {
    if (!check_owner("reserve")) return false;
    if (line_count > kMaxLineRecords) {
        std::snprintf(error_, sizeof(error_), "line count exceeds the GLES2 per-pass safety limit");
        return false;
    }
    if (line_count > std::numeric_limits<std::size_t>::max() / 54u ||
        line_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) / 6u ||
        line_count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) / (54u * sizeof(float))) {
        std::snprintf(error_, sizeof(error_), "GLES2 line staging capacity overflow");
        return false;
    }
    try {
        staging_.reserve(line_count * 54u);
    } catch (const std::bad_alloc&) {
        std::snprintf(error_, sizeof(error_), "Not enough memory to reserve GLES2 line triangle staging");
        return false;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2LineRenderer::draw(const float* lines, std::size_t line_count, const float* mvp,
                             const float fog_color[4], const float fog_range[4],
                             float framebuffer_width, float framebuffer_height,
                             float layer_scale, bool outline, bool depth_test,
                             bool depth_write, bool fog_enabled) {
    if (!check_owner("draw")) return false;
    error_[0] = '\0';
    if (line_count == 0) return true;
    if (line_count > kMaxLineRecords) {
        std::snprintf(error_, sizeof(error_), "line count exceeds the GLES2 per-pass safety limit");
        return false;
    }
    if (!program_ || !vbo_ || (line_count && !lines) || !mvp || !fog_color || !fog_range ||
        !std::isfinite(framebuffer_width) || !std::isfinite(framebuffer_height) ||
        framebuffer_width <= 0.0f || framebuffer_height <= 0.0f ||
        !std::isfinite(layer_scale) || layer_scale <= 0.0f || layer_scale > 1.0f) {
        std::snprintf(error_, sizeof(error_), "Invalid GLES2 line frame or uninitialized line renderer");
        return false;
    }
    if (line_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) / 6u ||
        line_count > std::numeric_limits<std::size_t>::max() / 54u) {
        std::snprintf(error_, sizeof(error_), "GLES2 line batch exceeds draw or allocation limits");
        return false;
    }
    const auto finite = [](const float* values, std::size_t count) {
        return std::all_of(values, values + count, [](float value) { return std::isfinite(value); });
    };
    if (!finite(mvp, 16) || !finite(fog_color, 4) || !finite(fog_range, 4)) {
        std::snprintf(error_, sizeof(error_), "GLES2 line matrices and fog values must be finite");
        return false;
    }
    if (staging_.capacity() < line_count * 54u) {
        std::snprintf(error_, sizeof(error_), "GLES2 line staging was not reserved before frame clear");
        return false;
    }
    staging_.resize(line_count * 54u);
    // Expand WGPU's TriangleStrip vertices [0,1,2,3] to the equivalent
    // triangle list [0,1,2, 2,1,3]. The shared diagonal is 1--2.
    constexpr float corners[6] = {0.0f, 1.0f, 2.0f, 2.0f, 1.0f, 3.0f};
    std::size_t vertex_index = 0;
    for (std::size_t i = 0; i < line_count; ++i) {
        const float* source = lines + i * 8u;
        if (!finite(source, 6) || !std::isfinite(source[7]) || source[7] <= 0.0f) {
            std::snprintf(error_, sizeof(error_), "GLES2 line %zu has invalid endpoints or pixel width", i);
            return false;
        }
        const float dx = source[3] - source[0];
        const float dy = source[4] - source[1];
        const float dz = source[5] - source[2];
        if (!std::isfinite(dx) || !std::isfinite(dy) || !std::isfinite(dz) ||
            (dx * dx + dy * dy + dz * dz) <= 1.0e-20f) {
            std::snprintf(error_, sizeof(error_), "GLES2 line %zu has a degenerate segment", i);
            return false;
        }
        std::uint32_t argb = 0;
        std::memcpy(&argb, &source[6], sizeof(argb));
        for (float corner : corners) {
            float* vertex = staging_.data() + vertex_index++ * 9u;
            std::memcpy(vertex, source, 6u * sizeof(float));
            std::memcpy(vertex + 6, &argb, sizeof(argb));
            vertex[7] = source[7];
            vertex[8] = corner;
        }
    }
    const GLsizeiptr bytes = static_cast<GLsizeiptr>(staging_.size() * sizeof(float));
    if (static_cast<std::size_t>(bytes) != staging_.size() * sizeof(float)) {
        std::snprintf(error_, sizeof(error_), "GLES2 line VBO byte count overflow");
        return false;
    }
    LineDrawState state;
    for (int stale_error = 0; stale_error < 16; ++stale_error) {
        if (glGetError() == GL_NO_ERROR) break;
    }
    glBindBuffer(GL_ARRAY_BUFFER, vbo_);
    glBufferData(GL_ARRAY_BUFFER, bytes, staging_.data(), GL_STREAM_DRAW);
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 line triangle upload failed (GL 0x%x)", error);
        return false;
    }
    glUseProgram(program_);
    glUniformMatrix4fv(mvp_, 1, GL_FALSE, mvp);
    glUniform2f(screen_, framebuffer_width, framebuffer_height);
    glUniform1f(layer_scale_, layer_scale);
    glUniform1f(outline_, outline ? 1.0f : 0.0f);
    glUniform4fv(fog_color_, 1, fog_color);
    glUniform4fv(fog_range_, 1, fog_range);
    glUniform1f(fog_enabled_, fog_enabled ? 1.0f : 0.0f);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDisable(GL_STENCIL_TEST);
    glEnable(GL_BLEND);
    glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
    // WGPU BlendState::ALPHA_BLENDING: color OVER and alpha OVER (src alpha=1).
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    if (depth_test) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
    // Horizon uses reversed-Z (near=1, far=0), matching gfx.rs's GreaterEqual.
    glDepthFunc(GL_GEQUAL);
    glDepthMask(depth_write ? GL_TRUE : GL_FALSE);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    constexpr GLsizei stride = 9 * static_cast<GLsizei>(sizeof(float));
    glEnableVertexAttribArray(0);
    glEnableVertexAttribArray(1);
    glEnableVertexAttribArray(2);
    glEnableVertexAttribArray(3);
    glEnableVertexAttribArray(4);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(0));
    glVertexAttribPointer(1, 3, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(12));
    glVertexAttribPointer(2, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride, reinterpret_cast<const void*>(24));
    glVertexAttribPointer(3, 1, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(28));
    glVertexAttribPointer(4, 1, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(32));
    glDrawArrays(GL_TRIANGLES, 0, static_cast<GLsizei>(staging_.size() / 9u));
    error = glGetError();
    if (error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 line triangle draw failed (GL 0x%x)", error);
        return false;
    }
    return true;
}

void Gles2LineRenderer::release() {
    if (!owner_thread_set_) return;
    if (!check_owner("release")) return;
    if (vbo_) glDeleteBuffers(1, &vbo_);
    if (program_) glDeleteProgram(program_);
    vbo_ = program_ = 0;
    staging_.clear();
    mvp_ = screen_ = layer_scale_ = outline_ = fog_color_ = fog_range_ = fog_enabled_ = -1;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

void Gles2LineRenderer::abandon_context() noexcept {
    program_ = vbo_ = 0;
    staging_.clear();
    mvp_ = screen_ = layer_scale_ = outline_ = fog_color_ = fog_range_ = fog_enabled_ = -1;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

}  // namespace pavo
