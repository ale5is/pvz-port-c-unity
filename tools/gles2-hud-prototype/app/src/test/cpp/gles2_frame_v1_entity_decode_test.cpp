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
    FrameEntityDecodeContextV1 context{};
    assert(prepare_frame_entity_decode_context_v1(lights.data(), lights.size(), 1,
        &context) == FrameEntityDecodeError::Ok);
    const std::uint16_t filter[] = {0u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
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

void test_end_portal_default_batch_suppresses_dynamic_and_packed_light() {
    // Overlay 9/10 stay in the vanilla default material batch. Their source
    // metadata is canonically zero, and a nearby field-44 light must not leak
    // into the End Portal shader's zero-light inputs.
    std::array<std::uint8_t, 16> lights{};
    put_f32(lights.data(), 0, 0.0f);
    put_f32(lights.data(), 4, 1.0f);
    put_f32(lights.data(), 8, 2.0f);
    put_f32(lights.data(), 12, 12.0f);
    FrameEntityDecodeContextV1 context{};
    assert(prepare_frame_entity_decode_context_v1(lights.data(), lights.size(), 1,
        &context) == FrameEntityDecodeError::Ok);
    const std::uint16_t default_overlays[] = {0u, 1u, 5u, 6u, 7u, 8u, 9u, 10u,
        16u, 17u, 18u, 19u, 20u, 21u, 22u, 23u, 24u, 25u, 26u, 27u, 28u, 29u, 30u, 31u, 36u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;

    for (const auto overlay : {9u, 10u}) {
        auto portal = make_quad(overlay, 0u, 0u);
        for (std::size_t vertex = 0; vertex < 4; ++vertex) {
            auto* record = portal.data() + vertex * 44u;
            put_f32(record, 12u, 0.0f);
            put_f32(record, 16u, 0.0f);
            put_f32(record, 36u, 0.0f);
            put_f32(record, 40u, 0.0f);
            record[32] = record[33] = record[34] = record[35] = 0;
        }
        assert(decode_frame_entity_quad_v1(portal.data(), portal.size(), 0, context,
            default_overlays, std::size(default_overlays), &output, &included) == FrameEntityDecodeError::Ok);
        assert(included);
        for (const auto& vertex : output) {
            assert(vertex.light[0] == 0u);
            assert(vertex.light[1] == 0u);
        }
    }

    auto ordinary = make_quad(0u, 0xffffffffu, 0x00005030u);
    assert(decode_frame_entity_quad_v1(ordinary.data(), ordinary.size(), 0, context,
        default_overlays, std::size(default_overlays), &output, &included) == FrameEntityDecodeError::Ok);
    assert(included);
    assert(output[0].light[1] > 0u);
}

void test_overlay_filter_omits_without_allocating_or_emitting() {
    auto bytes = make_quad();
    const std::uint16_t filter[] = {35u};
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = true;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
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
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included);
    assert(output[0].light[0] == 0 && output[0].light[1] == 0);
    assert(std::abs(output[0].glint_uv[0] - (4096.0f / 65535.0f)) < 1.0e-6f);
    assert(std::abs(output[0].glint_uv[1] - (8192.0f / 65535.0f)) < 1.0e-6f);
}

void test_beacon_rejects_zero_range_overflow_and_mixed_quad_payloads() {
    const std::uint16_t filter[] = {6u};
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;

    auto zero_range = make_quad(6u, 0xffffffffu, 4096u);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = zero_range.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    assert(decode_frame_entity_quad_v1(zero_range.data(), zero_range.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::InvalidBeaconMetadata);

    auto overflow = make_quad(6u, 0xffffffffu, (6000u << 16u) | 60000u);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = overflow.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    assert(decode_frame_entity_quad_v1(overflow.data(), overflow.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::InvalidBeaconMetadata);

    auto mixed_color = make_quad(6u, 0xffffffffu, (8192u << 16u) | 4096u);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = mixed_color.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    put_u32(mixed_color.data() + 44, 24, 0xff00ffffu);
    assert(decode_frame_entity_quad_v1(mixed_color.data(), mixed_color.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::InvalidBeaconMetadata);

    auto nonzero_normal = make_quad(6u, 0xffffffffu, (8192u << 16u) | 4096u);
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        auto* record = nonzero_normal.data() + vertex * 44;
        record[32] = record[33] = record[34] = record[35] = 0;
    }
    nonzero_normal[32] = 1;
    assert(decode_frame_entity_quad_v1(nonzero_normal.data(), nonzero_normal.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::InvalidBeaconMetadata);
}

void test_crumbling_requires_a_dedicated_filter_and_white_tint() {
    auto bytes = make_quad(11u, 0xffffffffu, (3u << 16u) | 7u);
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::UnsupportedMaterialBatch);
    const std::uint16_t filter[] = {11u};
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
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
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 0, context,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included && output[0].opaque_layer == 34.0f);
    assert(std::abs(output[0].glint_uv[0] - (5.0f / 65535.0f)) < 1.0e-7f);
    assert(std::abs(output[0].glint_uv[1] - (9.0f / 65535.0f)) < 1.0e-7f);
}

void test_malformed_quad_and_light_inputs_fail_closed() {
    auto bytes = make_quad();
    const FrameEntityDecodeContextV1 context{};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size() - 1, 0, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::InvalidArguments);
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 1, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::InvalidArguments);
    std::array<std::uint8_t, 16> invalid_light{};
    put_f32(invalid_light.data(), 12, 12.5f);
    FrameEntityDecodeContextV1 invalid_context{};
    assert(prepare_frame_entity_decode_context_v1(invalid_light.data(), invalid_light.size(), 1,
        &invalid_context) == FrameEntityDecodeError::InvalidDynamicLights);
    assert(prepare_frame_entity_decode_context_v1(nullptr, 0, 17,
        &invalid_context) == FrameEntityDecodeError::InvalidDynamicLights);
    assert(prepare_frame_entity_decode_context_v1(invalid_light.data(), invalid_light.size() - 1, 1,
        &invalid_context) == FrameEntityDecodeError::InvalidDynamicLights);

    auto nonfinite = bytes;
    put_u32(nonfinite.data(), 0, 0x7fc00000u);
    assert(decode_frame_entity_quad_v1(nonfinite.data(), nonfinite.size(), 0, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::NonFinite);

    auto reserved = make_quad(0x02000000u);
    assert(decode_frame_entity_quad_v1(reserved.data(), reserved.size(), 0, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::ReservedLayerBits);

    auto mixed = bytes;
    put_u32(mixed.data() + 44, 20, 1u);
    assert(decode_frame_entity_quad_v1(mixed.data(), mixed.size(), 0, context,
        nullptr, 0, &output, &included) == FrameEntityDecodeError::MixedQuadMetadata);
}

void test_multi_quad_indexing_and_fixed_light_context_capacity() {
    const auto first = make_quad();
    std::array<std::uint8_t, 352> bytes{};
    std::memcpy(bytes.data(), first.data(), first.size());
    std::memcpy(bytes.data() + first.size(), first.data(), first.size());
    put_f32(bytes.data() + first.size(), 0, 10.0f);
    const FrameEntityDecodeContextV1 no_lights{};
    const std::uint16_t filter[] = {0u};
    std::array<FrameEntityVertexV1Native, 6> output{};
    bool included = false;
    assert(decode_frame_entity_quad_v1(bytes.data(), bytes.size(), 1, no_lights,
        filter, 1, &output, &included) == FrameEntityDecodeError::Ok);
    assert(included && output[0].position[0] == 10.0f);

    std::array<std::uint8_t, 16 * 16> max_lights{};
    for (std::size_t light = 0; light < 16; ++light)
        put_f32(max_lights.data(), light * 16 + 12, 15.0f);
    FrameEntityDecodeContextV1 context{};
    assert(prepare_frame_entity_decode_context_v1(max_lights.data(), max_lights.size(), 16,
        &context) == FrameEntityDecodeError::Ok);
    assert(context.dynamic_light_count == 16);
    assert(prepare_frame_entity_decode_context_v1(nullptr, 0, 0, &context) == FrameEntityDecodeError::Ok);
    assert(context.dynamic_light_count == 0);
}

void test_energy_swirl_axis_matches_float_renderer_rounding() {
    // The GLES2 draw shader contract unpacks in float and lrounds the pixel
    // origin/extent. Double-precision preflight used to accept the first case
    // even though the draw path rounded its origin to 512 and rejected it.
    assert(!frame_entity_energy_axis_fits(65471u, 128u, 512u));
    assert(frame_entity_energy_axis_fits(65470u, 128u, 512u));
    assert(frame_entity_energy_axis_fits(0u, 128u, 512u));
}
} // namespace

int main() {
    test_default_quad_conversion_and_dynamic_lighting();
    test_end_portal_default_batch_suppresses_dynamic_and_packed_light();
    test_overlay_filter_omits_without_allocating_or_emitting();
    test_beacon_packed_uv_metadata_is_preserved();
    test_beacon_rejects_zero_range_overflow_and_mixed_quad_payloads();
    test_crumbling_requires_a_dedicated_filter_and_white_tint();
    test_energy_swirl_requires_dedicated_unlit_metadata();
    test_malformed_quad_and_light_inputs_fail_closed();
    test_multi_quad_indexing_and_fixed_light_context_capacity();
    test_energy_swirl_axis_matches_float_renderer_rounding();
    return 0;
}
