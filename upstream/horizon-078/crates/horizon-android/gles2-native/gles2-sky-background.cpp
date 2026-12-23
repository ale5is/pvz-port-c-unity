#include "gles2-sky-background.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
#include <string>

namespace pavo {
namespace {

constexpr char kVertexShader[] = R"GLSL(
attribute vec2 a_position;
varying highp vec2 v_ndc;
void main() {
    v_ndc = a_position;
    gl_Position = vec4(a_position, 0.0, 1.0);
}
)GLSL";

constexpr char kPanoramaVertexShader[] = R"GLSL(
attribute vec3 a_position;
uniform mat4 u_view_proj;
varying mediump vec3 v_direction;
void main() {
    v_direction = a_position;
    gl_Position = u_view_proj * vec4(a_position, 1.0);
}
)GLSL";

constexpr char kPanoramaFragmentShader[] = R"GLSL(
precision mediump float;
uniform samplerCube u_panorama;
varying mediump vec3 v_direction;
void main() {
    gl_FragColor = textureCube(u_panorama, v_direction);
}
)GLSL";

constexpr GLfloat kPanoramaCubeVertices[] = {
    -1.0f, -1.0f,  1.0f,  -1.0f,  1.0f,  1.0f,   1.0f,  1.0f,  1.0f,
    -1.0f, -1.0f,  1.0f,   1.0f,  1.0f,  1.0f,   1.0f, -1.0f,  1.0f,
     1.0f, -1.0f,  1.0f,   1.0f,  1.0f,  1.0f,   1.0f,  1.0f, -1.0f,
     1.0f, -1.0f,  1.0f,   1.0f,  1.0f, -1.0f,   1.0f, -1.0f, -1.0f,
     1.0f, -1.0f, -1.0f,   1.0f,  1.0f, -1.0f,  -1.0f,  1.0f, -1.0f,
     1.0f, -1.0f, -1.0f,  -1.0f,  1.0f, -1.0f,  -1.0f, -1.0f, -1.0f,
    -1.0f, -1.0f, -1.0f,  -1.0f,  1.0f, -1.0f,  -1.0f,  1.0f,  1.0f,
    -1.0f, -1.0f, -1.0f,  -1.0f,  1.0f,  1.0f,  -1.0f, -1.0f,  1.0f,
    -1.0f,  1.0f,  1.0f,  -1.0f,  1.0f, -1.0f,   1.0f,  1.0f, -1.0f,
    -1.0f,  1.0f,  1.0f,   1.0f,  1.0f, -1.0f,   1.0f,  1.0f,  1.0f,
    -1.0f, -1.0f, -1.0f,  -1.0f, -1.0f,  1.0f,   1.0f, -1.0f,  1.0f,
    -1.0f, -1.0f, -1.0f,   1.0f, -1.0f,  1.0f,   1.0f, -1.0f, -1.0f,
};

