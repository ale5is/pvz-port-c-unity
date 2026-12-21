#include "crash5_pixel.h"
#include "crash5_display.h"
#include "crash5_viewport.h"

#include <assert.h>
#include <stdint.h>
#include <stddef.h>

int main(void)
{
  crash5_viewport viewport;
  int display_width, display_height;
  const uint32_t argb_sample = 0xFF123456u;
  const uint8_t *argb_bytes = (const uint8_t *)&argb_sample;
  uint16_t source[12] = {
    0x0000u, 0x001Fu, 0x03E0u, 0x7C00u,
    0x7FFFu, 0x8000u, 0x001Fu, 0x03E0u,
    0x7C00u, 0x0000u, 0x7FFFu, 0x8000u
  };
  uint16_t converted[4] = {0, 0, 0, 0};

  assert(crash5_ps1_pixel_to_rgb565(0x0000u) == 0x0000u); /* black */
  assert(crash5_ps1_pixel_to_rgb565(0x001Fu) == 0xF800u); /* red */
  assert(crash5_ps1_pixel_to_rgb565(0x03E0u) == 0x07E0u); /* green */
  assert(crash5_ps1_pixel_to_rgb565(0x7C00u) == 0x001Fu); /* blue */
  assert(crash5_ps1_pixel_to_rgb565(0x7FFFu) == 0xFFFFu); /* white */
  assert(crash5_ps1_pixel_to_rgb565(0x8000u) == 0x0000u); /* STP is discarded */

  /* A 2x2 sub-rectangle at (1,1) from a 4-pixel-wide source row. */
  crash5_convert_ps1_vram_rect(source, converted, 4, 1, 1, 2, 2);
  assert(converted[0] == 0x0000u); /* STP-only -> black */
  assert(converted[1] == 0xF800u); /* red */
  assert(converted[2] == 0x0000u); /* black */
  assert(converted[3] == 0xFFFFu); /* white */

  assert(argb_bytes[0] == 0x56u && argb_bytes[1] == 0x34u
      && argb_bytes[2] == 0x12u && argb_bytes[3] == 0xFFu);

  crash5_ps1_display_dimensions(0xFFFFFFFFu, 0, &display_width, &display_height);
  assert(display_width == 320 && display_height == 240);
  crash5_ps1_display_dimensions(0u, 1, &display_width, &display_height);
  assert(display_width == 256 && display_height == 240);
  crash5_ps1_display_dimensions(1u << 17, 1, &display_width, &display_height);
  assert(display_width == 320 && display_height == 240);
  crash5_ps1_display_dimensions(2u << 17, 1, &display_width, &display_height);
  assert(display_width == 512 && display_height == 240);
  crash5_ps1_display_dimensions(3u << 17, 1, &display_width, &display_height);
  assert(display_width == 640 && display_height == 240);
  crash5_ps1_display_dimensions((1u << 16) | (1u << 20), 1,
    &display_width, &display_height);
  assert(display_width == 368 && display_height == 480);

  viewport = crash5_fit_viewport(800, 600);
  assert(viewport.x == 0 && viewport.y == 0);
  assert(viewport.width == 800 && viewport.height == 600);

  viewport = crash5_fit_viewport(1080, 2400);
  assert(viewport.x == 0 && viewport.y == 795);
  assert(viewport.width == 1080 && viewport.height == 810);

  viewport = crash5_fit_viewport(2400, 1080);
  assert(viewport.x == 480 && viewport.y == 0);
  assert(viewport.width == 1440 && viewport.height == 1080);

  viewport = crash5_fit_viewport(0, 1080);
  assert(viewport.width == 0 && viewport.height == 0);

  return 0;
}
