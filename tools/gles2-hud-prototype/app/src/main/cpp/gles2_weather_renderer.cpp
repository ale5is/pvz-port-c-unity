#include "gles2_weather_renderer.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <limits>
#include <array>

namespace pavo {
namespace {

const char* kWeatherVertexShader = R"GLSL(#version 100
precision highp float;
attribute vec3 a_position;
attribute vec2 a_uv;
attribute vec4 a_rect;
attribute vec4 a_color;
attribute vec2 a_light;
uniform mat4 u_mvp;
varying highp vec2 v_uv;
varying highp vec4 v_rect;
varying mediump vec4 v_color;
varying mediump vec2 v_light;
varying highp float v_spherical;
varying highp float v_cylindrical;
void main() {
    vec4 clip = u_mvp * vec4(a_position, 1.0);
    // Horizon's projection is WGPU [0,1] reversed-Z; GLES2 clips [-1,1].
    clip.z = 2.0 * clip.z - clip.w;
    gl_Position = clip;
    v_uv = a_uv;
    v_rect = a_rect;
    v_color = a_color;
    v_light = a_light;
    v_spherical = length(a_position);
    v_cylindrical = max(length(a_position.xz), abs(a_position.y));
}
)GLSL";

const char* kWeatherFragmentShader = R"GLSL(#version 100
precision highp float;
uniform sampler2D u_atlas;
uniform vec2 u_atlas_size;
uniform sampler2D u_lightmap;
uniform vec4 u_fog_color;
uniform vec4 u_fog_range;
varying highp vec2 v_uv;
varying highp vec4 v_rect;
varying mediump vec4 v_color;
varying mediump vec2 v_light;
varying highp float v_spherical;
varying highp float v_cylindrical;

float linear_fog(float distance_value, float start_value, float end_value) {
    if (distance_value <= start_value) return 0.0;
    if (distance_value >= end_value) return 1.0;
    return (distance_value - start_value) / (end_value - start_value);
}

void main() {
    // entity.wgsl::weather_texel: repeat within the selected sprite only.
    // Sampling the texel centre makes the shared atlas' linear sampler exact.
    vec2 origin = floor(v_rect.xy * u_atlas_size + vec2(0.5));
    vec2 extent = max(floor(v_rect.zw * u_atlas_size + vec2(0.5)), vec2(1.0));
    vec2 local_texel = min(floor(fract(v_uv) * extent), extent - vec2(1.0));
    vec2 atlas_uv = (origin + local_texel + vec2(0.5)) / u_atlas_size;
    vec4 color = texture2D(u_atlas, atlas_uv) * v_color;
    if (color.a < 0.1) discard;

    // entity.wgsl::entity_vertex: light.x is sky, light.y is block.
    vec2 light_uv = clamp(vec2(v_light.y, v_light.x) / 256.0 + vec2(0.5 / 16.0),
                          vec2(0.5 / 16.0), vec2(15.5 / 16.0));
    color *= texture2D(u_lightmap, light_uv);

    // entity.wgsl::weather_color uses both environmental and cylindrical fog.
    float fog = max(linear_fog(v_spherical, u_fog_range.x, u_fog_range.y),
                    linear_fog(v_cylindrical, u_fog_range.z, u_fog_range.w));
    color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);
    gl_FragColor = color;
}
)GLSL";

void clear_gl_errors() {
    for (int i = 0; i < 16; ++i) {
        if (glGetError() == GL_NO_ERROR) break;
    }
}

