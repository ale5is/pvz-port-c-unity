#include "crash5_gles2.h"
#include "crash5_pixel.h"
#include "crash5_viewport.h"

#include <GLES2/gl2.h>
#include <android/log.h>
#include <stddef.h>
#include <stdlib.h>

#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__) \
    && __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "ARGB8888 GLES2 frame presenter requires little-endian pixel memory"
#endif

#define LOG_TAG "CrashAndroid5GLES2"
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

static const char color_vertex_shader[] =
  "attribute vec2 a_position;\n"
  "attribute vec4 a_color;\n"
  "varying vec4 v_color;\n"
  "void main() {\n"
  "  gl_Position = vec4(a_position, 0.0, 1.0);\n"
  "  v_color = a_color;\n"
  "}\n";

static const char color_fragment_shader[] =
  "precision mediump float;\n"
  "varying vec4 v_color;\n"
  "void main() {\n"
  "  gl_FragColor = v_color;\n"
  "}\n";

static const char vram_vertex_shader[] =
  "attribute vec2 a_position;\n"
  "attribute vec2 a_uv;\n"
  "varying vec2 v_uv;\n"
  "void main() {\n"
  "  gl_Position = vec4(a_position, 0.0, 1.0);\n"
  "  v_uv = a_uv;\n"
  "}\n";

static const char vram_fragment_shader[] =
  "precision mediump float;\n"
  "varying vec2 v_uv;\n"
  "uniform sampler2D u_vram;\n"
  "uniform vec4 u_region;\n"
  "uniform float u_bgra;\n"
  "void main() {\n"
  "  vec2 uv = u_region.xy + v_uv * u_region.zw;\n"
  "  vec4 color = texture2D(u_vram, uv);\n"
  "  if (u_bgra > 0.5) color = color.bgra;\n"
  "  gl_FragColor = color;\n"
  "}\n";

static const GLfloat vram_quad[] = {
  -1.0f,  1.0f, 0.0f, 0.0f,
  -1.0f, -1.0f, 0.0f, 1.0f,
   1.0f,  1.0f, 1.0f, 0.0f,
   1.0f, -1.0f, 1.0f, 1.0f
};

static GLuint color_program;
static GLint color_position_location = -1;
static GLint color_location = -1;

static GLuint vram_program;
static GLint vram_position_location = -1;
static GLint vram_uv_location = -1;
static GLint vram_sampler_location = -1;
static GLint vram_region_location = -1;
static GLint vram_bgra_location = -1;
static GLuint vram_texture;
static GLuint frame_texture;
static int frame_texture_width;
static int frame_texture_height;
static GLuint vram_vbo;
static uint16_t *vram_upload;

static GLuint compile_shader(GLenum type, const char *source)
{
  GLuint shader;
  GLint compiled;
  GLint log_length;

  shader = glCreateShader(type);
  if (shader == 0) {
    LOGE("glCreateShader failed (type=%u)", (unsigned)type);
    return 0;
  }

  glShaderSource(shader, 1, &source, NULL);
  glCompileShader(shader);
  glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
  if (!compiled) {
    log_length = 0;
    glGetShaderiv(shader, GL_INFO_LOG_LENGTH, &log_length);
    if (log_length > 1) {
      char log_buffer[1024];
      GLsizei written = 0;
      GLsizei capacity = (GLsizei)(sizeof(log_buffer) - 1);
      if (log_length < capacity) {
        capacity = (GLsizei)log_length;
      }
      glGetShaderInfoLog(shader, capacity, &written, log_buffer);
      log_buffer[written >= 0 && written < (GLsizei)sizeof(log_buffer)
        ? written : (GLsizei)sizeof(log_buffer) - 1] = '\0';
      LOGE("shader compile failed: %s", log_buffer);
    } else {
      LOGE("shader compile failed without an info log");
    }
    glDeleteShader(shader);
    return 0;
  }

  return shader;
}

