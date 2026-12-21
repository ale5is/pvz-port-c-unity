#ifndef CRASH5_GLES2_H
#define CRASH5_GLES2_H

#include <stdint.h>

#if defined(__GNUC__)
#define CRASH5_API __attribute__((visibility("default")))
#else
#define CRASH5_API
#endif

#define CRASH5_VRAM_WIDTH 1024
#define CRASH5_VRAM_HEIGHT 512

#ifdef __cplusplus
extern "C" {
#endif

typedef struct crash5_vertex {
  float x;
  float y;
  uint8_t rgba[4];
} crash5_vertex;

/* Call GL functions only while the owning EGL context is current. */
CRASH5_API int crash5_gles2_init(void);
CRASH5_API void crash5_gles2_resize(int width, int height);
CRASH5_API void crash5_gles2_clear(float red, float green, float blue, float alpha);
CRASH5_API int crash5_gles2_draw_triangles(const crash5_vertex *vertices, int vertex_count);

/*
 * Present a PS1 1024x512 VRAM snapshot. Caller must keep it stable for the
 * duration of this call; do not pass an unlocked cross-thread snapshot pointer.
 * PS1 pixels use R5:G5:B5:STP bit
 * ordering (R in bits 0..4, G in 5..9, B in 10..14, STP in bit 15).
 * The GLES2 upload path converts to RGB 5:6:5 and discards STP. display_x/y/
 * width/height select the visible PS1 display rectangle.
 */
CRASH5_API int crash5_gles2_present_vram(const uint16_t *vram,
  int display_x, int display_y, int display_width, int display_height);
/* Present a tightly packed display-rectangle copy at VRAM origin. The caller
 * must copy it under the source GPU's snapshot mutex and release that mutex
 * before calling this function. */
CRASH5_API int crash5_gles2_present_rect(const uint16_t *pixels,
  int width, int height);
/* Present tightly packed little-endian 0xAARRGGBB pixels (BGRA bytes). */
CRASH5_API int crash5_gles2_present_argb8888(const uint32_t *pixels,
  int width, int height);

CRASH5_API void crash5_gles2_shutdown(void);
/* Reset CPU-side handles after EGL destroys the owning context; makes no GL calls. */
CRASH5_API void crash5_gles2_context_lost(void);

#ifdef __cplusplus
}
#endif

#endif
