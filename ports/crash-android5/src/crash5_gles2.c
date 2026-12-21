#include "crash5_gles2.h"

#include <GLES2/gl2.h>
#include <android/log.h>
#include <stddef.h>

#define LOG_TAG "CrashAndroid5GLES2"
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

static const char vertex_shader_source[] =
  "attribute vec2 a_position;\n"
  "attribute vec4 a_color;\n"
  "varying vec4 v_color;\n"
  "void main() {\n"
  "  gl_Position = vec4(a_position, 0.0, 1.0);\n"
  "  v_color = a_color;\n"
  "}\n";

static const char fragment_shader_source[] =
  "precision mediump float;\n"
  "varying vec4 v_color;\n"
  "void main() {\n"
  "  gl_FragColor = v_color;\n"
  "}\n";

static GLuint program;
static GLint position_location = -1;
static GLint color_location = -1;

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
      GLsizei written;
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

int crash5_gles2_init(void)
{
  GLuint vertex_shader;
  GLuint fragment_shader;
  GLint linked;
  GLint log_length;

  if (program != 0) {
    return 1;
  }

  vertex_shader = compile_shader(GL_VERTEX_SHADER, vertex_shader_source);
  if (vertex_shader == 0) {
    return 0;
  }

  fragment_shader = compile_shader(GL_FRAGMENT_SHADER, fragment_shader_source);
  if (fragment_shader == 0) {
    glDeleteShader(vertex_shader);
    return 0;
  }

  program = glCreateProgram();
  if (program == 0) {
    LOGE("glCreateProgram failed");
    glDeleteShader(vertex_shader);
    glDeleteShader(fragment_shader);
    return 0;
  }

  glAttachShader(program, vertex_shader);
  glAttachShader(program, fragment_shader);
  glBindAttribLocation(program, 0, "a_position");
  glBindAttribLocation(program, 1, "a_color");
  glLinkProgram(program);
  glGetProgramiv(program, GL_LINK_STATUS, &linked);

  glDeleteShader(vertex_shader);
  glDeleteShader(fragment_shader);

  if (!linked) {
    log_length = 0;
    glGetProgramiv(program, GL_INFO_LOG_LENGTH, &log_length);
    if (log_length > 1) {
      char log_buffer[1024];
      GLsizei written;
      GLsizei capacity = (GLsizei)(sizeof(log_buffer) - 1);
      if (log_length < capacity) {
        capacity = (GLsizei)log_length;
      }
      glGetProgramInfoLog(program, capacity, &written, log_buffer);
      log_buffer[written >= 0 && written < (GLsizei)sizeof(log_buffer)
        ? written : (GLsizei)sizeof(log_buffer) - 1] = '\0';
      LOGE("program link failed: %s", log_buffer);
    } else {
      LOGE("program link failed without an info log");
    }
    glDeleteProgram(program);
    program = 0;
    return 0;
  }

  position_location = glGetAttribLocation(program, "a_position");
  color_location = glGetAttribLocation(program, "a_color");
  if (position_location < 0 || color_location < 0) {
    LOGE("required shader attributes were optimized out or not linked");
    glDeleteProgram(program);
    program = 0;
    position_location = -1;
    color_location = -1;
    return 0;
  }

  return glGetError() == GL_NO_ERROR;
}

void crash5_gles2_resize(int width, int height)
{
  if (width > 0 && height > 0) {
    glViewport(0, 0, width, height);
  }
}

void crash5_gles2_clear(float red, float green, float blue, float alpha)
{
  glClearColor(red, green, blue, alpha);
  glClear(GL_COLOR_BUFFER_BIT);
}

int crash5_gles2_draw_triangles(const crash5_vertex *vertices, int vertex_count)
{
  if (program == 0 || vertices == NULL || vertex_count <= 0
      || (vertex_count % 3) != 0) {
    return 0;
  }

  glUseProgram(program);
  glEnableVertexAttribArray((GLuint)position_location);
  glEnableVertexAttribArray((GLuint)color_location);
  glVertexAttribPointer((GLuint)position_location, 2, GL_FLOAT, GL_FALSE,
    (GLsizei)sizeof(crash5_vertex), &vertices[0].x);
  glVertexAttribPointer((GLuint)color_location, 4, GL_UNSIGNED_BYTE, GL_TRUE,
    (GLsizei)sizeof(crash5_vertex), vertices[0].rgba);
  glDrawArrays(GL_TRIANGLES, 0, (GLsizei)vertex_count);
  glDisableVertexAttribArray((GLuint)color_location);
  glDisableVertexAttribArray((GLuint)position_location);

  return glGetError() == GL_NO_ERROR;
}

void crash5_gles2_shutdown(void)
{
  if (program != 0) {
    glDeleteProgram(program);
    program = 0;
  }
  position_location = -1;
  color_location = -1;
}
