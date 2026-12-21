#ifndef CRASH5_PIXEL_H
#define CRASH5_PIXEL_H

#include <stdint.h>

/*
 * Convert PS1 VRAM 1:5:5:5 (R in bits 0..4, G in 5..9, B in 10..14,
 * STP in bit 15) to GLES2 RGBA 5:5:5:1 (R in 11..15, G in 6..10,
 * B in 1..5, A in bit 0). The final display image is always opaque;
 * PS1 STP is a blending attribute, not framebuffer output alpha.
 */
static inline uint16_t crash5_ps1_pixel_to_rgba5551(uint16_t pixel)
{
  const uint16_t red = (uint16_t)(pixel & 0x1Fu);
  const uint16_t green = (uint16_t)((pixel >> 5) & 0x1Fu);
  const uint16_t blue = (uint16_t)((pixel >> 10) & 0x1Fu);

  return (uint16_t)((red << 11) | (green << 6) | (blue << 1) | 1u);
}

#endif
