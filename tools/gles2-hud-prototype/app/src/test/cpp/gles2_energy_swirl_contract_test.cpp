#include "gles2_energy_swirl_contract.h"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <limits>

int main() {
    using namespace pavo::gles2_energy_swirl;

    // Exact stage_light() payloads from mobs/render.rs: light stores atlas
    // origin; color stores the sprite's width and height.
    constexpr std::uint32_t origin = 0x40002000u;
    constexpr std::uint32_t size = 0x20001000u;
    assert(valid_sprite_rect(origin, size, 1024, 512));

    const Vec2 decoded_origin = unpack_u16_pair(origin);
    const Vec2 decoded_size = unpack_u16_pair(size);
    assert(std::fabs(decoded_origin.x - 8192.0f / 65535.0f) < 1e-7f);
    assert(std::fabs(decoded_origin.y - 16384.0f / 65535.0f) < 1e-7f);
    assert(std::fabs(decoded_size.x - 4096.0f / 65535.0f) < 1e-7f);
    assert(std::fabs(decoded_size.y - 8192.0f / 65535.0f) < 1e-7f);

    // UVs repeat inside the sprite and sample texel centres, never a neighbour.
    const Vec2 uv = sample_uv({-0.25f, 1.75f}, origin, size, 1024, 512);
    assert(std::isfinite(uv.x) && std::isfinite(uv.y));
    assert(std::fabs(uv.x - 176.5f / 1024.0f) < 1e-7f);
    assert(std::fabs(uv.y - 176.5f / 512.0f) < 1e-7f);
    assert(uv.x >= decoded_origin.x && uv.x < decoded_origin.x + decoded_size.x);
    assert(uv.y >= decoded_origin.y && uv.y < decoded_origin.y + decoded_size.y);

    assert(!valid_sprite_rect(origin, 0u, 1024, 512));
    assert(!valid_sprite_rect(0xfffffff0u, size, 1024, 512));
    assert(!valid_sprite_rect(origin, size, 0, 512));
    assert(!valid_sprite_rect(origin, size, 1024, 0));
    const Vec2 invalid_uv = sample_uv(
        {std::numeric_limits<float>::quiet_NaN(), 0.5f}, origin, size, 1024, 512);
    assert(!std::isfinite(invalid_uv.x) || !std::isfinite(invalid_uv.y));
    return 0;
}