GLuint compile_shader(GLenum type, const char* source, char* error, std::size_t error_size) {
    clear_gl_errors();
    GLuint shader = glCreateShader(type);
    GLenum code = glGetError();
    if (!shader || code != GL_NO_ERROR) {
        std::snprintf(error, error_size, "Weather glCreateShader failed: 0x%x", code);
        if (shader) glDeleteShader(shader);
        return 0;
    }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    code = glGetError();
    if (code != GL_NO_ERROR || compiled != GL_TRUE) {
        GLsizei written = 0;
        glGetShaderInfoLog(shader, static_cast<GLsizei>(error_size), &written, error);
        if (code != GL_NO_ERROR || written <= 0)
            std::snprintf(error, error_size, "Weather shader compilation failed: 0x%x", code);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

GLuint link_weather_program(char* error, std::size_t error_size) {
    GLuint vertex = compile_shader(GL_VERTEX_SHADER, kWeatherVertexShader, error, error_size);
    if (!vertex) return 0;
    GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, kWeatherFragmentShader, error, error_size);
    if (!fragment) { glDeleteShader(vertex); return 0; }
    clear_gl_errors();
    GLuint program = glCreateProgram();
    if (!program || glGetError() != GL_NO_ERROR) {
        std::snprintf(error, error_size, "Weather glCreateProgram failed");
        if (program) glDeleteProgram(program);
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        return 0;
    }
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glBindAttribLocation(program, 0, "a_position");
    glBindAttribLocation(program, 1, "a_uv");
    glBindAttribLocation(program, 2, "a_rect");
    glBindAttribLocation(program, 3, "a_color");
    glBindAttribLocation(program, 4, "a_light");
    glLinkProgram(program);
    GLint linked = GL_FALSE;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    const GLenum code = glGetError();
    if (code != GL_NO_ERROR || linked != GL_TRUE) {
        GLsizei written = 0;
        glGetProgramInfoLog(program, static_cast<GLsizei>(error_size), &written, error);
        if (code != GL_NO_ERROR || written <= 0)
            std::snprintf(error, error_size, "Weather program link failed: 0x%x", code);
        glDeleteProgram(program);
        program = 0;
    }
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    return program;
}

class WeatherDrawState {
public:
    WeatherDrawState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture0_);
        glActiveTexture(GL_TEXTURE1);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture1_);
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer_);
        glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &element_buffer_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode_);
        glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &polygon_factor_);
        glGetFloatv(GL_POLYGON_OFFSET_UNITS, &polygon_units_);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        polygon_enabled_ = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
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
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }
    ~WeatherDrawState() {
        for (GLuint i = 0; i < 5; ++i) {
            const auto& a = attributes_[i];
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(a.buffer));
            glVertexAttribPointer(i, a.size, static_cast<GLenum>(a.type),
                                  static_cast<GLboolean>(a.normalized), a.stride, a.pointer);
            if (a.enabled) glEnableVertexAttribArray(i); else glDisableVertexAttribArray(i);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer_));
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(element_buffer_));
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture0_));
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture1_));
        glActiveTexture(static_cast<GLenum>(active_texture_));
        glDepthFunc(static_cast<GLenum>(depth_func_));
        glDepthMask(depth_mask_);
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_), static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_), static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_), static_cast<GLenum>(blend_dst_alpha_));
        glCullFace(static_cast<GLenum>(cull_mode_));
        glPolygonOffset(polygon_factor_, polygon_units_);
        restore(GL_DEPTH_TEST, depth_enabled_);
        restore(GL_BLEND, blend_enabled_);
        restore(GL_CULL_FACE, cull_enabled_);
        restore(GL_POLYGON_OFFSET_FILL, polygon_enabled_);
        restore(GL_SCISSOR_TEST, scissor_enabled_);
        restore(GL_STENCIL_TEST, stencil_enabled_);
        glUseProgram(static_cast<GLuint>(program_));
    }
    WeatherDrawState(const WeatherDrawState&) = delete;
    WeatherDrawState& operator=(const WeatherDrawState&) = delete;