// sunrise_weight_full is the exact Moller-Trumbore normal formulation in
// terrain.wgsl. Its sixteen triangle iterations are emitted with literal
// indices because GLES2 drivers need not support dynamically indexed uniform
// arrays. The fan itself is generated from gfx/sunrise_fan.rs on the CPU.
constexpr char kFragmentShaderPrefix[] = R"GLSL(
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
#error GLES2 sky background requires fragment highp precision
#endif
varying highp vec2 v_ndc;
uniform mat4 u_inverse_view;
uniform float u_aspect;
uniform float u_tan_half_fov;
uniform vec4 u_fog_color;
uniform vec3 u_sky_color;
uniform vec4 u_sunrise;
uniform vec4 u_sunrise_fan[32];
uniform float u_sky_fog_end;
uniform float u_cloud_fog_end;
uniform float u_dark_disc;
const float PI = 3.14159265;
float linear_fog(float d, float start, float end) {
    if (d <= start) return 0.0;
    if (d >= end) return 1.0;
    return (d - start) / (end - start);
}
vec2 disc_distance(vec3 d, float y) {
    if (d.y * y <= 0.0) return vec2(-1.0);
    vec3 p = d * (y / d.y);
    float h = length(p.xz);
    float phi = atan(p.z, p.x);
    float sector = PI / 4.0;
    float delta = phi - (floor(phi / sector) * sector + sector * 0.5);
    float edge = 512.0 * cos(sector * 0.5) / cos(delta);
    if (h > edge) return vec2(-1.0);
    float s = h / edge;
    float ay = abs(y);
    float rim = sqrt(512.0 * 512.0 + y * y);
    return vec2(ay + s * (rim - ay), ay + s * (512.0 - ay));
}
vec3 sky_fog(vec3 color, vec2 dist) {
    float f = max(linear_fog(dist.x, 0.0, u_sky_fog_end),
                  linear_fog(dist.y, u_sky_fog_end, u_cloud_fog_end));
    return mix(color, u_fog_color.rgb, f * u_fog_color.a);
}
float sunrise_weight(vec3 d) {
    if (u_sunrise.a <= 0.001) return 0.0;
    float best = 0.0;
    float k0 = dot(d, u_sunrise_fan[16].xyz);
)GLSL";

constexpr char kFragmentShaderSuffix[] = R"GLSL(
    return best;
}
vec3 view_ray(vec2 ndc) {
    return normalize((u_inverse_view * vec4(
        ndc.x * u_aspect * u_tan_half_fov,
        ndc.y * u_tan_half_fov, -1.0, 0.0)).xyz);
}
void main() {
    vec3 d = view_ray(v_ndc);
    if (u_dark_disc < 0.5) {
        vec3 color = u_fog_color.rgb;
        vec2 dist = disc_distance(d, 16.0);
        if (dist.x >= 0.0) color = sky_fog(u_sky_color, dist);
        float weight = sunrise_weight(d);
        if (weight > 0.0) color = mix(color, u_sunrise.rgb, weight * u_sunrise.a);
        gl_FragColor = vec4(color, 1.0);
    } else {
        vec2 dist = disc_distance(d, -4.0);
        if (dist.x < 0.0) discard;
        gl_FragColor = vec4(sky_fog(vec3(0.0), dist), 1.0);
    }
}
)GLSL";

std::string fragment_shader_source() {
    std::string source(kFragmentShaderPrefix);
    for (int i = 0; i < 16; ++i) {
        const int next = (i + 1) % 16;
        source += "    {\n";
        source += "        float k1 = dot(d, u_sunrise_fan[" + std::to_string(16 + next) + "].xyz);\n";
        source += "        vec4 triangle = u_sunrise_fan[" + std::to_string(i) + "];\n";
        source += "        if (k0 * triangle.w <= 0.0 && k1 * triangle.w >= 0.0) {\n";
        source += "            float apex = dot(d, triangle.xyz);\n";
        source += "            float s = apex + k1 - k0;\n";
        source += "            if (abs(s) >= 1e-6 && s * triangle.w > 0.0 && apex * s >= 0.0 && k1 * s >= 0.0 && k0 * s <= 0.0) best = max(best, apex / s);\n";
        source += "        }\n        k0 = k1;\n    }\n";
    }
    source += kFragmentShaderSuffix;
    return source;
}

