#include "gles2_terrain_renderer.h"

#include <array>
#include <cassert>
#include <limits>

int main() {
    using namespace pavo;
    Gles2ColoredLightArray positions{};
    Gles2ColoredLightArray colors{};
    const std::array<float, 8> valid{{
        1.0f, -2.0f, 3.0f, 4.0f, 0.25f, 0.5f, 0.75f, 0.8f,
    }};
    assert(decode_gles2_colored_light_records(valid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::None);
    const Gles2ColoredLightVec4 expected_position{{1.0f, -2.0f, 3.0f, 4.0f}};
    const Gles2ColoredLightVec4 expected_color{{0.25f, 0.5f, 0.75f, 0.8f}};
    assert(positions[0] == expected_position);
    assert(colors[0] == expected_color);

    const auto preserved_positions = positions;
    const auto preserved_colors = colors;
    assert(decode_gles2_colored_light_records(valid.data(), kMaxColoredLights + 1,
        positions, colors) == Gles2ColoredLightDecodeError::TooMany);
    assert(decode_gles2_colored_light_records(nullptr, 1, positions, colors) ==
        Gles2ColoredLightDecodeError::MissingRecords);
    assert(positions == preserved_positions && colors == preserved_colors);

    auto invalid = valid;
    invalid[1] = std::numeric_limits<float>::quiet_NaN();
    assert(decode_gles2_colored_light_records(invalid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::NonFinite);
    invalid = valid;
    invalid[3] = 0.0f;
    assert(decode_gles2_colored_light_records(invalid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::OutOfRange);
    invalid = valid;
    invalid[3] = 16.01f;
    assert(decode_gles2_colored_light_records(invalid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::OutOfRange);
    invalid = valid;
    invalid[4] = 1.01f;
    assert(decode_gles2_colored_light_records(invalid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::OutOfRange);
    invalid = valid;
    invalid[7] = -0.01f;
    assert(decode_gles2_colored_light_records(invalid.data(), 1, positions, colors) ==
        Gles2ColoredLightDecodeError::OutOfRange);
    assert(positions == preserved_positions && colors == preserved_colors);

    std::array<float, kMaxColoredLights * 8> maximum{};
    for (std::size_t i = 0; i < kMaxColoredLights; ++i) {
        maximum[i * 8 + 3] = 8.0f;
        maximum[i * 8 + 4] = 0.2f;
        maximum[i * 8 + 5] = 0.4f;
        maximum[i * 8 + 6] = 0.6f;
        maximum[i * 8 + 7] = 0.8f;
    }
    assert(decode_gles2_colored_light_records(maximum.data(), kMaxColoredLights,
        positions, colors) == Gles2ColoredLightDecodeError::None);
    assert(positions[kMaxColoredLights - 1][3] == 8.0f);
    const Gles2ColoredLightVec4 expected_maximum_color{{0.2f, 0.4f, 0.6f, 0.8f}};
    assert(colors[kMaxColoredLights - 1] == expected_maximum_color);

    assert(decode_gles2_colored_light_records(nullptr, 0, positions, colors) ==
        Gles2ColoredLightDecodeError::None);
    for (std::size_t i = 0; i < kMaxColoredLights; ++i) {
        assert(positions[i] == Gles2ColoredLightVec4{});
        assert(colors[i] == Gles2ColoredLightVec4{});
    }
    return 0;
}
