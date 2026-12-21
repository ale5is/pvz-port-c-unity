#include "crash5_pixel.h"

#include <assert.h>
#include <stdint.h>

int main(void)
{
  uint16_t source[12] = {
    0x0000u, 0x001Fu, 0x03E0u, 0x7C00u,
    0x7FFFu, 0x8000u, 0x001Fu, 0x03E0u,
    0x7C00u, 0x0000u, 0x7FFFu, 0x8000u
  };
  uint16_t converted[4] = {0, 0, 0, 0};

  assert(crash5_ps1_pixel_to_rgba5551(0x0000u) == 0x0001u); /* black */
  assert(crash5_ps1_pixel_to_rgba5551(0x001Fu) == 0xF801u); /* red */
  assert(crash5_ps1_pixel_to_rgba5551(0x03E0u) == 0x07C1u); /* green */
  assert(crash5_ps1_pixel_to_rgba5551(0x7C00u) == 0x003Fu); /* blue */
  assert(crash5_ps1_pixel_to_rgba5551(0x7FFFu) == 0xFFFFu); /* white */
  assert(crash5_ps1_pixel_to_rgba5551(0x8000u) == 0x0001u); /* STP is not alpha */

  /* A 2x2 sub-rectangle at (1,1) from a 4-pixel-wide source row. */
  crash5_convert_ps1_vram_rect(source, converted, 4, 1, 1, 2, 2);
  assert(converted[0] == 0x0001u); /* STP-only -> opaque black */
  assert(converted[1] == 0xF801u); /* red */
  assert(converted[2] == 0x0001u); /* black */
  assert(converted[3] == 0xFFFFu); /* white */

  return 0;
}