GLuint compile_shader(GLenum type, const char* source, char* error, std::size_t error_size) {
    const GLuint shader = glCreateShader(type);
    if (!shader) {
        std::snprintf(error, error_size, "Could not allocate GLES2 sky shader");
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
        std::snprintf(error, error_size, "GLES2 sky shader compile failed: %.*s", int(length), log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

}  // namespace

bool Gles2SkyBackground::initialize() {
    if (program_ && vertex_buffer_) return true;
    error_[0] = '\0';
    while (glGetError() != GL_NO_ERROR) {}
    GLint fragment_uniforms = 0;
    glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &fragment_uniforms);
    if (fragment_uniforms < 48) {
        std::snprintf(error_, sizeof(error_),
            "Vanilla sky requires 48 fragment uniform vectors; GLES2 reports %d", fragment_uniforms);
        return false;
    }
    const std::string fragment_source = fragment_shader_source();
    const GLuint vertex = compile_shader(GL_VERTEX_SHADER, kVertexShader, error_, sizeof(error_));
    if (!vertex) return false;
    const GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, fragment_source.c_str(), error_, sizeof(error_));
    if (!fragment) {
        glDeleteShader(vertex);
        return false;
    }
    const GLuint program = glCreateProgram();
    if (!program) {
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        std::snprintf(error_, sizeof(error_), "Could not allocate GLES2 sky program");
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
        std::snprintf(error_, sizeof(error_), "GLES2 sky program link failed: %.*s", int(length), log);
        glDeleteProgram(program);
        return false;
    }
    const GLint inverse_view = glGetUniformLocation(program, "u_inverse_view");
    const GLint aspect = glGetUniformLocation(program, "u_aspect");
    const GLint tan_half_fov = glGetUniformLocation(program, "u_tan_half_fov");
    const GLint fog_color = glGetUniformLocation(program, "u_fog_color");
    const GLint sky_color = glGetUniformLocation(program, "u_sky_color");
    const GLint sunrise = glGetUniformLocation(program, "u_sunrise");
    const GLint sunrise_fan = glGetUniformLocation(program, "u_sunrise_fan[0]");
    const GLint sky_fog_end = glGetUniformLocation(program, "u_sky_fog_end");
    const GLint cloud_fog_end = glGetUniformLocation(program, "u_cloud_fog_end");
    const GLint dark_disc = glGetUniformLocation(program, "u_dark_disc");
    if (inverse_view < 0 || aspect < 0 || tan_half_fov < 0 ||
        fog_color < 0 || sky_color < 0 || sunrise < 0 || sunrise_fan < 0 ||
        sky_fog_end < 0 || cloud_fog_end < 0 || dark_disc < 0) {
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "GLES2 sky shader is missing a required uniform");
        return false;
    }
    const GLfloat quad[] = {-1.0f, -1.0f, 1.0f, -1.0f, -1.0f, 1.0f, 1.0f, 1.0f};
    GLuint buffer = 0;
    GLint previous_array_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    glGenBuffers(1, &buffer);
    glBindBuffer(GL_ARRAY_BUFFER, buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(quad), quad, GL_STATIC_DRAW);
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    const GLenum gl_error = glGetError();
    if (!buffer || gl_error != GL_NO_ERROR) {
        if (buffer) glDeleteBuffers(1, &buffer);
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "GLES2 sky geometry initialization failed (0x%x)", gl_error);
        return false;
    }
    program_ = program;
    vertex_buffer_ = buffer;
    inverse_view_ = inverse_view;
    aspect_ = aspect;
    tan_half_fov_ = tan_half_fov;
    fog_color_ = fog_color;
    sky_color_ = sky_color;
    sunrise_ = sunrise;
    sunrise_fan_ = sunrise_fan;
    sky_fog_end_ = sky_fog_end;
    cloud_fog_end_ = cloud_fog_end;
    dark_disc_ = dark_disc;
    error_[0] = '\0';
    return true;
}

