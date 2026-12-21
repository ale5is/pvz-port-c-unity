#ifndef CRASH5_GLES2_H
#define CRASH5_GLES2_H

#include <stdint.h>

#if defined(__GNUC__)
#define CRASH5_API __attribute__((visibility("default")))
#else
#define CRASH5_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct crash5_vertex {
  float x;
  float y;
  uint8_t rgba[4];
} crash5_vertex;

/* All functions except shutdown are safe only with the owning EGL context current. */
CRASH5_API int crash5_gles2_init(void);
CRASH5_API void crash5_gles2_resize(int width, int height);
CRASH5_API void crash5_gles2_clear(float red, float green, float blue, float alpha);
CRASH5_API int crash5_gles2_draw_triangles(const crash5_vertex *vertices, int vertex_count);
CRASH5_API void crash5_gles2_shutdown(void);

#ifdef __cplusplus
}
#endif

#endif
