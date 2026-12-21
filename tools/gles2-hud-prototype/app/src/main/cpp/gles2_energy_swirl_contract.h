#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>

namespace pavo::gles2_energy_swirl {

struct Vec2 {
    float x;
    float y;
};

inline Vec2 unpack_u16_pair(std::uint32_t packed) {
    constexpr float scale = 1.0f / 65535.0f;
    return {
        static_cast<float>(packed & 0xffffu) * scale,
        static_cast<float>((packed >> 16u) & 0xffffu) * scale,
    };
}

inline bool valid_sprite_rect(Vec2 origin, std::uint32_t packed_size,
                              int atlas_width, int atlas_height) {
    if (atlas_width <= 0 || atlas_height <= 0 ||
        !std::isfinite(origin.x) || !std::isfinite(origin.y) ||
        origin.x < 0.0f || origin.y < 0.0f ||
        origin.x > 1.0f || origin.y > 1.0f) {
        return false;
    }
    const Vec2 size = unpack_u16_pair(packed_size);
    const int x = static_cast<int>(std::lround(origin.x * static_cast<float>(atlas_width)));
    const int y = static_cast<int>(std::lround(origin.y * static_cast<float>(atlas_height)));
    const int width = static_cast<int>(std::lround(size.x * static_cast<float>(atlas_width)));
    const int height = static_cast<int>(std::lround(size.y * static_cast<float>(atlas_height)));
    return width >= 1 && height >= 1 && x >= 0 && y >= 0 &&
        x <= atlas_width - width && y <= atlas_height - height;
}

inline bool valid_sprite_rect(std::uint32_t packed_origin, std::uint32_t packed_size,
                              int atlas_width, int atlas_height) {
    return valid_sprite_rect(unpack_u16_pair(packed_origin), packed_size,
                             atlas_width, atlas_height);
}

inline float fract(float value) {
    return value - std::floor(value);
}

inline Vec2 sample_uv(Vec2 uv, Vec2 origin, std::uint32_t packed_size,
                      int atlas_width, int atlas_height) {
    if (!std::isfinite(uv.x) || !std::isfinite(uv.y) ||
        !valid_sprite_rect(origin, packed_size, atlas_width, atlas_height)) {
        const float invalid = std::numeric_limits<float>::quiet_NaN();
        return {invalid, invalid};
    }
    const Vec2 size = unpack_u16_pair(packed_size);
    const int origin_x = static_cast<int>(std::lround(origin.x * static_cast<float>(atlas_width)));
    const int origin_y = static_cast<int>(std::lround(origin.y * static_cast<float>(atlas_height)));
    const int extent_x = static_cast<int>(std::lround(size.x * static_cast<float>(atlas_width)));
    const int extent_y = static_cast<int>(std::lround(size.y * static_cast<float>(atlas_height)));
    const int local_x = std::min(static_cast<int>(std::floor(fract(uv.x) * extent_x)), extent_x - 1);
    const int local_y = std::min(static_cast<int>(std::floor(fract(uv.y) * extent_y)), extent_y - 1);
    return {
        (static_cast<float>(origin_x + local_x) + 0.5f) / static_cast<float>(atlas_width),
        (static_cast<float>(origin_y + local_y) + 0.5f) / static_cast<float>(atlas_height),
    };
}

inline Vec2 sample_uv(Vec2 uv, std::uint32_t packed_origin, std::uint32_t packed_size,
                      int atlas_width, int atlas_height) {
    return sample_uv(uv, unpack_u16_pair(packed_origin), packed_size,
                     atlas_width, atlas_height);
}

}  // namespace pavo::gles2_energy_swirl