bool Gles2SkyBackground::draw(const float inverse_view[16], float aspect, float tan_half_fov,
                              const float fog_color[4], const float sky_color[3],
                              const float sunrise[4], const float sunrise_fan[32][4],
                              float sky_fog_end, float cloud_fog_end, bool dark_disc) {
    if (!program_ || !vertex_buffer_ || !inverse_view || !fog_color || !sky_color ||
        !sunrise || !sunrise_fan || !std::isfinite(aspect) || aspect <= 0.0f ||
        !std::isfinite(tan_half_fov) || tan_half_fov <= 0.0f ||
        !std::isfinite(sky_fog_end) || sky_fog_end < 0.0f ||
        !std::isfinite(cloud_fog_end) || cloud_fog_end < 0.0f) {
        std::snprintf(error_, sizeof(error_), "Invalid or uninitialized GLES2 sky frame");
        return false;
    }
    const auto finite = [](const float* values, std::size_t count) {
        return std::all_of(values, values + count, [](float value) { return std::isfinite(value); });
    };
    if (!finite(inverse_view, 16) || !finite(fog_color, 4) || !finite(sky_color, 3) ||
        !finite(sunrise, 4) || !finite(&sunrise_fan[0][0], 32 * 4)) {
        std::snprintf(error_, sizeof(error_), "GLES2 sky frame contains non-finite values");
        return false;
    }
    while (glGetError() != GL_NO_ERROR) {}
    GLint viewport[4]{};
    glGetIntegerv(GL_VIEWPORT, viewport);
    if (viewport[2] <= 0 || viewport[3] <= 0) {
        std::snprintf(error_, sizeof(error_), "GLES2 sky pass requires a non-empty viewport");
        return false;
    }
    const GLboolean depth_enabled = glIsEnabled(GL_DEPTH_TEST);
    const GLboolean blend_enabled = glIsEnabled(GL_BLEND);
    const GLboolean cull_enabled = glIsEnabled(GL_CULL_FACE);
    const GLboolean scissor_enabled = glIsEnabled(GL_SCISSOR_TEST);
    GLboolean depth_mask = GL_TRUE;
    GLboolean color_mask[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    GLint depth_func = GL_LESS;
    GLint previous_program = 0;
    GLint previous_array_buffer = 0;
    GLint attribute_buffer = 0;
    GLint attribute_size = 4;
    GLint attribute_type = GL_FLOAT;
    GLint attribute_normalized = GL_FALSE;
    GLint attribute_stride = 0;
    GLint attribute_enabled = GL_FALSE;
    void* attribute_pointer = nullptr;
    glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask);
    glGetBooleanv(GL_COLOR_WRITEMASK, color_mask);
    glGetIntegerv(GL_DEPTH_FUNC, &depth_func);
    glGetIntegerv(GL_CURRENT_PROGRAM, &previous_program);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &attribute_buffer);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_SIZE, &attribute_size);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_TYPE, &attribute_type);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &attribute_normalized);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &attribute_stride);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &attribute_enabled);
    glGetVertexAttribPointerv(0, GL_VERTEX_ATTRIB_ARRAY_POINTER, &attribute_pointer);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthMask(GL_FALSE);
    glUseProgram(program_);
    glUniformMatrix4fv(inverse_view_, 1, GL_FALSE, inverse_view);
    glUniform1f(aspect_, aspect);
    glUniform1f(tan_half_fov_, tan_half_fov);
    glUniform4fv(fog_color_, 1, fog_color);
    glUniform3fv(sky_color_, 1, sky_color);
    glUniform4fv(sunrise_, 1, sunrise);
    glUniform4fv(sunrise_fan_, 32, &sunrise_fan[0][0]);
    glUniform1f(sky_fog_end_, sky_fog_end);
    glUniform1f(cloud_fog_end_, cloud_fog_end);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 2 * sizeof(float), nullptr);
    // One invocation is exactly one WGPU pass: false draws the sky background,
    // true draws only the dark disc. Runtime submits the disc after celestial
    // bodies and stars, preserving Horizon's pass order.
    glUniform1f(dark_disc_, dark_disc ? 1.0f : 0.0f);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    if (attribute_enabled) {
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(attribute_buffer));
        glVertexAttribPointer(0, attribute_size, static_cast<GLenum>(attribute_type),
            static_cast<GLboolean>(attribute_normalized), attribute_stride, attribute_pointer);
        glEnableVertexAttribArray(0);
    } else {
        glDisableVertexAttribArray(0);
    }
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    glUseProgram(static_cast<GLuint>(previous_program));
    glDepthFunc(static_cast<GLenum>(depth_func));
    glDepthMask(depth_mask);
    glColorMask(color_mask[0], color_mask[1], color_mask[2], color_mask[3]);
    if (depth_enabled) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
    if (blend_enabled) glEnable(GL_BLEND); else glDisable(GL_BLEND);
    if (cull_enabled) glEnable(GL_CULL_FACE); else glDisable(GL_CULL_FACE);
    if (scissor_enabled) glEnable(GL_SCISSOR_TEST); else glDisable(GL_SCISSOR_TEST);
    const GLenum gl_error = glGetError();
    if (gl_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 sky draw failed (0x%x)", gl_error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

bool Gles2SkyBackground::initialize_title_panorama() {
    if (panorama_program_ && panorama_vertex_buffer_ && panorama_texture_) return true;
    error_[0] = '\0';
    while (glGetError() != GL_NO_ERROR) {}
    GLint max_cube_size = 0;
    GLint texture_units = 0;
    GLint vertex_attributes = 0;
    glGetIntegerv(GL_MAX_CUBE_MAP_TEXTURE_SIZE, &max_cube_size);
    glGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &texture_units);
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &vertex_attributes);
    if (max_cube_size < 1 || texture_units < 1 || vertex_attributes < 1) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama requires cube maps, one fragment texture unit and one vertex attribute");
        return false;
    }
    const GLuint vertex = compile_shader(GL_VERTEX_SHADER, kPanoramaVertexShader, error_, sizeof(error_));
    if (!vertex) return false;
    const GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, kPanoramaFragmentShader, error_, sizeof(error_));
    if (!fragment) {
        glDeleteShader(vertex);
        return false;
    }
    const GLuint program = glCreateProgram();
    if (!program) {
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        std::snprintf(error_, sizeof(error_), "Could not allocate GLES2 title panorama program");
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
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama program link failed: %.*s", int(length), log);
        glDeleteProgram(program);
        return false;
    }
    const GLint view_proj = glGetUniformLocation(program, "u_view_proj");
    const GLint sampler = glGetUniformLocation(program, "u_panorama");
    if (view_proj < 0 || sampler < 0) {
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama shader is missing a required uniform");
        return false;
    }

    GLint previous_array_buffer = 0;
    GLint previous_active_texture = 0;
    GLint previous_cube_binding = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active_texture);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_CUBE_MAP, &previous_cube_binding);
    GLuint buffer = 0;
    GLuint texture = 0;
    glGenBuffers(1, &buffer);
    glBindBuffer(GL_ARRAY_BUFFER, buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(kPanoramaCubeVertices), kPanoramaCubeVertices, GL_STATIC_DRAW);
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_CUBE_MAP, texture);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    const GLenum gl_error = glGetError();
    glBindTexture(GL_TEXTURE_CUBE_MAP, static_cast<GLuint>(previous_cube_binding));
    glActiveTexture(static_cast<GLenum>(previous_active_texture));
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    if (!buffer || !texture || gl_error != GL_NO_ERROR) {
        if (buffer) glDeleteBuffers(1, &buffer);
        if (texture) glDeleteTextures(1, &texture);
        glDeleteProgram(program);
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama resource initialization failed (0x%x)", gl_error);
        return false;
    }
    panorama_program_ = program;
    panorama_vertex_buffer_ = buffer;
    panorama_texture_ = texture;
    panorama_view_proj_ = view_proj;
    panorama_sampler_ = sampler;
    panorama_ready_ = false;
    error_[0] = '\0';
    return true;
}

