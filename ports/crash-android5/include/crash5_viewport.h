#ifndef CRASH5_VIEWPORT_H
#define CRASH5_VIEWPORT_H

#include <stdint.h>

typedef struct crash5_viewport {
  int x;
  int y;
  int width;
  int height;
} crash5_viewport;

/* Largest centered 4:3 viewport that fits in the surface. */
static inline crash5_viewport crash5_fit_viewport(int surface_width,
  int surface_height)
{
  crash5_viewport result = {0, 0, 0, 0};
  int64_t scaled_width;
  int64_t scaled_height;

  if (surface_width <= 0 || surface_height <= 0) {
    return result;
  }

  scaled_width = (int64_t)surface_height * 4;
  scaled_height = (int64_t)surface_width * 3;

  if (scaled_width > (int64_t)surface_width * 3) {
    result.width = (int)((int64_t)surface_height * 4 / 3);
    result.height = surface_height;
    result.x = (surface_width - result.width) / 2;
  } else {
    result.width = surface_width;
    result.height = (int)((int64_t)surface_width * 3 / 4);
    result.y = (surface_height - result.height) / 2;
  }

  return result;
}

#endif
