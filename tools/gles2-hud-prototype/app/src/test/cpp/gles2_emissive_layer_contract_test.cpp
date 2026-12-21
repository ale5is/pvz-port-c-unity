#include "gles2_terrain_renderer.h"

#include <array>
#include <cassert>
#include <cstdint>

int main() {
    using namespace pavo;
    assert(gles2_emissive_layers_highp_supported(0, 0, 0, false));
    assert(gles2_emissive_layers_highp_supported(1, 512, 512, false));
    assert(!gles2_emissive_layers_highp_supported(1, 513, 512, false));
    assert(!gles2_emissive_layers_highp_supported(1, 512, 513, false));
    assert(!gles2_emissive_layers_highp_supported(1, 0, 512, false));
    assert(gles2_emissive_layers_highp_supported(1, 2048, 2048, true));

    Gles2EmissiveLayerArray output{};
    const std::array<std::uint32_t, 4> one{{3u, 9u, 0u, 0u}};
    assert(decode_gles2_emissive_layer_records(one.data(), 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::None);
    assert(output[0] == (std::array<float, 2>{{3.0f, 9.0f}}));
    assert(!gles2_emissive_layers_changed(1, output, 1, output));
    auto changed_mapping = output;
    changed_mapping[0][1] = 10.0f;
    assert(gles2_emissive_layers_changed(1, output, 1, changed_mapping));
    assert(gles2_emissive_layers_changed(1, output, 0, output));

    const auto preserved = output;
    assert(decode_gles2_emissive_layer_records(one.data(), kMaxEmissiveLayers + 1,
        16, output) == Gles2EmissiveLayerDecodeError::TooMany);
    assert(decode_gles2_emissive_layer_records(nullptr, 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::MissingRecords);
    assert(decode_gles2_emissive_layer_records(one.data(), 1, 0, output) ==
        Gles2EmissiveLayerDecodeError::AtlasRange);
    assert(output == preserved);

    auto invalid = one;
    invalid[2] = 1;
    assert(decode_gles2_emissive_layer_records(invalid.data(), 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::ReservedWords);
    invalid = one;
    invalid[3] = 1;
    assert(decode_gles2_emissive_layer_records(invalid.data(), 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::ReservedWords);
    invalid = one;
    invalid[0] = 16;
    assert(decode_gles2_emissive_layer_records(invalid.data(), 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::LayerRange);
    invalid = one;
    invalid[1] = 16;
    assert(decode_gles2_emissive_layer_records(invalid.data(), 1, 16, output) ==
        Gles2EmissiveLayerDecodeError::LayerRange);
    invalid = one;
    invalid[0] = 0x8000u;
    assert(decode_gles2_emissive_layer_records(invalid.data(), 1, 32768, output) ==
        Gles2EmissiveLayerDecodeError::LayerRange);
    assert(output == preserved);

    const std::array<std::uint32_t, 8> unsorted{{3u, 9u, 0u, 0u, 2u, 8u, 0u, 0u}};
    assert(decode_gles2_emissive_layer_records(unsorted.data(), 2, 16, output) ==
        Gles2EmissiveLayerDecodeError::Unsorted);
    const std::array<std::uint32_t, 8> duplicate{{3u, 9u, 0u, 0u, 3u, 10u, 0u, 0u}};
    assert(decode_gles2_emissive_layer_records(duplicate.data(), 2, 16, output) ==
        Gles2EmissiveLayerDecodeError::Unsorted);
    assert(output == preserved);

    std::array<std::uint32_t, kMaxEmissiveLayers * 4> maximum{};
    for (std::size_t index = 0; index < kMaxEmissiveLayers; ++index) {
        maximum[index * 4] = static_cast<std::uint32_t>(index);
        maximum[index * 4 + 1] = static_cast<std::uint32_t>(index + 64);
    }
    assert(decode_gles2_emissive_layer_records(maximum.data(), kMaxEmissiveLayers,
        128, output) == Gles2EmissiveLayerDecodeError::None);
    assert(output[kMaxEmissiveLayers - 1] == (std::array<float, 2>{{31.0f, 95.0f}}));
    assert(decode_gles2_emissive_layer_records(nullptr, 0, 0, output) ==
        Gles2EmissiveLayerDecodeError::None);
    for (const auto& entry : output) assert(entry == (std::array<float, 2>{{0.0f, 0.0f}}));
    return 0;
}
