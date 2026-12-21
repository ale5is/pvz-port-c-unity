#include "gles2_terrain_renderer.h"

#include <array>
#include <cassert>
#include <limits>

int main() {
    using namespace pavo;
    Gles2DynamicLightArray lights{};
    const std::array<float, 4> source{{0.0f, 0.0f, 0.0f, 15.0f}};
    assert(decode_gles2_dynamic_light_records(source.data(), 1, lights) ==
        Gles2DynamicLightDecodeError::None);
    assert(lights[0] == (Gles2DynamicLightVec4{{0.0f, 0.0f, 0.0f, 15.0f}}));

    // WGPU terrain.wgsl computes max(level - distance) and converts each
    // block-light level to the vertex's 0..240 units by multiplying by 16.
    assert(gles2_dynamic_block_light_level_at({{3.0f, 4.0f, 0.0f}}, lights, 1) == 160.0f);
    assert(std::max(64.0f, gles2_dynamic_block_light_level_at({{3.0f, 4.0f, 0.0f}}, lights, 1)) == 160.0f);

    const std::array<float, 8> overlapping{{
        0.0f, 0.0f, 0.0f, 15.0f,
        0.0f, 0.0f, 0.0f, 7.0f,
    }};
    assert(decode_gles2_dynamic_light_records(overlapping.data(), 2, lights) ==
        Gles2DynamicLightDecodeError::None);
    assert(gles2_dynamic_block_light_level_at({{0.0f, 0.0f, 0.0f}}, lights, 2) == 240.0f);
    const auto preserved = lights;
    assert(decode_gles2_dynamic_light_records(nullptr, 1, lights) ==
        Gles2DynamicLightDecodeError::MissingRecords);
    assert(decode_gles2_dynamic_light_records(source.data(), kMaxDynamicLights + 1, lights) ==
        Gles2DynamicLightDecodeError::TooMany);
    auto invalid = source;
    invalid[1] = std::numeric_limits<float>::quiet_NaN();
    assert(decode_gles2_dynamic_light_records(invalid.data(), 1, lights) ==
        Gles2DynamicLightDecodeError::NonFinite);
    invalid = source;
    invalid[3] = 0.0f;
    assert(decode_gles2_dynamic_light_records(invalid.data(), 1, lights) ==
        Gles2DynamicLightDecodeError::InvalidLevel);
    invalid = source;
    invalid[3] = 15.5f;
    assert(decode_gles2_dynamic_light_records(invalid.data(), 1, lights) ==
        Gles2DynamicLightDecodeError::InvalidLevel);
    assert(lights == preserved);

    assert(decode_gles2_dynamic_light_records(nullptr, 0, lights) ==
        Gles2DynamicLightDecodeError::None);
    for (const auto& light : lights) assert(light == Gles2DynamicLightVec4{});

    std::array<float, kMaxDynamicLights * 4> maximum{};
    for (std::size_t index = 0; index < kMaxDynamicLights; ++index) {
        maximum[index * 4] = static_cast<float>(index);
        maximum[index * 4 + 3] = 15.0f;
    }
    assert(decode_gles2_dynamic_light_records(maximum.data(), kMaxDynamicLights, lights) ==
        Gles2DynamicLightDecodeError::None);
    assert(lights[kMaxDynamicLights - 1][0] == 15.0f);
    return 0;
}
