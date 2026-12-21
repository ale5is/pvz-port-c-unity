#include "crash5_gles2.h"
#include "runtime/gpu/gpu.h"

#include <cstddef>
#include <cstdint>

static_assert(sizeof(ps1::gpu::Color16) == sizeof(uint16_t),
  "PS1Recomp Color16 must remain one packed 16-bit VRAM pixel");
static_assert(offsetof(ps1::gpu::Color16, raw) == 0,
  "PS1Recomp Color16 raw pixel must start at offset zero");

/* GPU::copyDisplayRect writes Color16::raw values into this uint16_t array. */
int crash5_ps1recomp_present_rect_adapter(
  const uint16_t *packed_display_pixels, int width, int height)
{
  return crash5_gles2_present_rect(packed_display_pixels, width, height);
}
