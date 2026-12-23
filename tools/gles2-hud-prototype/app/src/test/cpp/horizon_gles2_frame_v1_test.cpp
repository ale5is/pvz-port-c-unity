#include "horizon_gles2_frame_v1.h"
#include "gles2_section_visibility.h"
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>

using namespace pavo::gles2::abi_v1;

struct HudVertexWireFixture {
    float pos[2];
    float uv[2];
    std::uint32_t color;
    float depth;
    float glint_uv[2];
    std::uint32_t text;
};
static_assert(sizeof(HudVertexWireFixture) == 36);

int main() {
    const std::int32_t visible_sections[][3] = {
        {-2, 0, 5}, {0, 1, 2}, {3, 7, -4},
    };
    const std::int32_t visible_first[3] = {-2, 0, 5};
    const std::int32_t visible_middle[3] = {0, 1, 2};
    const std::int32_t hidden_section[3] = {0, 1, 3};
    const std::int32_t after_last[3] = {9, 9, 9};
    assert(pavo::section_key_is_visible(visible_sections, 3u, visible_first));
    assert(pavo::section_key_is_visible(visible_sections, 3u, visible_middle));
    assert(!pavo::section_key_is_visible(visible_sections, 3u, hidden_section));
    assert(!pavo::section_key_is_visible(visible_sections, 3u, after_last));
    assert(!pavo::section_key_is_visible(nullptr, 0u, visible_first));
    assert(!pavo::section_key_is_visible(nullptr, 1u, visible_first));

    alignas(8) static std::uint8_t payload[512] = {0};
    alignas(8) static std::uint8_t camera_payload[24] = {0};
    alignas(8) static std::uint8_t hud_payload[256] = {0};
    alignas(8) static std::uint8_t lightning_payload[64] = {0};
    alignas(8) static std::uint8_t post_payload[128] = {0};
    alignas(8) static std::uint8_t clouds_payload[128] = {0};
    alignas(8) static std::uint8_t border_payload[384] = {0};
    alignas(8) static std::uint8_t screen_payload[200] = {0};
    alignas(8) static std::uint8_t oversized_screen_payload[200u * 257u] = {0};
    alignas(8) static std::uint8_t entity_payload[512] = {0};
    alignas(8) static std::uint8_t weather_payload[512] = {0};
    alignas(8) static std::uint8_t pack_payload[208] = {0};
    alignas(8) static std::uint8_t repeated_outline_payload[144] = {0};

    // Rust and native C++ must agree on canonical nested-slice references.
    const std::uint8_t* nested_data = nullptr;
    std::uint32_t nested_size = 99u;
    assert(nested_span(payload, sizeof(payload), 0u, 0u, 4u, &nested_data, &nested_size));
    assert(nested_data == nullptr && nested_size == 0u);
    assert(!nested_span(payload, sizeof(payload), 8u, 0u, 4u, &nested_data, &nested_size));
    assert(!nested_span(payload, sizeof(payload), 4u, 1u, 4u, &nested_data, &nested_size));
    assert(nested_span(payload, sizeof(payload), 8u, 1u, 4u, &nested_data, &nested_size));
    assert(nested_data == payload + 8u && nested_size == 4u);
    assert(validate_hud_arena(hud_payload, 84u));
    hud_payload[0] = 80u;
    hud_payload[4] = 1u;
    assert(!validate_hud_arena(hud_payload, 84u));
    hud_payload[0] = hud_payload[4] = 0u;
    clouds_payload[0] = clouds_payload[4] = 1u;
    clouds_payload[8] = 88u;
    clouds_payload[12] = 1u;
    clouds_payload[88] = 2u;
    assert(!validate_clouds_arena(clouds_payload, 89u));
    lightning_payload[0] = 16u;
    lightning_payload[4] = 1u;
    assert(!validate_lightning_arena(lightning_payload, 16u));
    const std::uint32_t border_sides_offset = 368u;
    const std::uint32_t border_sides_count = 1u;
    const std::uint32_t invalid_border_side = 4u;
    std::memcpy(border_payload + 356, &border_sides_offset, sizeof(border_sides_offset));
    std::memcpy(border_payload + 360, &border_sides_count, sizeof(border_sides_count));
    std::memcpy(border_payload + 368, &invalid_border_side, sizeof(invalid_border_side));
    assert(!validate_border_arena(border_payload, 372u));
    post_payload[0] = 56u;
    post_payload[4] = 1u;
    post_payload[56] = 64u;
    post_payload[60] = 1u;
    post_payload[64] = 0xc0u;
    assert(!validate_post_arena(post_payload, 65u));
    assert(validate_screen_quads(screen_payload, sizeof(screen_payload)));
    screen_payload[192] = 2u;
    assert(!validate_screen_quads(screen_payload, sizeof(screen_payload)));
    std::memset(screen_payload, 0, sizeof(screen_payload));
    screen_payload[196] = 4u;
    assert(!validate_screen_quads(screen_payload, sizeof(screen_payload)));
    assert(!validate_screen_quads(oversized_screen_payload, sizeof(oversized_screen_payload)));
    std::memset(hud_payload, 0, sizeof(hud_payload));
    std::memset(lightning_payload, 0, sizeof(lightning_payload));
    std::memset(border_payload, 0, sizeof(border_payload));
    std::memset(post_payload, 0, sizeof(post_payload));
    PavoFrameFieldV1 fields[kFieldCount]{};
    for (std::uint32_t i = 0; i < kFieldCount; ++i) {
        fields[i].field_id = i + 1u;
        fields[i].value_type = kExpectedValueTypes[i + 1u];
        fields[i].payload.data = payload;
        fields[i].payload.element_count = 1u;
        fields[i].payload.element_stride = kExpectedStrides[i + 1u];
        fields[i].payload.element_type = fields[i].value_type;
        fields[i].payload.payload_bytes = kExpectedStrides[i + 1u];
    }
    // Horizon's quad batches must contain complete groups of four vertices.
    // Use the shared aligned payload as backing storage for the four-vertex fixtures.
    for (const std::uint32_t id : {39u, 40u, 42u, 49u, 50u, 51u, 52u, 54u}) {
        auto& field = fields[id - 1u];
        field.payload.data = id == 39u ? static_cast<const void*>(entity_payload)
            : id == 42u ? static_cast<const void*>(weather_payload)
            : static_cast<const void*>(payload);
        field.payload.element_count = 4u;
        field.payload.payload_bytes = field.payload.element_stride * 4u;
    }
    // Empty collection and absent optional payloads are legal and retain stride/type.
    fields[28].payload.element_count = 0u;
    fields[28].payload.payload_bytes = 0u;
    fields[28].payload.data = nullptr;
    fields[17].payload.element_count = 0u;
    fields[17].payload.payload_bytes = 0u;
    fields[17].payload.data = nullptr;

    PavoGles2FrameV1 frame{};
    frame.struct_size = sizeof(frame);
    frame.abi_version = kAbiVersion;
    frame.window_generation = 9u;
    frame.frame_id = 1u;
    frame.drawable_width = 320u;
    frame.drawable_height = 240u;
    frame.field_count = kFieldCount;
    frame.fields = fields;
    fields[34].payload.data = hud_payload;
    fields[34].payload.payload_bytes = kExpectedStrides[35u] + 40u;

    fields[56].payload.data = pack_payload;
    fields[46].payload.element_count = 0u;
    fields[46].payload.payload_bytes = 0u;
    fields[46].payload.data = nullptr;
    fields[47].payload.data = lightning_payload;
    fields[57].payload.data = border_payload;
    fields[70].payload.data = post_payload;
    const float expected_yaw = 37.5f;
    std::memcpy(payload, &expected_yaw, sizeof(expected_yaw));
    alignas(8) const std::uint32_t canonical_bool = 0u;
    const std::array<std::uint32_t, 14> boolean_fields{{
        7u, 12u, 15u, 17u, 19u, 20u, 21u, 22u, 23u, 28u, 30u, 31u, 38u, 69u
    }};
    for (const auto field_id : boolean_fields)
        fields[field_id - 1u].payload.data = &canonical_bool;
    const std::uint32_t bad_hud_offset = 120u, bad_hud_count = 1u;
    std::memcpy(hud_payload, &bad_hud_offset, sizeof(bad_hud_offset));
    std::memcpy(hud_payload + 4, &bad_hud_count, sizeof(bad_hud_count));
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    std::memset(hud_payload, 0, sizeof(hud_payload));
    assert(validate_frame(&frame, 9u));

    // Field 45 is an empty-legal bounded collection: zero and the full 16
    // records are accepted, while 17 is rejected before its payload is scanned.
    auto& colored_lights = fields[44];
    colored_lights.payload.element_count = 0u;
    colored_lights.payload.payload_bytes = 0u;
    colored_lights.payload.data = nullptr;
    assert(validate_frame(&frame, 9u));
    colored_lights.payload.element_count = 16u;
    colored_lights.payload.payload_bytes = 512u;
    colored_lights.payload.data = payload;
    assert(validate_frame(&frame, 9u));
    colored_lights.payload.element_count = 17u;
    colored_lights.payload.payload_bytes = 544u;
    const auto too_many_colored_lights = validate_frame(&frame, 9u);
    assert(too_many_colored_lights.error == FrameError::FieldTooLarge &&
        too_many_colored_lights.field_id == 45u);
    colored_lights.payload.element_count = 1u;
    colored_lights.payload.payload_bytes = 32u;
    colored_lights.payload.data = payload;
    assert(validate_frame(&frame, 9u));

    // Field 46 is the bounded 32-record SLICE_U32X4 emissive lookup. Its
    // maximum wire payload is 512 bytes and it remains a required empty-legal slice.
    auto& emissive_layers = fields[45];
    emissive_layers.payload.element_count = 0u;
    emissive_layers.payload.payload_bytes = 0u;
    emissive_layers.payload.data = nullptr;
    assert(validate_frame(&frame, 9u));
    emissive_layers.payload.element_count = 1u;
    emissive_layers.payload.payload_bytes = 16u;
    emissive_layers.payload.data = payload;
    assert(validate_frame(&frame, 9u));
    emissive_layers.value_type = 28u;
    assert(validate_frame(&frame, 9u).error == FrameError::WrongValueType);
    emissive_layers.value_type = 29u;
    emissive_layers.payload.element_stride = 8u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidStride);
    emissive_layers.payload.element_stride = 16u;
    assert(validate_frame(&frame, 9u));
    alignas(8) std::uint32_t full_emissive_records[128]{};
    for (std::uint32_t index = 0; index < 32u; ++index) {
        full_emissive_records[index * 4u] = index;
        full_emissive_records[index * 4u + 1u] = index + 64u;
    }
    emissive_layers.payload.element_count = 32u;
    emissive_layers.payload.payload_bytes = 512u;
    emissive_layers.payload.data = full_emissive_records;
    assert(validate_frame(&frame, 9u));
    alignas(8) std::uint32_t emissive_records[8] = {
        2u, 9u, 0u, 0u,
        7u, 11u, 0u, 0u,
    };
    emissive_layers.payload.element_count = 2u;
    emissive_layers.payload.payload_bytes = sizeof(emissive_records);
    emissive_layers.payload.data = emissive_records;
    assert(validate_frame(&frame, 9u));
    emissive_records[2] = 1u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    emissive_records[2] = 0u;
    emissive_records[4] = 2u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    emissive_records[4] = 7u;
    emissive_records[1] = 0x8000u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    emissive_records[1] = 9u;
    emissive_layers.payload.element_count = 33u;
    emissive_layers.payload.payload_bytes = 528u;
    emissive_layers.payload.data = full_emissive_records;
    const auto too_many_emissive_layers = validate_frame(&frame, 9u);
    assert(too_many_emissive_layers.error == FrameError::FieldTooLarge &&
        too_many_emissive_layers.field_id == 46u);
    emissive_layers.payload.element_count = 0u;
    emissive_layers.payload.payload_bytes = 0u;
    emissive_layers.payload.data = nullptr;
    assert(validate_frame(&frame, 9u));

    // All schema BOOL32 fields require canonical 0/1 values. Test every
    // boolean field independently so a malformed field cannot be masked by
    // an earlier boolean descriptor.
    alignas(8) const std::uint32_t invalid_bool = 2u;
    for (const auto field_id : boolean_fields) {
        auto& field = fields[field_id - 1u];
        field.payload.data = &invalid_bool;
        const auto result = validate_frame(&frame, 9u);
        assert(result.error == FrameError::InvalidCount &&
            result.field_id == field_id);
        field.payload.data = &canonical_bool;
    }
    assert(validate_frame(&frame, 9u));

    // Every array consumed as quads must reject counts that would make
    // as_chunks<4>() silently ignore trailing vertices.
    for (const std::uint32_t id : {39u, 40u, 42u, 49u, 50u, 51u, 52u, 54u}) {
        auto& field = fields[id - 1u];
        field.payload.element_count = 2u;
        field.payload.payload_bytes = field.payload.element_stride * 2u;
        assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
        field.payload.element_count = 4u;
        field.payload.payload_bytes = field.payload.element_stride * 4u;
    }
    assert(validate_frame(&frame, 9u));

    // Run these cases through the same public validator used by the C FFI bridge.
    // Top-level F64/F32 scalar validation rejects NaN and both infinities.
    const std::uint64_t nan64 = 0x7ff8000000000000ull;
    const std::uint64_t positive_inf64 = 0x7ff0000000000000ull;
    const std::uint64_t negative_inf64 = 0xfff0000000000000ull;
    for (const auto bits : {nan64, positive_inf64, negative_inf64}) {
        std::memcpy(payload, &bits, sizeof(bits));
        const auto result = validate_frame(&frame, 9u);
        assert(result.error == FrameError::NonFinite && result.field_id == 1u);
    }
    std::memset(payload, 0, sizeof(payload));
    const double max_finite64 = std::numeric_limits<double>::max();
    fields[0].payload.data = camera_payload;
    std::memcpy(camera_payload, &max_finite64, sizeof(max_finite64));
    assert(validate_frame(&frame, 9u));
    fields[0].payload.data = payload;
    std::memset(camera_payload, 0, sizeof(camera_payload));
    std::memset(payload, 0, sizeof(payload));
    const float max_finite32 = std::numeric_limits<float>::max();
    std::memcpy(payload, &max_finite32, sizeof(max_finite32));
    assert(validate_frame(&frame, 9u));
    std::memset(payload, 0, sizeof(payload));
    const std::uint32_t nan32 = 0x7fc00000u;
    const std::uint32_t positive_inf32 = 0x7f800000u;
    const std::uint32_t negative_inf32 = 0xff800000u;
    for (const auto bits : {nan32, positive_inf32, negative_inf32}) {
        std::memcpy(payload, &bits, sizeof(bits));
        const auto result = validate_frame(&frame, 9u);
        assert(result.error == FrameError::NonFinite && result.field_id == 2u);
    }
    std::memset(payload, 0, sizeof(payload));
    std::memcpy(payload, &expected_yaw, sizeof(expected_yaw));

    // The scanner checks repeated elements, not just the first element.
    fields[28].payload.data = repeated_outline_payload;
    fields[28].payload.element_count = 3u;
    fields[28].payload.payload_bytes = sizeof(repeated_outline_payload);
    const std::uint64_t repeated_nan = nan64;
    std::memcpy(repeated_outline_payload + 48u + 16u, &repeated_nan, sizeof(repeated_nan));
    auto repeated_result = validate_frame(&frame, 9u);
    assert(repeated_result.error == FrameError::NonFinite && repeated_result.field_id == 29u);
    std::memset(repeated_outline_payload, 0, sizeof(repeated_outline_payload));
    fields[28].payload.data = nullptr;
    fields[28].payload.element_count = 0u;
    fields[28].payload.payload_bytes = 0u;

    // Mixed records deliberately contain float-looking integer bit patterns.
    std::memset(entity_payload, 0, sizeof(entity_payload));
    std::memset(weather_payload, 0, sizeof(weather_payload));
    std::memset(pack_payload, 0, sizeof(pack_payload));
    std::memset(entity_payload + 20u, 0x7f, 16u);
    std::memset(weather_payload + 52u, 0x7f, 28u);
    const std::array<std::array<std::uint32_t, 2>, 5> pack_integer_ranges{{
        {{0u, 8u}}, {{16u, 20u}}, {{24u, 36u}}, {{40u, 52u}}, {{60u, 80u}}
    }};
    for (const auto& range : pack_integer_ranges)
        std::memset(pack_payload + range[0], 0x7f, range[1] - range[0]);
    assert(validate_frame(&frame, 9u));
    fields[38].payload.data = entity_payload;
    fields[38].payload.element_count = 1u;
    fields[38].payload.payload_bytes = kExpectedStrides[39u];
    std::memcpy(entity_payload, &nan32, sizeof(nan32));
    auto entity_result = validate_frame(&frame, 9u);
    assert(entity_result.error == FrameError::InvalidCount && entity_result.field_id == 39u);
    // Restore a valid quad batch before continuing with the remaining fields.
    fields[38].payload.element_count = 4u;
    fields[38].payload.payload_bytes = kExpectedStrides[39u] * 4u;
    fields[38].payload.data = entity_payload;
    std::memcpy(entity_payload, &nan32, sizeof(nan32));
    auto entity_nonfinite = validate_frame(&frame, 9u);
    assert(entity_nonfinite.error == FrameError::NonFinite && entity_nonfinite.field_id == 39u);
    std::memset(entity_payload, 0, sizeof(entity_payload));
    assert(validate_frame(&frame, 9u));

    // Weather has a distinct wire record and its own finite-field validation.
    fields[41].payload.element_count = 4u;
    fields[41].payload.payload_bytes = kExpectedStrides[42u] * 4u;
    fields[41].payload.data = weather_payload;
    std::memcpy(weather_payload + 4u, &nan32, sizeof(nan32));
    auto weather_result = validate_frame(&frame, 9u);
    assert(weather_result.error == FrameError::NonFinite && weather_result.field_id == 42u);
    std::memset(weather_payload, 0, sizeof(weather_payload));
    assert(validate_frame(&frame, 9u));
    std::memset(entity_payload, 0, sizeof(entity_payload));
    std::memset(weather_payload, 0, sizeof(weather_payload));
    std::memcpy(pack_payload + 8u, &nan32, sizeof(nan32));
    auto pack_result = validate_frame(&frame, 9u);
    assert(pack_result.error == FrameError::NonFinite && pack_result.field_id == 57u);
    std::memset(pack_payload, 0, sizeof(pack_payload));

    // Clouds optional payload: UV, camera and partial tick are finite-checked.
    clouds_payload[88] = 1u;
    fields[46].payload.data = clouds_payload;
    fields[46].payload.element_count = 1u;
    fields[46].payload.payload_bytes = 89u;
    std::memcpy(clouds_payload + 16u, &nan32, sizeof(nan32));
    auto clouds_result = validate_frame(&frame, 9u);
    assert(clouds_result.error == FrameError::NonFinite && clouds_result.field_id == 47u);
    std::memset(clouds_payload + 16u, 0, 4u);
    assert(validate_frame(&frame, 9u));
    // Lightning nested bolt coordinates are F64 and must preserve NonFinite.
    const std::uint32_t bolt_offset = 16u, bolt_count = 1u;
    std::memcpy(lightning_payload, &bolt_offset, sizeof(bolt_offset));
    std::memcpy(lightning_payload + 4u, &bolt_count, sizeof(bolt_count));
    fields[47].payload.payload_bytes = 48u;
    std::memcpy(lightning_payload + 16u, &nan64, sizeof(nan64));
    auto lightning_bolt_result = validate_frame(&frame, 9u);
    assert(lightning_bolt_result.error == FrameError::NonFinite && lightning_bolt_result.field_id == 48u);
    std::memset(lightning_payload, 0, sizeof(lightning_payload));
    fields[47].payload.payload_bytes = 16u;
    assert(validate_frame(&frame, 9u));

    // Nested composite and screen records preserve the same typed error.
    std::memcpy(hud_payload + 8u, &nan32, sizeof(nan32));
    auto hud_result = validate_frame(&frame, 9u);
    assert(hud_result.error == FrameError::NonFinite && hud_result.field_id == 35u);
    std::memset(hud_payload, 0, sizeof(hud_payload));
    std::memcpy(screen_payload, &nan32, sizeof(nan32));
    fields[55].payload.data = screen_payload;
    auto screen_result = validate_frame(&frame, 9u);
    assert(screen_result.error == FrameError::NonFinite && screen_result.field_id == 56u);
    std::memset(screen_payload, 0, sizeof(screen_payload));
    fields[55].payload.data = payload;
    std::memcpy(lightning_payload + 8u, &nan32, sizeof(nan32));
    auto lightning_result = validate_frame(&frame, 9u);
    assert(lightning_result.error == FrameError::NonFinite && lightning_result.field_id == 48u);
    std::memset(lightning_payload, 0, sizeof(lightning_payload));
    std::memcpy(border_payload, &nan32, sizeof(nan32));
    auto border_result = validate_frame(&frame, 9u);
    assert(border_result.error == FrameError::NonFinite && border_result.field_id == 58u);
    std::memset(border_payload, 0, sizeof(border_payload));
    std::memcpy(post_payload + 12u, &nan32, sizeof(nan32));
    auto post_result = validate_frame(&frame, 9u);
    assert(post_result.error == FrameError::NonFinite && post_result.field_id == 71u);
    std::memset(post_payload, 0, sizeof(post_payload));
    assert(validate_frame(&frame, 9u));

    fields[34].payload.payload_bytes = kExpectedStrides[35u] + 64u;
    assert(validate_frame(&frame, 9u));
    fields[1].payload.payload_bytes += 4u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidStride);
    fields[1].payload.payload_bytes -= 4u;
    fields[34].payload.payload_bytes = kExpectedStrides[35u] - 1u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidStride);
    fields[34].payload.payload_bytes = kExpectedStrides[35u] + 40u;

    FrameViewV1 view;
    assert(view.bind(&frame, 9u));
    const std::uint8_t* hud_arena = nullptr;
    std::uint32_t hud_arena_bytes = 0u;
    assert(view.read_composite(
        FrameFieldId::Hud, kExpectedValueTypes[35], &hud_arena, &hud_arena_bytes));
    assert(hud_arena == hud_payload && hud_arena_bytes == kExpectedStrides[35u] + 40u);

    // Optional composite arenas expose their full bounded extent when present
    // and canonical empty outputs when absent.
    const std::uint8_t* clouds_arena = payload;
    std::uint32_t clouds_arena_bytes = 99u;
    bool clouds_present = false;
    assert(view.read_optional_composite(
        FrameFieldId::Clouds, kExpectedValueTypes[47], &clouds_arena,
        &clouds_arena_bytes, &clouds_present));
    assert(clouds_present && clouds_arena == clouds_payload &&
        clouds_arena_bytes == 89u);
    fields[46].payload.element_count = 0u;
    fields[46].payload.payload_bytes = 0u;
    fields[46].payload.data = nullptr;
    clouds_arena = payload;
    clouds_arena_bytes = 99u;
    clouds_present = true;
    assert(view.read_optional_composite(
        FrameFieldId::Clouds, kExpectedValueTypes[47], &clouds_arena,
        &clouds_arena_bytes, &clouds_present));
    assert(!clouds_present && clouds_arena == nullptr &&
        clouds_arena_bytes == 0u);
    fields[46].payload.element_count = 1u;
    fields[46].payload.payload_bytes = 89u;
    fields[46].payload.data = clouds_payload;

    const std::uint8_t* border_arena = nullptr;
    std::uint32_t border_arena_bytes = 0u;
    bool border_present = false;
    assert(view.read_optional_composite(
        FrameFieldId::Border, kExpectedValueTypes[58], &border_arena,
        &border_arena_bytes, &border_present));
    assert(border_present && border_arena == border_payload &&
        border_arena_bytes == kExpectedStrides[58]);
    fields[57].payload.element_count = 0u;
    fields[57].payload.payload_bytes = 0u;
    fields[57].payload.data = nullptr;
    border_arena = border_payload;
    border_arena_bytes = 99u;
    border_present = true;
    assert(view.read_optional_composite(
        FrameFieldId::Border, kExpectedValueTypes[58], &border_arena,
        &border_arena_bytes, &border_present));
    assert(!border_present && border_arena == nullptr &&
        border_arena_bytes == 0u);
    fields[57].payload.element_count = 1u;
    fields[57].payload.payload_bytes = kExpectedStrides[58];
    fields[57].payload.data = border_payload;
    HudBatchV1 hud_header{};
    assert(view.read_composite_header(
        FrameFieldId::Hud, kExpectedValueTypes[35], &hud_header));
    assert(hud_header.vertices.offset == 0u && hud_header.vertices.element_count == 0u);
    assert(!view.read_composite_header(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &hud_header));
    hud_arena = hud_payload;
    hud_arena_bytes = 77u;
    assert(!view.read_composite(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &hud_arena, &hud_arena_bytes));
    assert(hud_arena == nullptr && hud_arena_bytes == 0u);
    hud_arena_bytes = 66u;
    assert(!view.read_composite(
        FrameFieldId::Hud, kExpectedValueTypes[35], nullptr, &hud_arena_bytes));
    assert(hud_arena_bytes == 0u);
    const std::uint8_t* nested_vertices = nullptr;
    std::uint32_t nested_bytes = 0u;
    assert(view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(nested_vertices == hud_payload + 88u && nested_bytes == 36u);
    HudVertexWireFixture typed_vertex{};
    assert(view.read_nested_element(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 0u, 36u, &typed_vertex));
    assert(typed_vertex.pos[0] == 0.0f);
    assert(!view.read_nested_element(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 0u, 35u, &typed_vertex));
    assert(!view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 89u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    nested_vertices = hud_payload;
    nested_bytes = 55u;
    assert(!view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 120u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(nested_vertices == nullptr && nested_bytes == 0u);
    nested_bytes = 67u;
    assert(!view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 36u, 36u,
        nullptr, &nested_bytes));
    assert(nested_bytes == 0u);
    assert(view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 0u, 0u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(nested_vertices == nullptr && nested_bytes == 0u);
    float decoded_yaw = 0.0f;
    assert(view.read_scalar(FrameFieldId::Yaw, &decoded_yaw));
    assert(decoded_yaw == expected_yaw);
    // Fixed-size scalar readers must reject trailing bytes even if a caller
    // mutates a descriptor after bind(). Composite arenas have separate readers.
    fields[1].payload.payload_bytes += sizeof(std::uint32_t);
    float trailing_yaw = 0.0f;
    assert(!view.read_scalar_typed(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &trailing_yaw));
    assert(!view.read_scalar(FrameFieldId::Yaw, &trailing_yaw));
    fields[1].payload.payload_bytes -= sizeof(std::uint32_t);

    // Optional scalar decoding distinguishes a legal absent value from a
    // malformed descriptor and clears stale outputs on every failed read.
    float water_plane = 123.0f;
    bool water_plane_present = true;
    assert(view.read_optional_value_typed(
        FrameFieldId::WaterPlane, kExpectedValueTypes[18], &water_plane,
        &water_plane_present));
    assert(!water_plane_present && water_plane == 0.0f);
    const float expected_water_plane = 63.25f;
    std::memcpy(payload, &expected_water_plane, sizeof(expected_water_plane));
    fields[17].payload.data = payload;
    fields[17].payload.element_count = 1u;
    fields[17].payload.payload_bytes = sizeof(expected_water_plane);
    assert(view.bind(&frame, 9u));
    assert(view.read_optional_value_typed(
        FrameFieldId::WaterPlane, kExpectedValueTypes[18], &water_plane,
        &water_plane_present));
    assert(water_plane_present && water_plane == expected_water_plane);
    // Optional fixed-size scalars already require exact payload length; pin
    // that contract against trailing bytes and stale output reuse.
    fields[17].payload.payload_bytes += sizeof(std::uint32_t);
    water_plane = 88.0f;
    water_plane_present = true;
    assert(!view.read_optional_value_typed(
        FrameFieldId::WaterPlane, kExpectedValueTypes[18], &water_plane,
        &water_plane_present));
    assert(!water_plane_present && water_plane == 0.0f);
    fields[17].payload.payload_bytes -= sizeof(std::uint32_t);

    // Fixed-size optional records use the same typed path as scalar options.
    const std::array<float, 4> expected_end_sky{{1.0f, 2.0f, 3.0f, 4.0f}};
    std::memcpy(payload, expected_end_sky.data(), sizeof(expected_end_sky));
    std::array<float, 4> decoded_end_sky{{99.0f, 99.0f, 99.0f, 99.0f}};
    bool end_sky_present = false;
    assert(view.read_optional_value_typed(
        FrameFieldId::EndSkySprite, kExpectedValueTypes[24],
        &decoded_end_sky, &end_sky_present));
    assert(end_sky_present && decoded_end_sky == expected_end_sky);
    fields[23].payload.element_count = 0u;
    fields[23].payload.payload_bytes = 0u;
    fields[23].payload.data = nullptr;
    decoded_end_sky.fill(99.0f);
    end_sky_present = true;
    assert(view.read_optional_value_typed(
        FrameFieldId::EndSkySprite, kExpectedValueTypes[24],
        &decoded_end_sky, &end_sky_present));
    const std::array<float, 4> zero_end_sky{};
    assert(!end_sky_present && decoded_end_sky == zero_end_sky);
    fields[23].payload.element_count = 1u;
    fields[23].payload.payload_bytes = sizeof(expected_end_sky);
    fields[23].payload.data = payload;

    // The remaining optional fixed records share the same typed accessor.
    const std::array<float, 2> expected_environment_fog{{12.0f, 96.0f}};
    std::memcpy(payload, expected_environment_fog.data(), sizeof(expected_environment_fog));
    fields[24].payload.data = payload;
    fields[24].payload.element_count = 1u;
    fields[24].payload.payload_bytes = sizeof(expected_environment_fog);
    std::array<float, 2> decoded_environment_fog{};
    bool environment_fog_present = false;
    assert(view.read_optional_value_typed(
        FrameFieldId::EnvironmentFog, kExpectedValueTypes[25],
        &decoded_environment_fog, &environment_fog_present));
    assert(environment_fog_present && decoded_environment_fog == expected_environment_fog);

    FogDataV1 expected_fog{};
    expected_fog.color[0] = 0.25f;
    expected_fog.color[3] = 1.0f;
    expected_fog.environmental_start = 4.0f;
    expected_fog.environmental_end = 48.0f;
    expected_fog.render_distance_start = 8.0f;
    expected_fog.render_distance_end = 128.0f;
    expected_fog.sky_end = 160.0f;
    expected_fog.cloud_end = 192.0f;
    std::memcpy(payload, &expected_fog, sizeof(expected_fog));
    fields[26].payload.data = payload;
    fields[26].payload.element_count = 1u;
    fields[26].payload.payload_bytes = sizeof(expected_fog);
    FogDataV1 decoded_fog{};
    bool fog_present = false;
    assert(view.read_optional_value_typed(
        FrameFieldId::Fog, kExpectedValueTypes[27], &decoded_fog,
        &fog_present));
    assert(fog_present && std::memcmp(&decoded_fog, &expected_fog, sizeof(expected_fog)) == 0);

    std::array<float, 17> expected_stars{};
    expected_stars[0] = 1.0f;
    expected_stars[16] = 0.75f;
    std::memcpy(payload, expected_stars.data(), sizeof(expected_stars));
    fields[52].payload.data = payload;
    fields[52].payload.element_count = 1u;
    fields[52].payload.payload_bytes = sizeof(expected_stars);
    std::array<float, 17> decoded_stars{};
    bool stars_present = false;
    assert(view.read_optional_value_typed(
        FrameFieldId::Stars, kExpectedValueTypes[53], &decoded_stars,
        &stars_present));
    assert(stars_present && decoded_stars == expected_stars);

    const float expected_menu_blur = 3.5f;
    std::memcpy(payload, &expected_menu_blur, sizeof(expected_menu_blur));
    fields[67].payload.data = payload;
    fields[67].payload.element_count = 1u;
    fields[67].payload.payload_bytes = sizeof(expected_menu_blur);
    float decoded_menu_blur = 0.0f;
    bool menu_blur_present = false;
    assert(view.read_optional_value_typed(
        FrameFieldId::MenuBlur, kExpectedValueTypes[68],
        &decoded_menu_blur, &menu_blur_present));
    assert(menu_blur_present && decoded_menu_blur == expected_menu_blur);

    fields[17].payload.element_count = 2u;
    fields[17].payload.payload_bytes = sizeof(expected_water_plane) * 2u;
    water_plane = 88.0f;
    water_plane_present = true;
    assert(!view.read_optional_value_typed(
        FrameFieldId::WaterPlane, kExpectedValueTypes[18], &water_plane,
        &water_plane_present));
    assert(!water_plane_present && water_plane == 0.0f);
    fields[17].payload.element_count = 0u;
    fields[17].payload.payload_bytes = 0u;
    fields[17].payload.data = nullptr;
    // This shared fixture also backs debug-line records below; restore its
    // original first float after exercising the optional water-plane value.
    std::memcpy(payload, &expected_yaw, sizeof(expected_yaw));
    assert(view.bind(&frame, 9u));
    assert(view.frame_id() == 1u);
    assert(view.window_generation() == 9u);
    assert(view.drawable_width() == 320u && view.drawable_height() == 240u);
    // The unified consumer view must enumerate all 71 fields without losing
    // type/count/stride metadata, including canonical empty collections.
    for (std::uint32_t id = 1u; id <= kFieldCount; ++id) {
        FrameFieldBytesV1 bytes{};
        assert(view.read_field_bytes(static_cast<FrameFieldId>(id), &bytes));
        assert(bytes.field_id == id);
        assert(bytes.value_type == kExpectedValueTypes[id]);
        assert(bytes.element_type == bytes.value_type);
        assert(bytes.element_stride == kExpectedStrides[id]);
        assert(bytes.payload_bytes >=
            static_cast<std::uint64_t>(bytes.element_count) * bytes.element_stride);
    }
    std::array<FrameFieldBytesV1, kFieldCount> all_fields{};
    std::uint32_t failed_field = 99u;
    assert(view.read_all_fields(all_fields.data(), kFieldCount, &failed_field));
    assert(failed_field == 0u);
    for (std::uint32_t id = 1u; id <= kFieldCount; ++id) {
        assert(all_fields[id - 1u].field_id == id);
        assert(all_fields[id - 1u].value_type == kExpectedValueTypes[id]);
        assert(all_fields[id - 1u].element_stride == kExpectedStrides[id]);
    }
    all_fields[0].field_id = 99u;
    failed_field = 0u;
    assert(!view.read_all_fields(all_fields.data(), kFieldCount - 1u, &failed_field));
    assert(failed_field == kFieldCount - 1u);
    assert(all_fields[0].field_id == 0u);
    FrameFieldBytesV1 invalid_bytes{};
    invalid_bytes.field_id = 99u;
    assert(!view.read_field_bytes(static_cast<FrameFieldId>(0), &invalid_bytes));
    assert(invalid_bytes.field_id == 0u && invalid_bytes.data == nullptr);
    // first_person and yaw both occupy four bytes, but have different ABI
    // value types. A size-only read must not permit cross-type reinterpretation.
    std::uint32_t first_person = 0u;
    assert(view.read_scalar_typed(
        FrameFieldId::FirstPerson, kExpectedValueTypes[7], &first_person));
    assert(!view.read_scalar_typed(
        FrameFieldId::FirstPerson, kExpectedValueTypes[2], &first_person));
    const auto* empty_outline = view.field(FrameFieldId::Outline);
    assert(empty_outline && empty_outline->payload.element_count == 0u);
    const std::uint8_t* outline_bytes = nullptr;
    std::uint32_t outline_count = 99u, outline_stride = 0u;
    assert(view.read_array_bytes(
        FrameFieldId::Outline, kExpectedValueTypes[29], &outline_bytes,
        &outline_count, &outline_stride));
    assert(outline_count == 0u && outline_bytes == nullptr && outline_stride == 48u);
    outline_bytes = payload;
    outline_count = 88u;
    outline_stride = 99u;
    assert(!view.read_array_bytes(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &outline_bytes,
        &outline_count, &outline_stride));
    assert(outline_bytes == nullptr && outline_count == 0u && outline_stride == 0u);
    outline_count = 68u;
    outline_stride = 69u;
    assert(!view.read_array_bytes(
        FrameFieldId::Outline, kExpectedValueTypes[29], nullptr,
        &outline_count, &outline_stride));
    assert(outline_count == 0u && outline_stride == 0u);
    std::array<float, 8> debug_line{};
    std::uint32_t debug_line_count = 0u;
    assert(view.read_array_element_typed(
        FrameFieldId::DebugLines, kExpectedValueTypes[32], 0u,
        &debug_line, &debug_line_count));
    assert(debug_line_count == 1u && debug_line[0] == expected_yaw);
    // Dynamic-light and End-portal entries are both 16 bytes but are not
    // interchangeable ABI records.
    std::array<float, 4> dynamic_light{};
    std::uint32_t dynamic_light_count = 0u;
    assert(view.read_array_element_typed(
        FrameFieldId::DynamicLights, kExpectedValueTypes[44], 0u,
        &dynamic_light, &dynamic_light_count));
    assert(dynamic_light_count == 1u);
    dynamic_light_count = 99u;
    assert(!view.read_array_element_typed(
        FrameFieldId::DynamicLights, kExpectedValueTypes[61], 0u,
        &dynamic_light, &dynamic_light_count));
    assert(dynamic_light_count == 0u);
    float wrong_output = 0.0f;
    assert(!view.read_scalar(FrameFieldId::Outline, &wrong_output));

    // A failed rebind must invalidate the old borrowed descriptor; otherwise
    // callers could keep reading a previous frame after a rejected packet.
    auto invalid_rebind = frame;
    invalid_rebind.frame_flags = 1u;
    assert(!view.bind(&invalid_rebind, 9u));
    assert(view.field(FrameFieldId::Yaw) == nullptr);
    assert(view.bind(&frame, 9u));

    frame.struct_size += 4u;
    assert(validate_frame(&frame, 9u).error == FrameError::BadStructSize);
    frame.struct_size = sizeof(frame);
    frame.field_count = kFieldCount - 1u;
    assert(validate_frame(&frame, 9u).error == FrameError::BadFieldCount);
    frame.field_count = kFieldCount;
    const auto* saved_fields = frame.fields;
    frame.fields = nullptr;
    assert(validate_frame(&frame, 9u).error == FrameError::NullFields);
    frame.fields = saved_fields;

    alignas(8) std::uint8_t unaligned_descriptor[sizeof(PavoGles2FrameV1) + 8u] = {};
    std::memcpy(unaligned_descriptor + 1u, &frame, sizeof(frame));
    const auto* unaligned_frame =
        reinterpret_cast<const PavoGles2FrameV1*>(unaligned_descriptor + 1u);
    assert(validate_frame(unaligned_frame, 9u).error == FrameError::MisalignedDescriptor);
    auto misaligned_fields_frame = frame;
    misaligned_fields_frame.fields = reinterpret_cast<const PavoFrameFieldV1*>(
        reinterpret_cast<const std::uint8_t*>(fields) + 1u);
    assert(validate_frame(&misaligned_fields_frame, 9u).error == FrameError::MisalignedDescriptor);

    assert(validate_frame(nullptr, 9u).error == FrameError::NullFrame);
    assert(validate_frame(&frame, 8u).error == FrameError::StaleWindow);
    frame.abi_version = 2u;
    assert(validate_frame(&frame, 9u).error == FrameError::BadAbiVersion);
    frame.abi_version = kAbiVersion;
    frame.frame_flags = 1u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidFrameFlags);
    frame.frame_flags = 0u;
    assert(validate_frame(&frame, 9u));
    frame.drawable_width = 0u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidDimensions);
    frame.drawable_width = 320u;
    fields[4].field_id = 4u;
    assert(validate_frame(&frame, 9u).error == FrameError::FieldOrder);
    fields[4].field_id = 5u;
    fields[4].value_type++;
    assert(validate_frame(&frame, 9u).error == FrameError::WrongValueType);
    fields[4].value_type = kExpectedValueTypes[5];
    fields[4].payload.element_type++;
    assert(validate_frame(&frame, 9u).error == FrameError::WrongValueType);
    fields[4].payload.element_type = fields[4].value_type;
    fields[4].payload.element_count = 0u;
    assert(validate_frame(&frame, 9u).error == FrameError::NullPayload);
    fields[4].payload.element_count = 2u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    fields[4].payload.element_count = 1u;
    fields[4].payload.element_stride = 0u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidStride);
    fields[4].payload.element_stride = kExpectedStrides[5u];
    fields[28].payload.element_count = kMaxFieldBytes / kExpectedStrides[29u] + 1u;
    fields[28].payload.payload_bytes = fields[28].payload.element_count * kExpectedStrides[29u];
    fields[28].payload.data = payload;
    assert(validate_frame(&frame, 9u).error == FrameError::FieldTooLarge);
    fields[28].payload.element_count = 0u;
    fields[28].payload.payload_bytes = 0u;
    fields[28].payload.data = nullptr;
    fields[4].payload.data = reinterpret_cast<const void*>(
        reinterpret_cast<std::uintptr_t>(payload) + 4u);
    assert(validate_frame(&frame, 9u).error == FrameError::MisalignedPayload);
    fields[4].payload.data = nullptr;
    assert(validate_frame(&frame, 9u).error == FrameError::NullPayload);
    fields[4].payload.data = payload;

    fields[17].payload.element_count = 2u;
    fields[17].payload.payload_bytes = 8u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    fields[17].payload.element_count = 0u;
    fields[17].payload.payload_bytes = 0u;

    fields[28].payload.element_count = kMaxFieldBytes / kExpectedStrides[29u];
    fields[28].payload.payload_bytes = fields[28].payload.element_count * kExpectedStrides[29u];
    fields[31].payload.element_count = kMaxFieldBytes / kExpectedStrides[32u];
    fields[31].payload.payload_bytes = fields[31].payload.element_count * kExpectedStrides[32u];
    fields[28].payload.data = payload;
    fields[31].payload.data = payload;
    assert(validate_frame(&frame, 9u).error == FrameError::FrameTooLarge);
    fields[28].payload.element_count = 0u;
    fields[28].payload.payload_bytes = 0u;
    fields[31].payload.element_count = 1u;
    fields[31].payload.payload_bytes = kExpectedStrides[32u];
    fields[28].payload.data = nullptr;
    // Field 58 is an optional composite arena: the fixed 364-byte header is
    // followed by an aligned, bounded list of at most four unique side IDs.
    std::array<std::uint8_t, 372> border_arena_fixture{};
    const std::uint32_t border_offset = 368u, border_count = 1u, border_side = 3u;
    std::memcpy(border_arena_fixture.data() + 356u, &border_offset, sizeof(border_offset));
    std::memcpy(border_arena_fixture.data() + 360u, &border_count, sizeof(border_count));
    std::memcpy(border_arena_fixture.data() + 368u, &border_side, sizeof(border_side));
    assert(validate_border_arena(border_arena_fixture.data(), static_cast<std::uint32_t>(border_arena_fixture.size())));
    const std::uint32_t duplicate_sides[2] = {2u, 2u};
    std::array<std::uint8_t, 376> duplicate_border{};
    const std::uint32_t duplicate_offset = 368u, duplicate_count = 2u;
    std::memcpy(duplicate_border.data() + 356u, &duplicate_offset, sizeof(duplicate_offset));
    std::memcpy(duplicate_border.data() + 360u, &duplicate_count, sizeof(duplicate_count));
    std::memcpy(duplicate_border.data() + 368u, duplicate_sides, sizeof(duplicate_sides));
    assert(!validate_border_arena(duplicate_border.data(), static_cast<std::uint32_t>(duplicate_border.size())));
    const std::uint32_t too_many_sides = 5u;
    std::memcpy(duplicate_border.data() + 360u, &too_many_sides, sizeof(too_many_sides));
    assert(!validate_border_arena(duplicate_border.data(), static_cast<std::uint32_t>(duplicate_border.size())));
    const std::uint32_t unaligned_offset = 369u;
    std::memcpy(duplicate_border.data() + 356u, &unaligned_offset, sizeof(unaligned_offset));
    std::memcpy(duplicate_border.data() + 360u, &duplicate_count, sizeof(duplicate_count));
    assert(!validate_border_arena(duplicate_border.data(), static_cast<std::uint32_t>(duplicate_border.size())));
    std::array<std::uint8_t, 380> noncanonical_gap{};
    const std::uint32_t gap_offset = 376u, one_side = 1u;
    std::memcpy(noncanonical_gap.data() + 356u, &gap_offset, sizeof(gap_offset));
    std::memcpy(noncanonical_gap.data() + 360u, &border_count, sizeof(border_count));
    std::memcpy(noncanonical_gap.data() + 376u, &one_side, sizeof(one_side));
    assert(!validate_border_arena(noncanonical_gap.data(), static_cast<std::uint32_t>(noncanonical_gap.size())));
    auto dirty_border_padding = border_arena_fixture;
    dirty_border_padding[364] = 1u;
    assert(!validate_border_arena(dirty_border_padding.data(), static_cast<std::uint32_t>(dirty_border_padding.size())));

    return 0;
}
