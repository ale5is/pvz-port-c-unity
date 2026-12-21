#include "crash5_pixel.h"

#include <assert.h>
#include <stdint.h>

int main(void)
{
  assert(crash5_ps1_pixel_to_rgba5551(0x0000u) == 0x0001u); /* black */
  assert(crash5_ps1_pixel_to_rgba5551(0x001Fu) == 0xF801u); /* red */
  assert(crash5_ps1_pixel_to_rgba5551(0x03E0u) == 0x07C1u); /* green */
  assert(crash5_ps1_pixel_to_rgba5551(0x7C00u) == 0x003Fu); /* blue */
  assert(crash5_ps1_pixel_to_rgba5551(0x7FFFu) == 0xFFFFu); /* white */
  assert(crash5_ps1_pixel_to_rgba5551(0x8000u) == 0x0001u); /* STP is not alpha */
  return 0;
}
