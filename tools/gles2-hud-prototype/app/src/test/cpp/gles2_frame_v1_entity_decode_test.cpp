#include "horizon_gles2_frame_v1.h"

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>

using namespace pavo::gles2::abi_v1;

namespace {
void put_u32(std::uint8_t* bytes, std::size_t offset, std::uint32_t value) {
    std::memcpy(bytes + offset, &value, sizeof(value));
}

void put_f32(std::uint8_t* bytes, std::size_t offset, float value) {
    std::memcpy(bytes + offset, &value, sizeof(value));
}

std::array<std::uint8_t, 176> make_quad(std::uint32_t layer = 0x00070000u,
                                        std::uint32_t color = 0x44332211u,
                                        std::uint32_t light = 0x00005030u) {
    std::array<std::uint8_t, 176> bytes{};
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = bytes.data() + vertex * 44;
        put_f32(record, 0, static_cast<float>(vertex));
        put_f32(record, 4, static_cast<float>(vertex + 1));
        put_f32(record, 8, static_cast<float>(vertex + 2));
        put_f32(record, 12, 0.25f + static_cast<float>(vertex) * 0.1f);
        put_f32(record, 16, 0.75f);
        put_u32(record, 20, layer);
        put_u32(record, 24, color);
        put_u32(record, 28, light);
        record[32] = 127;
        record[33] = 0;
        record[34] = 0x81;
        record[35] = 0;
        put_f32(record, 36, 0.125f);
        put_f32(record, 40, 0.875f);
    }
    return bytes;
}

void test_default_quad_conversion_and_dynamic_lighting() {
    auto bytes = make_quad();
    std::array<std::uint8_t, 16> lights{};
    put_f32(lights.data(), 0, 0.0f);
    put_f32(lights.data(), 4, 1.0f);
    put_f32(lights.data(), 8, 2.0f);
    put_f32(lights.data(), 12, 12.0f);
    const std::uint16_t filter[] = {0u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, lights.data(), lights.size(), 1,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included);
    assert(output[0].position[0] == 0.0f);
    assert(output[1].position[0] == 1.0f);
    assert(output[2].position[0] == 2.0f);
    assert(output[3].position[0] == 2.0f);
    assert(output[4].position[0] == 3.0f);
    assert(output[5].position[0] == 0.0f);
    assert(output[0].color[0] == 0x11 && output[0].color[1] == 0x22 &&
           output[0].color[2] == 0x33 && output[0].color[3] == 0x44);
    assert(output[0].light[0] == 0x30);
    assert(output[0].light[1] == 192);
    assert(output[0].atlas_origin[0] == 1.0f);
    assert(output[0].atlas_scale[0] == -1.0f);
    assert(output[0].opaque_layer == 0.0f);
    assert(output[0].entity_tier == 7.0f);
    assert(output[0].glint_uv[0] == 0.125f && output[0].glint_uv[1] == 0.875f);
}

void test_overlay_filter_omits_without_allocating_or_emitting() {
    auto bytes = make_quad();
    const std::uint16_t filter[] = {35u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = true;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, nullptr, 0, 0,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(!included);
    for (const auto& vertex : output) assert(vertex.position[0] == 0.0f);
}

void test_beacon_packed_uv_metadata_is_preserved() {
    constexpr std::uint32_t packed = (8192u << 16u) | 4096u;
    auto bytes = make_quad(6u, 0xffffffffu, packed);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = bytes.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    const std::uint16_t filter[] = {6u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, nullptr, 0, 0,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included);
    assert(output[0].light[0] == 0 && output[0].light[1] == 0);
    assert(std::abs(output[0].glint_uv[0] - (4096.0f / 65535.0f)) < 1.0e-6f);
    assert(std::abs(output[0].glint_uv[1] - (8192.0f / 65535.0f)) < 1.0e-6f);
}

void test_crumbling_requires_a_dedicated_filter_and_white_tint() {
    auto bytes = make_quad(11u, 0xffffffffu, (3u << 16u) | 7u);
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::UnsupportedMaterialBatch);
    const std::uint16_t filter[] = {11u};
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, nullptr, 0, 0,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included && output[0].light[0] == 0 && output[0].light[1] == 0);
}

void test_energy_swirl_requires_dedicated_unlit_metadata() {
    auto bytes = make_quad(34u, 0xff804020u, (9u << 16u) | 5u);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = bytes.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    const std::uint16_t filter[] = {34u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, nullptr, 0, 0,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included && output[0].opaque_layer == 34.0f);
    assert(std::abs(output[0].glint_uv[0] - (5.0f / 65535.0f)) < 1.0e-7f);
    assert(std::abs(output[0].glint_uv[1] - (9.0f / 65535.0f)) < 1.0e-7f);
}

void test_malformed_quad_and_light_inputs_fail_closed() {
    auto bytes = make_quad();
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size() - 1, 0, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::InvalidArguments);
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 1, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::InvalidArguments);
    std::array<std::uint8_t, 16> invalid_light{};
    put_f32(invalid_light.data(), 12, 12.5f);
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, invalid_light.data(), invalid_light.size(), 1,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::InvalidDynamicLights);

    auto nonfinite = bytes;
    put_u32(nonfinite.data(), 0, 0x7fc00000u);
    assert(decode_frame_entity_quad_v1(nonfinite.data(), nonfinite.size(), 0, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::NonFinite);

    auto reserved = make_quad(0x02000000u);
    assert(decode_frame_entity_quad_v1(reserved.data(), reserved.size(), 0, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::ReservedLayerBits);

    auto mixed = bytes;
    put_u32(mixed.data() + 44, 20, 1u);
    assert(decode_frame_entity_quad_v1(mixed.data(), mixed.size(), 0, nullptr, 0, 0,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::MixedQuadMetadata);
}
} // namespace

int main() {
    test_default_quad_conversion_and_dynamic_lighting();
    test_overlay_filter_omits_without_allocating_or_emitting();
    test_beacon_packed_uv_metadata_is_preserved();
    test_crumbling_requires_a_dedicated_filter_and_white_tint();
    test_energy_swirl_requires_dedicated_unlit_metadata();
    test_malformed_quad_and_light_inputs_fail_closed();
    return 0;
}