private:
    struct Attribute { GLint enabled=0,size=4,type=GL_FLOAT,normalized=0,stride=0,buffer=0; void* pointer=nullptr; };
    static void restore(GLenum cap, GLboolean enabled) { if (enabled) glEnable(cap); else glDisable(cap); }
    GLint program_=0, active_texture_=GL_TEXTURE0, texture0_=0, texture1_=0, array_buffer_=0, element_buffer_=0;
    GLint depth_func_=GL_LEQUAL, blend_equation_rgb_=GL_FUNC_ADD, blend_equation_alpha_=GL_FUNC_ADD;
    GLint blend_src_rgb_=GL_ONE, blend_dst_rgb_=GL_ZERO, blend_src_alpha_=GL_ONE, blend_dst_alpha_=GL_ZERO;
    GLint cull_mode_=GL_BACK;
    GLfloat polygon_factor_=0.0f, polygon_units_=0.0f;
    GLboolean depth_mask_=GL_TRUE, color_mask_[4]={GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE};
    GLboolean depth_enabled_=GL_FALSE, blend_enabled_=GL_FALSE, cull_enabled_=GL_FALSE;
    GLboolean polygon_enabled_=GL_FALSE, scissor_enabled_=GL_FALSE, stencil_enabled_=GL_FALSE;
    Attribute attributes_[5];
};

} // namespace

Gles2WeatherRenderer::~Gles2WeatherRenderer() { release(); }

bool Gles2WeatherRenderer::bind_or_check_owner_thread(const char* operation) {
    const auto current = std::this_thread::get_id();
    if (!owner_thread_set_) { owner_thread_ = current; owner_thread_set_ = true; return true; }
    if (owner_thread_ == current) return true;
    std::snprintf(error_, sizeof(error_), "%s must run on the EGL context owner thread", operation);
    return false;
}

bool Gles2WeatherRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_) {
        std::snprintf(error_, sizeof(error_), "%s requires weather initialization on the EGL owner thread", operation);
        return false;
    }
    return bind_or_check_owner_thread(operation);
}

bool Gles2WeatherRenderer::create_program() {
    if (program_) return true;
    program_ = link_weather_program(error_, sizeof(error_));
    if (!program_) return false;
    mvp_ = glGetUniformLocation(program_, "u_mvp");
    atlas_ = glGetUniformLocation(program_, "u_atlas");
    atlas_size_ = glGetUniformLocation(program_, "u_atlas_size");
    lightmap_ = glGetUniformLocation(program_, "u_lightmap");
    fog_color_ = glGetUniformLocation(program_, "u_fog_color");
    fog_range_ = glGetUniformLocation(program_, "u_fog_range");
    if (glGetError() != GL_NO_ERROR || mvp_ < 0 || atlas_ < 0 || atlas_size_ < 0 ||
        lightmap_ < 0 || fog_color_ < 0 || fog_range_ < 0) {
        std::snprintf(error_, sizeof(error_), "Weather shader uniforms are unavailable");
        glDeleteProgram(program_); program_ = 0;
        return false;
    }
    return true;
}