bool Gles2SkyBackground::set_title_panorama(std::uint32_t size, const std::uint8_t* rgba, std::size_t length) {
    if (!panorama_program_ || !panorama_texture_ || !rgba || size == 0) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama is not initialized or has empty input");
        return false;
    }
    GLint max_cube_size = 0;
    glGetIntegerv(GL_MAX_CUBE_MAP_TEXTURE_SIZE, &max_cube_size);
    if (max_cube_size < 1 || size > static_cast<std::uint32_t>(max_cube_size)) {
        std::snprintf(error_, sizeof(error_), "Title panorama face size %u exceeds GLES2 cube-map limit %d", size, max_cube_size);
        return false;
    }
    const std::size_t side = static_cast<std::size_t>(size);
    if (side > std::numeric_limits<std::size_t>::max() / side / 4u) {
        std::snprintf(error_, sizeof(error_), "Title panorama face byte count overflows size_t");
        return false;
    }
    const std::size_t face_bytes = side * side * 4u;
    if (face_bytes > std::numeric_limits<std::size_t>::max() / 6u || length != face_bytes * 6u) {
        std::snprintf(error_, sizeof(error_), "Title panorama pixel buffer must contain exactly six RGBA faces");
        return false;
    }
    while (glGetError() != GL_NO_ERROR) {}
    GLint previous_active_texture = 0;
    GLint previous_cube_binding = 0;
    GLint previous_unpack_alignment = 4;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active_texture);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_CUBE_MAP, &previous_cube_binding);
    glGetIntegerv(GL_UNPACK_ALIGNMENT, &previous_unpack_alignment);
    glBindTexture(GL_TEXTURE_CUBE_MAP, panorama_texture_);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    for (int face = 0; face < 6; ++face) {
        glTexImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, 0, GL_RGBA,
            static_cast<GLsizei>(size), static_cast<GLsizei>(size), 0, GL_RGBA,
            GL_UNSIGNED_BYTE, rgba + face_bytes * static_cast<std::size_t>(face));
    }
    const GLenum gl_error = glGetError();
    glPixelStorei(GL_UNPACK_ALIGNMENT, previous_unpack_alignment);
    glBindTexture(GL_TEXTURE_CUBE_MAP, static_cast<GLuint>(previous_cube_binding));
    glActiveTexture(static_cast<GLenum>(previous_active_texture));
    if (gl_error != GL_NO_ERROR) {
        panorama_ready_ = false;
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama upload failed (0x%x)", gl_error);
        return false;
    }
    panorama_ready_ = true;
    error_[0] = '\0';
    return true;
}

