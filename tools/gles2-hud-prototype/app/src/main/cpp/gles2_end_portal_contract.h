#pragma once

#include <cmath>

namespace pavo::gles2_end_portal {

struct Vec2 {
    float x;
    float y;
};

struct Vec4 {
    float x;
    float y;
    float z;
    float w;
};

inline bool valid_time(float shader_game_time) {
    return std::isfinite(shader_game_time) && shader_game_time >= 0.0f &&
        shader_game_time <= 1.0f;
}

inline bool valid_sprites(const float* rects) {
    if (rects == nullptr) return false;
    for (int index = 0; index < 2; ++index) {
        const float u = rects[index * 4];
        const float v = rects[index * 4 + 1];
        const float width = rects[index * 4 + 2];
        const float height = rects[index * 4 + 3];
        if (!std::isfinite(u) || !std::isfinite(v) || !std::isfinite(width) ||
            !std::isfinite(height) || u < 0.0f || v < 0.0f || width <= 0.0f ||
            height <= 0.0f || u + width > 1.00001f || v + height > 1.00001f) {
            return false;
        }
    }
    return true;
}

inline int layer_count(float overlay) {
    if (!std::isfinite(overlay)) return 0;
    if (std::fabs(overlay - 9.0f) <= 0.001f) return 15;
    if (std::fabs(overlay - 10.0f) <= 0.001f) return 16;
    return 0;
}

inline float fract(float value) {
    return value - std::floor(value);
}

inline Vec2 sample_uv(const float rect[4], const Vec4& projected) {
    const float s = fract(projected.x / projected.w);
    const float t = fract(projected.y / projected.w);
    return {rect[0] + s * rect[2], rect[1] + t * rect[3]};
}

// CPU reference for entity.wgsl::portal_layer. Kept alongside the native
// contract tests so a future shader edit cannot silently drop the scale,
// rotation, translation, or normalized game-time term.
inline Vec4 portal_layer(const Vec4& p, float layer, float shader_game_time) {
    constexpr float kPiOver180 = 0.01745329251994329577f;
    // Runtime callers use integer layers 1..16, so reduce the exact vanilla
    // angle modulo 360 before trig to mirror the GLES2 mediump-safe shader.
    const float angle_degrees = std::fmod(layer * layer * 2.0f + layer * 18.0f, 360.0f);
    const float angle = angle_degrees * kPiOver180;
    const float c = std::cos(angle);
    const float s = std::sin(angle);
    const float k = (4.5f - layer / 4.0f) * 2.0f;
    float x = k * (c * p.x - s * p.y);
    float y = k * (s * p.x + c * p.y);
    x += 17.0f / layer * p.w;
    y += (2.0f + layer / 1.5f) * (shader_game_time * 1.5f) * p.w;
    return {0.5f * x + 0.25f * p.w, 0.5f * y + 0.25f * p.w, p.z, p.w};
}

} // namespace pavo::gles2_end_portal