bool Gles2WeatherRenderer::prepare(const Gles2WeatherVertex* vertices, std::size_t count) {
    if (!bind_or_check_owner_thread("prepare weather")) return false;
    error_[0] = '\0';
    if (count == 0) { vertex_count_ = 0; index_count_ = 0; return true; }
    if (!vertices || count % 4 != 0 || count > 31u * 31u * 4u || count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        count > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max()) / sizeof(Gles2WeatherVertex)) {
        std::snprintf(error_, sizeof(error_), "Invalid GLES2 weather quad batch or size");
        return false;
    }
    for (std::size_t i = 0; i < count; ++i) {
        const auto& v = vertices[i];
        for (float value : v.position) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Weather position is non-finite"); return false; }
        for (float value : v.uv) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Weather UV is non-finite"); return false; }
        for (float value : v.rect) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Weather atlas rectangle is non-finite"); return false; }
        for (float value : v.light) if (!std::isfinite(value)) { std::snprintf(error_, sizeof(error_), "Weather light is non-finite"); return false; }
        if (v.rect[0] < 0.0f || v.rect[1] < 0.0f || v.rect[2] <= 0.0f || v.rect[3] <= 0.0f ||
            v.rect[0] + v.rect[2] > 1.00001f || v.rect[1] + v.rect[3] > 1.00001f ||
            v.light[0] < 0.0f || v.light[0] > 240.0f || v.light[1] < 0.0f || v.light[1] > 240.0f) {
            std::snprintf(error_, sizeof(error_), "Weather atlas rectangle or light is outside its valid range");
            return false;
        }
    }
    if (!create_program()) return false;
    const std::size_t required = count * sizeof(Gles2WeatherVertex);
    const std::size_t quad_count = count / 4;
    const std::size_t required_indices = quad_count * 6;
    std::array<GLushort, 31 * 31 * 6> indices{};
    for (std::size_t quad = 0; quad < quad_count; ++quad) {
        const GLushort base = static_cast<GLushort>(quad * 4);
        const std::size_t at = quad * 6;
        indices[at + 0] = base; indices[at + 1] = static_cast<GLushort>(base + 1);
        indices[at + 2] = static_cast<GLushort>(base + 2); indices[at + 3] = base;
        indices[at + 4] = static_cast<GLushort>(base + 2); indices[at + 5] = static_cast<GLushort>(base + 3);
    }
    GLint previous_array_buffer = 0, previous_element_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &previous_element_buffer);
    clear_gl_errors();
    if (!vertex_buffer_ || !index_buffer_ || required > capacity_bytes_) {
        GLuint replacements[2] = {};
        glGenBuffers(2, replacements);
        GLenum code = glGetError();
        if (!replacements[0] || !replacements[1] || code != GL_NO_ERROR) {
            glDeleteBuffers(2, replacements);
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(previous_element_buffer));
            std::snprintf(error_, sizeof(error_), "Weather VBO allocation failed: 0x%x", code);
            return false;
        }
        glBindBuffer(GL_ARRAY_BUFFER, replacements[0]);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(required), vertices, GL_STREAM_DRAW);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, replacements[1]);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(required_indices * sizeof(GLushort)),
                     indices.data(), GL_STATIC_DRAW);
        code = glGetError();
        if (code != GL_NO_ERROR) {
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(previous_element_buffer));
            glDeleteBuffers(2, replacements);
            std::snprintf(error_, sizeof(error_), "Weather VBO upload failed: 0x%x", code);
            return false;
        }
        const GLuint restore_array = previous_array_buffer == static_cast<GLint>(vertex_buffer_)
            ? replacements[0] : static_cast<GLuint>(previous_array_buffer);
        const GLuint restore_element = previous_element_buffer == static_cast<GLint>(index_buffer_)
            ? replacements[1] : static_cast<GLuint>(previous_element_buffer);
        glBindBuffer(GL_ARRAY_BUFFER, restore_array);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, restore_element);
        if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
        if (index_buffer_) glDeleteBuffers(1, &index_buffer_);
        vertex_buffer_ = replacements[0];
        index_buffer_ = replacements[1];
        capacity_bytes_ = required;
    } else {
        glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(capacity_bytes_), nullptr, GL_STREAM_DRAW);
        glBufferSubData(GL_ARRAY_BUFFER, 0, static_cast<GLsizeiptr>(required), vertices);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(required_indices * sizeof(GLushort)),
                     indices.data(), GL_STATIC_DRAW);
        const GLenum code = glGetError();
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(previous_element_buffer));
        if (code != GL_NO_ERROR) {
            vertex_count_ = 0;
            std::snprintf(error_, sizeof(error_), "Weather VBO refresh failed: 0x%x", code);
            return false;
        }
    }
    vertex_count_ = static_cast<GLsizei>(count);
    index_count_ = static_cast<GLsizei>(required_indices);
    error_[0] = '\0';
    return true;
}

