#ifndef CRASH5_DISPLAY_H
#define CRASH5_DISPLAY_H

#include <stdint.h>

/*
 * Mirror the PS1Recomp renderer's GPUSTAT display-mode contract:
 * before GP1(08h), use a safe 320x240 default; after GP1(08h), derive
 * 256/320/368/512/640 x 240/480 from GPUSTAT.
 */
static inline void crash5_ps1_display_dimensions(uint32_t gpustat,
  int display_mode_set, int *width, int *height)
{
  uint32_t horizontal_resolution;

  if (width == 0 || height == 0) {
    return;
  }

  if (!display_mode_set) {
    *width = 320;
    *height = 240;
    return;
  }

  *height = (gpustat & (1u << 20)) ? 480 : 240;
  if (gpustat & (1u << 16)) {
    *width = 368;
    return;
  }

  horizontal_resolution = (gpustat >> 17) & 3u;
  switch (horizontal_resolution) {
    case 0: *width = 256; break;
    case 1: *width = 320; break;
    case 2: *width = 512; break;
    default: *width = 640; break;
  }
}

#endif
