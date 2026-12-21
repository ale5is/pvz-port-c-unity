#ifndef CRASH5_PIXEL_H
#define CRASH5_PIXEL_H

#include <stdint.h>
#include <stddef.h>

/*
 * Convert PS1 VRAM 1:5:5:5 (R in bits 0..4, G in 5..9, B in 10..14,
 * STP in bit 15) to GLES2 RGB 5:6:5. Expand green from 5 to 6 bits;
 * discard STP because it is a blending attribute, not display alpha.
 */
static inline uint16_t crash5_ps1_pixel_to_rgb565(uint16_t pixel)
{
  const uint16_t red = (uint16_t)(pixel & 0x1Fu);
  const uint16_t green = (uint16_t)((pixel >> 5) & 0x1Fu);
  const uint16_t blue = (uint16_t)((pixel >> 10) & 0x1Fu);
  const uint16_t green6 = (uint16_t)((green << 1) | (green >> 4));

  return (uint16_t)((red << 11) | (green6 << 5) | blue);
}

/* Convert a bounded rectangle from a strided PS1 VRAM image into a packed
 * contiguous GLES2 upload buffer. Bounds and buffer capacity are the caller's
 * responsibility; this helper has no GL dependency and is host-testable.
 */
static inline void crash5_convert_ps1_vram_rect(const uint16_t *source,
  uint16_t *destination, size_t source_stride, size_t x, size_t y,
  size_t width, size_t height)
{
  size_t row;
  size_t column;

  for (row = 0; row < height; ++row) {
    const uint16_t *source_row = source + (y + row) * source_stride + x;
    uint16_t *destination_row = destination + row * width;
    for (column = 0; column < width; ++column) {
      destination_row[column] = crash5_ps1_pixel_to_rgb565(source_row[column]);
    }
  }
}

#endif