static GLuint link_program(const char *vertex_source, const char *fragment_source,
  const char *first_attribute, const char *second_attribute)
{
  GLuint vertex_shader;
  GLuint fragment_shader;
  GLuint linked_program;
  GLint linked;
  GLint log_length;

  vertex_shader = compile_shader(GL_VERTEX_SHADER, vertex_source);
  if (vertex_shader == 0) {
    return 0;
  }

  fragment_shader = compile_shader(GL_FRAGMENT_SHADER, fragment_source);
  if (fragment_shader == 0) {
    glDeleteShader(vertex_shader);
    return 0;
  }

  linked_program = glCreateProgram();
  if (linked_program == 0) {
    LOGE("glCreateProgram failed");
    glDeleteShader(vertex_shader);
    glDeleteShader(fragment_shader);
    return 0;
  }

  glAttachShader(linked_program, vertex_shader);
  glAttachShader(linked_program, fragment_shader);
  glBindAttribLocation(linked_program, 0, first_attribute);
  glBindAttribLocation(linked_program, 1, second_attribute);
  glLinkProgram(linked_program);
  glGetProgramiv(linked_program, GL_LINK_STATUS, &linked);

  glDeleteShader(vertex_shader);
  glDeleteShader(fragment_shader);

  if (!linked) {
    log_length = 0;
    glGetProgramiv(linked_program, GL_INFO_LOG_LENGTH, &log_length);
    if (log_length > 1) {
      char log_buffer[1024];
      GLsizei written = 0;
      GLsizei capacity = (GLsizei)(sizeof(log_buffer) - 1);
      if (log_length < capacity) {
        capacity = (GLsizei)log_length;
      }
      glGetProgramInfoLog(linked_program, capacity, &written, log_buffer);
      log_buffer[written >= 0 && written < (GLsizei)sizeof(log_buffer)
        ? written : (GLsizei)sizeof(log_buffer) - 1] = '\0';
      LOGE("program link failed: %s", log_buffer);
    } else {
      LOGE("program link failed without an info log");
    }
    glDeleteProgram(linked_program);
    return 0;
  }

  return linked_program;
}

static void release_vram_resources(void)
{
  if (vram_vbo != 0) {
    glDeleteBuffers(1, &vram_vbo);
    vram_vbo = 0;
  }
  if (vram_texture != 0) {
    glDeleteTextures(1, &vram_texture);
    vram_texture = 0;
  }
  if (frame_texture != 0) {
    glDeleteTextures(1, &frame_texture);
    frame_texture = 0;
  }
  frame_texture_width = 0;
  frame_texture_height = 0;
  free(vram_upload);
  vram_upload = NULL;
  if (vram_program != 0) {
    glDeleteProgram(vram_program);
    vram_program = 0;
  }
  vram_position_location = -1;
  vram_uv_location = -1;
  vram_sampler_location = -1;
  vram_region_location = -1;
  vram_bgra_location = -1;
}

