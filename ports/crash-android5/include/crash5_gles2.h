#ifndef CRASH5_GLES2_H
#define CRASH5_GLES2_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct crash5_vertex {
  float x;
  float y;
  uint8_t rgba[4];
} crash5_vertex;

/* All functions except shutdown are safe only with the owning EGL context current. */
int crash5_gles2_init(void);
void crash5_gles2_resize(int width, int height);
void crash5_gles2_clear(float red, float green, float blue, float alpha);
int crash5_gles2_draw_triangles(const crash5_vertex *vertices, int vertex_count);
void crash5_gles2_shutdown(void);

#ifdef __cplusplus
}
#endif

#endif