bool Gles2SkyBackground::draw_title_panorama(const float view_proj[16]) {
    if (!panorama_program_ || !panorama_vertex_buffer_ || !panorama_texture_ || !panorama_ready_ || !view_proj) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama draw requested before six faces were uploaded");
        return false;
    }
    if (!std::all_of(view_proj, view_proj + 16, [](float value) { return std::isfinite(value); })) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama matrix contains non-finite values");
        return false;
    }
    while (glGetError() != GL_NO_ERROR) {}
    GLint viewport[4]{};
    glGetIntegerv(GL_VIEWPORT, viewport);
    if (viewport[2] <= 0 || viewport[3] <= 0) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama requires a non-empty viewport");
        return false;
    }
    const GLboolean depth_enabled = glIsEnabled(GL_DEPTH_TEST);
    const GLboolean blend_enabled = glIsEnabled(GL_BLEND);
    const GLboolean cull_enabled = glIsEnabled(GL_CULL_FACE);
    const GLboolean scissor_enabled = glIsEnabled(GL_SCISSOR_TEST);
    GLboolean depth_mask = GL_TRUE;
    GLboolean color_mask[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    GLint depth_func = GL_LESS;
    GLint previous_program = 0;
    GLint previous_array_buffer = 0;
    GLint previous_active_texture = 0;
    GLint previous_cube_binding = 0;
    GLint attribute_buffer = 0;
    GLint attribute_size = 4;
    GLint attribute_type = GL_FLOAT;
    GLint attribute_normalized = GL_FALSE;
    GLint attribute_stride = 0;
    GLint attribute_enabled = GL_FALSE;
    void* attribute_pointer = nullptr;
    glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask);
    glGetBooleanv(GL_COLOR_WRITEMASK, color_mask);
    glGetIntegerv(GL_DEPTH_FUNC, &depth_func);
    glGetIntegerv(GL_CURRENT_PROGRAM, &previous_program);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_array_buffer);
    glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active_texture);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_CUBE_MAP, &previous_cube_binding);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &attribute_buffer);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_SIZE, &attribute_size);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_TYPE, &attribute_type);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &attribute_normalized);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &attribute_stride);
    glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &attribute_enabled);
    glGetVertexAttribPointerv(0, GL_VERTEX_ATTRIB_ARRAY_POINTER, &attribute_pointer);

    glDisable(GL_DEPTH_TEST);
    glDisable(GL_BLEND);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthMask(GL_FALSE);
    glUseProgram(panorama_program_);
    glUniformMatrix4fv(panorama_view_proj_, 1, GL_FALSE, view_proj);
    glUniform1i(panorama_sampler_, 0);
    glBindTexture(GL_TEXTURE_CUBE_MAP, panorama_texture_);
    glBindBuffer(GL_ARRAY_BUFFER, panorama_vertex_buffer_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 3 * sizeof(float), nullptr);
    glDrawArrays(GL_TRIANGLES, 0, 36);

    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(attribute_buffer));
    glVertexAttribPointer(0, attribute_size, static_cast<GLenum>(attribute_type),
        static_cast<GLboolean>(attribute_normalized), attribute_stride, attribute_pointer);
    if (attribute_enabled) glEnableVertexAttribArray(0); else glDisableVertexAttribArray(0);
    glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(previous_array_buffer));
    glBindTexture(GL_TEXTURE_CUBE_MAP, static_cast<GLuint>(previous_cube_binding));
    glActiveTexture(static_cast<GLenum>(previous_active_texture));
    glUseProgram(static_cast<GLuint>(previous_program));
    glDepthFunc(static_cast<GLenum>(depth_func));
    glDepthMask(depth_mask);
    glColorMask(color_mask[0], color_mask[1], color_mask[2], color_mask[3]);
    if (depth_enabled) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
    if (blend_enabled) glEnable(GL_BLEND); else glDisable(GL_BLEND);
    if (cull_enabled) glEnable(GL_CULL_FACE); else glDisable(GL_CULL_FACE);
    if (scissor_enabled) glEnable(GL_SCISSOR_TEST); else glDisable(GL_SCISSOR_TEST);
    const GLenum gl_error = glGetError();
    if (gl_error != GL_NO_ERROR) {
        std::snprintf(error_, sizeof(error_), "GLES2 title panorama draw failed (0x%x)", gl_error);
        return false;
    }
    error_[0] = '\0';
    return true;
}

void Gles2SkyBackground::abandon_context() noexcept {
    program_ = 0;
    vertex_buffer_ = 0;
    panorama_program_ = 0;
    panorama_vertex_buffer_ = 0;
    panorama_texture_ = 0;
    panorama_view_proj_ = -1;
    panorama_sampler_ = -1;
    panorama_ready_ = false;
}

void Gles2SkyBackground::release() {
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (program_) glDeleteProgram(program_);
    if (panorama_vertex_buffer_) glDeleteBuffers(1, &panorama_vertex_buffer_);
    if (panorama_texture_) glDeleteTextures(1, &panorama_texture_);
    if (panorama_program_) glDeleteProgram(panorama_program_);
    vertex_buffer_ = 0;
    program_ = 0;
    panorama_vertex_buffer_ = 0;
    panorama_texture_ = 0;
    panorama_program_ = 0;
    panorama_view_proj_ = -1;
    panorama_sampler_ = -1;
    panorama_ready_ = false;
}

}  // namespace pavo