int crash5_gles2_init(void)
{
  GLint max_texture_size;

  if (color_program != 0 && vram_program != 0 && vram_texture != 0
      && vram_vbo != 0 && vram_upload != NULL) {
    return 1;
  }

  /* Do not report an unrelated caller error as a probe initialization error. */
  while (glGetError() != GL_NO_ERROR) {
  }

  color_program = link_program(color_vertex_shader, color_fragment_shader,
    "a_position", "a_color");
  if (color_program == 0) {
    return 0;
  }

  color_position_location = glGetAttribLocation(color_program, "a_position");
  color_location = glGetAttribLocation(color_program, "a_color");
  if (color_position_location < 0 || color_location < 0) {
    LOGE("required color shader attributes were not linked");
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  vram_program = link_program(vram_vertex_shader, vram_fragment_shader,
    "a_position", "a_uv");
  if (vram_program == 0) {
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  vram_position_location = glGetAttribLocation(vram_program, "a_position");
  vram_uv_location = glGetAttribLocation(vram_program, "a_uv");
  vram_sampler_location = glGetUniformLocation(vram_program, "u_vram");
  vram_region_location = glGetUniformLocation(vram_program, "u_region");
  vram_bgra_location = glGetUniformLocation(vram_program, "u_bgra");
  if (vram_position_location < 0 || vram_uv_location < 0
      || vram_sampler_location < 0 || vram_region_location < 0
      || vram_bgra_location < 0) {
    LOGE("required VRAM shader inputs were not linked");
    release_vram_resources();
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture_size);
  if (max_texture_size < CRASH5_VRAM_WIDTH || max_texture_size < CRASH5_VRAM_HEIGHT) {
    LOGE("GLES2 texture limit %d is below PS1 VRAM size", max_texture_size);
    release_vram_resources();
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  vram_upload = (uint16_t *)malloc(
    CRASH5_VRAM_WIDTH * CRASH5_VRAM_HEIGHT * sizeof(uint16_t));
  if (vram_upload == NULL) {
    LOGE("could not allocate PS1 VRAM upload buffer");
    release_vram_resources();
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  glGenTextures(1, &vram_texture);
  glBindTexture(GL_TEXTURE_2D, vram_texture);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
  glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
  glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB,
    CRASH5_VRAM_WIDTH, CRASH5_VRAM_HEIGHT, 0,
    GL_RGB, GL_UNSIGNED_SHORT_5_6_5, NULL);

  glGenBuffers(1, &vram_vbo);
  glBindBuffer(GL_ARRAY_BUFFER, vram_vbo);
  glBufferData(GL_ARRAY_BUFFER, sizeof(vram_quad), vram_quad, GL_STATIC_DRAW);
  glBindBuffer(GL_ARRAY_BUFFER, 0);
  glBindTexture(GL_TEXTURE_2D, 0);

  if (glGetError() != GL_NO_ERROR) {
    LOGE("GLES2 VRAM texture/buffer initialization failed");
    release_vram_resources();
    glDeleteProgram(color_program);
    color_program = 0;
    return 0;
  }

  return 1;
}

void crash5_gles2_resize(int width, int height)
{
  const crash5_viewport viewport = crash5_fit_viewport(width, height);
  if (viewport.width > 0 && viewport.height > 0) {
    glViewport(viewport.x, viewport.y, viewport.width, viewport.height);
  }
}

void crash5_gles2_clear(float red, float green, float blue, float alpha)
{
  glDisable(GL_SCISSOR_TEST);
  glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
  glClearColor(red, green, blue, alpha);
  glClear(GL_COLOR_BUFFER_BIT);
}

int crash5_gles2_draw_triangles(const crash5_vertex *vertices, int vertex_count)
{
  if (color_program == 0 || vertices == NULL || vertex_count <= 0
      || (vertex_count % 3) != 0) {
    return 0;
  }

  glBindBuffer(GL_ARRAY_BUFFER, 0);
  glUseProgram(color_program);
  glEnableVertexAttribArray((GLuint)color_position_location);
  glEnableVertexAttribArray((GLuint)color_location);
  glVertexAttribPointer((GLuint)color_position_location, 2, GL_FLOAT, GL_FALSE,
    (GLsizei)sizeof(crash5_vertex), &vertices[0].x);
  glVertexAttribPointer((GLuint)color_location, 4, GL_UNSIGNED_BYTE, GL_TRUE,
    (GLsizei)sizeof(crash5_vertex), vertices[0].rgba);
  glDrawArrays(GL_TRIANGLES, 0, (GLsizei)vertex_count);
  glDisableVertexAttribArray((GLuint)color_location);
  glDisableVertexAttribArray((GLuint)color_position_location);

  return glGetError() == GL_NO_ERROR;
}

static int present_rect_internal(const uint16_t *source,
  size_t source_stride, size_t source_x, size_t source_y,
  int texture_x, int texture_y, int width, int height)
{
  if (vram_program == 0 || vram_texture == 0 || vram_vbo == 0
      || vram_upload == NULL || source == NULL
      || width <= 0 || height <= 0
      || texture_x < 0 || texture_y < 0
      || texture_x > CRASH5_VRAM_WIDTH - width
      || texture_y > CRASH5_VRAM_HEIGHT - height) {
    return 0;
  }

  crash5_convert_ps1_vram_rect(source, vram_upload, source_stride,
    source_x, source_y, (size_t)width, (size_t)height);

  glDisable(GL_BLEND);
  glDisable(GL_DEPTH_TEST);
  glDisable(GL_CULL_FACE);
  glDisable(GL_SCISSOR_TEST);
  glDisable(GL_DITHER);
  glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
  glActiveTexture(GL_TEXTURE0);
  glBindTexture(GL_TEXTURE_2D, vram_texture);
  glPixelStorei(GL_UNPACK_ALIGNMENT, 2);
  glTexSubImage2D(GL_TEXTURE_2D, 0, texture_x, texture_y,
    width, height, GL_RGB, GL_UNSIGNED_SHORT_5_6_5, vram_upload);

  glUseProgram(vram_program);
  glUniform1i(vram_sampler_location, 0);
  glUniform1f(vram_bgra_location, 0.0f);
  glUniform4f(vram_region_location,
    (GLfloat)texture_x / (GLfloat)CRASH5_VRAM_WIDTH,
    (GLfloat)texture_y / (GLfloat)CRASH5_VRAM_HEIGHT,
    (GLfloat)width / (GLfloat)CRASH5_VRAM_WIDTH,
    (GLfloat)height / (GLfloat)CRASH5_VRAM_HEIGHT);

  glBindBuffer(GL_ARRAY_BUFFER, vram_vbo);
  glEnableVertexAttribArray((GLuint)vram_position_location);
  glEnableVertexAttribArray((GLuint)vram_uv_location);
  glVertexAttribPointer((GLuint)vram_position_location, 2, GL_FLOAT, GL_FALSE,
    4 * (GLsizei)sizeof(GLfloat), (const void *)0);
  glVertexAttribPointer((GLuint)vram_uv_location, 2, GL_FLOAT, GL_FALSE,
    4 * (GLsizei)sizeof(GLfloat), (const void *)(uintptr_t)(2u * sizeof(GLfloat)));
  glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
  glDisableVertexAttribArray((GLuint)vram_uv_location);
  glDisableVertexAttribArray((GLuint)vram_position_location);
  glBindBuffer(GL_ARRAY_BUFFER, 0);
  glBindTexture(GL_TEXTURE_2D, 0);

  return glGetError() == GL_NO_ERROR;
}

int crash5_gles2_present_vram(const uint16_t *vram,
  int display_x, int display_y, int display_width, int display_height)
{
  if (vram == NULL || display_x < 0 || display_y < 0
      || display_width <= 0 || display_height <= 0
      || display_x > CRASH5_VRAM_WIDTH - display_width
      || display_y > CRASH5_VRAM_HEIGHT - display_height) {
    return 0;
  }

  return present_rect_internal(vram, CRASH5_VRAM_WIDTH,
    (size_t)display_x, (size_t)display_y,
    display_x, display_y, display_width, display_height);
}

int crash5_gles2_present_rect(const uint16_t *pixels, int width, int height)
{
  if (pixels == NULL || width <= 0 || height <= 0
      || width > CRASH5_VRAM_WIDTH || height > CRASH5_VRAM_HEIGHT) {
    return 0;
  }

  return present_rect_internal(pixels, (size_t)width, 0, 0,
    0, 0, width, height);
}



int crash5_gles2_present_argb8888(const uint32_t *pixels, int width, int height)
{
  if (vram_program == 0 || vram_vbo == 0 || pixels == NULL
      || width <= 0 || height <= 0
      || width > CRASH5_VRAM_WIDTH || height > CRASH5_VRAM_HEIGHT) {
    return 0;
  }

  glDisable(GL_BLEND);
  glDisable(GL_DEPTH_TEST);
  glDisable(GL_CULL_FACE);
  glDisable(GL_SCISSOR_TEST);
  glDisable(GL_DITHER);
  glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
  glActiveTexture(GL_TEXTURE0);

  if (frame_texture == 0) {
    glGenTextures(1, &frame_texture);
    if (frame_texture == 0) {
      LOGE("could not allocate ARGB8888 frame texture");
      return 0;
    }
    glBindTexture(GL_TEXTURE_2D, frame_texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
  } else {
    glBindTexture(GL_TEXTURE_2D, frame_texture);
  }

  if (frame_texture_width != width || frame_texture_height != height) {
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0,
      GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    if (glGetError() != GL_NO_ERROR) {
      LOGE("ARGB8888 frame texture allocation failed");
      glBindTexture(GL_TEXTURE_2D, 0);
      return 0;
    }
    frame_texture_width = width;
    frame_texture_height = height;
  }

  /* On little-endian Android, 0xAARRGGBB uint32 pixels are BGRA bytes.
   * The fragment shader swaps B/R after sampling the GLES2 RGBA upload.
   */
  glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
  glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, width, height,
    GL_RGBA, GL_UNSIGNED_BYTE, pixels);

  glUseProgram(vram_program);
  glUniform1i(vram_sampler_location, 0);
  glUniform1f(vram_bgra_location, 1.0f);
  glUniform4f(vram_region_location, 0.0f, 0.0f, 1.0f, 1.0f);

  glBindBuffer(GL_ARRAY_BUFFER, vram_vbo);
  glEnableVertexAttribArray((GLuint)vram_position_location);
  glEnableVertexAttribArray((GLuint)vram_uv_location);
  glVertexAttribPointer((GLuint)vram_position_location, 2, GL_FLOAT, GL_FALSE,
    4 * (GLsizei)sizeof(GLfloat), (const void *)0);
  glVertexAttribPointer((GLuint)vram_uv_location, 2, GL_FLOAT, GL_FALSE,
    4 * (GLsizei)sizeof(GLfloat), (const void *)(uintptr_t)(2u * sizeof(GLfloat)));
  glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
  glDisableVertexAttribArray((GLuint)vram_uv_location);
  glDisableVertexAttribArray((GLuint)vram_position_location);
  glBindBuffer(GL_ARRAY_BUFFER, 0);
  glBindTexture(GL_TEXTURE_2D, 0);

  return glGetError() == GL_NO_ERROR;
}

void crash5_gles2_context_lost(void)
{
  /*
   * EGL has already destroyed the old context. GL object names are invalid,
   * so do not call glDelete* here; only release host memory and reset handles.
   */
  free(vram_upload);
  vram_upload = NULL;
  color_program = 0;
  color_position_location = -1;
  color_location = -1;
  vram_program = 0;
  vram_position_location = -1;
  vram_uv_location = -1;
  vram_sampler_location = -1;
  vram_region_location = -1;
  vram_bgra_location = -1;
  vram_texture = 0;
  frame_texture = 0;
  frame_texture_width = 0;
  frame_texture_height = 0;
  vram_vbo = 0;
}

void crash5_gles2_shutdown(void)
{
  release_vram_resources();
  if (color_program != 0) {
    glDeleteProgram(color_program);
    color_program = 0;
  }
  color_position_location = -1;
  color_location = -1;
}