bool Gles2WeatherRenderer::draw(GLuint shared_atlas, int atlas_width, int atlas_height,
                                GLuint lightmap, const float* mvp,
                                const float fog_color[4], const float fog_range[4]) {
    if (!check_owner_thread("draw weather")) return false;
    if (vertex_count_ == 0) return true;
    if (!program_ || !vertex_buffer_ || !index_buffer_ || !shared_atlas || !lightmap || atlas_width <= 0 || atlas_height <= 0 ||
        !mvp || !fog_color || !fog_range) {
        std::snprintf(error_, sizeof(error_), "Weather draw requires the shared entity atlas, lightmap, shader and prepared vertices");
        return false;
    }
    for (int i = 0; i < 16; ++i) if (!std::isfinite(mvp[i])) { std::snprintf(error_, sizeof(error_), "Weather MVP is non-finite"); return false; }
    for (int i = 0; i < 4; ++i) {
        if (!std::isfinite(fog_color[i]) || !std::isfinite(fog_range[i])) {
            std::snprintf(error_, sizeof(error_), "Weather fog uniforms are non-finite"); return false;
        }
    }
    {
        WeatherDrawState state;
        clear_gl_errors();
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_STENCIL_TEST);
        glDisable(GL_CULL_FACE);
        glDisable(GL_POLYGON_OFFSET_FILL);
        glEnable(GL_DEPTH_TEST);
        glDepthFunc(GL_GEQUAL);
        glDepthMask(GL_FALSE);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glEnable(GL_BLEND);
        glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
        // Match wgpu::BlendState::ALPHA_BLENDING for both RGB and alpha:
        // source alpha over destination, including accumulated framebuffer alpha.
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        glUseProgram(program_);
        glUniformMatrix4fv(mvp_, 1, GL_FALSE, mvp);
        glUniform4fv(fog_color_, 1, fog_color);
        glUniform4fv(fog_range_, 1, fog_range);
        glUniform2f(atlas_size_, static_cast<float>(atlas_width), static_cast<float>(atlas_height));
        glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, shared_atlas);
        glUniform1i(atlas_, 0);
        glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, lightmap);
        glUniform1i(lightmap_, 1);
        glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_buffer_);
        const GLsizei stride = static_cast<GLsizei>(sizeof(Gles2WeatherVertex));
        glEnableVertexAttribArray(0);
        glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2WeatherVertex, position)));
        glEnableVertexAttribArray(1);
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2WeatherVertex, uv)));
        glEnableVertexAttribArray(2);
        glVertexAttribPointer(2, 4, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2WeatherVertex, rect)));
        glEnableVertexAttribArray(3);
        glVertexAttribPointer(3, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride, reinterpret_cast<const void*>(offsetof(Gles2WeatherVertex, color)));
        glEnableVertexAttribArray(4);
        glVertexAttribPointer(4, 2, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2WeatherVertex, light)));
        glDrawElements(GL_TRIANGLES, index_count_, GL_UNSIGNED_SHORT, nullptr);
        const GLenum code = glGetError();
        if (code != GL_NO_ERROR) {
            std::snprintf(error_, sizeof(error_), "GLES2 weather draw failed: 0x%x", code);
            return false;
        }
    }
    error_[0] = '\0';
    return true;
}

void Gles2WeatherRenderer::abandon_context() noexcept {
    program_ = vertex_buffer_ = index_buffer_ = 0;
    capacity_bytes_ = 0;
    vertex_count_ = 0;
    index_count_ = 0;
    mvp_ = atlas_ = atlas_size_ = lightmap_ = fog_color_ = fog_range_ = -1;
    owner_thread_set_ = false;
    error_[0] = '\0';
}

void Gles2WeatherRenderer::release() {
    if (!owner_thread_set_ || !check_owner_thread("release weather")) return;
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (index_buffer_) glDeleteBuffers(1, &index_buffer_);
    if (program_) glDeleteProgram(program_);
    vertex_buffer_ = index_buffer_ = program_ = 0;
    capacity_bytes_ = 0;
    vertex_count_ = 0;
    index_count_ = 0;
    mvp_ = atlas_ = atlas_size_ = lightmap_ = fog_color_ = fog_range_ = -1;
    error_[0] = '\0';
}

} // namespace pavo
