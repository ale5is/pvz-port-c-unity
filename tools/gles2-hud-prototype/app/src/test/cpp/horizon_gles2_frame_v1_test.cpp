#include "horizon_gles2_frame_v1.h"
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>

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
    alignas(8) static std::uint8_t payload[512] = {0};
    alignas(8) static std::uint8_t hud_payload[256] = {0};
    alignas(8) static std::uint8_t lightning_payload[64] = {0};
    alignas(8) static std::uint8_t post_payload[128] = {0};
    alignas(8) static std::uint8_t clouds_payload[128] = {0};
    alignas(8) static std::uint8_t border_payload[384] = {0};
    alignas(8) static std::uint8_t screen_payload[200] = {0};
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
    screen_payload[192] = 2u;
    assert(!validate_screen_quads(screen_payload, sizeof(screen_payload)));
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
    fields[34].payload.payload_bytes = kExpectedStrides[35u];
    fields[46].payload.element_count = 0u;
    fields[46].payload.payload_bytes = 0u;
    fields[46].payload.data = nullptr;
    fields[47].payload.data = lightning_payload;
    fields[57].payload.data = border_payload;
    fields[70].payload.data = post_payload;
    const float expected_yaw = 37.5f;
    std::memcpy(payload, &expected_yaw, sizeof(expected_yaw));
    const std::uint32_t bad_hud_offset = 80u, bad_hud_count = 1u;
    std::memcpy(hud_payload, &bad_hud_offset, sizeof(bad_hud_offset));
    std::memcpy(hud_payload + 4, &bad_hud_count, sizeof(bad_hud_count));
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidCount);
    std::memset(hud_payload, 0, sizeof(hud_payload));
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
    HudBatchV1 hud_header{};
    assert(view.read_composite_header(
        FrameFieldId::Hud, kExpectedValueTypes[35], &hud_header));
    assert(hud_header.vertices.offset == 0u && hud_header.vertices.element_count == 0u);
    assert(!view.read_composite_header(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &hud_header));
    assert(!view.read_composite(
        FrameFieldId::Yaw, kExpectedValueTypes[2], &hud_arena, &hud_arena_bytes));
    const std::uint8_t* nested_vertices = nullptr;
    std::uint32_t nested_bytes = 0u;
    assert(view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(nested_vertices == hud_payload + 88u && nested_bytes == 36u);
    const HudVertexWireFixture* typed_vertices = nullptr;
    assert(view.read_nested_array(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 36u, &typed_vertices));
    assert(reinterpret_cast<const std::uint8_t*>(typed_vertices) == hud_payload + 88u);
    assert(!view.read_nested_array(
        FrameFieldId::Hud, kExpectedValueTypes[35], 88u, 1u, 35u, &typed_vertices));
    assert(!view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 89u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(!view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 120u, 1u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(view.read_nested_span(
        FrameFieldId::Hud, kExpectedValueTypes[35], 0u, 0u, 36u, 36u,
        &nested_vertices, &nested_bytes));
    assert(nested_vertices == nullptr && nested_bytes == 0u);
    float decoded_yaw = 0.0f;
    assert(view.read_scalar(FrameFieldId::Yaw, &decoded_yaw));
    assert(decoded_yaw == expected_yaw);
    // first_person and yaw both occupy four bytes, but have different ABI
    // value types. A size-only read must not permit cross-type reinterpretation.
    std::uint32_t first_person = 0u;
    assert(view.read_scalar_typed(
        FrameFieldId::FirstPerson, kExpectedValueTypes[7], &first_person));
    assert(!view.read_scalar_typed(
        FrameFieldId::FirstPerson, kExpectedValueTypes[2], &first_person));
    const auto* empty_outline = view.field(FrameFieldId::Outline);
    assert(empty_outline && empty_outline->payload.element_count == 0u);
    const std::array<double, 6>* outline_data = nullptr;
    std::uint32_t outline_count = 99u;
    assert(view.read_array(FrameFieldId::Outline, &outline_data, &outline_count));
    assert(outline_count == 0u && outline_data == nullptr);
    const std::array<float, 8>* debug_lines = nullptr;
    std::uint32_t debug_line_count = 0u;
    assert(view.read_array(FrameFieldId::DebugLines, &debug_lines, &debug_line_count));
    assert(debug_line_count == 1u && debug_lines != nullptr);
    // Dynamic-light and End-portal entries are both 16 bytes but are not
    // interchangeable ABI records.
    const std::array<float, 4>* dynamic_lights = nullptr;
    std::uint32_t dynamic_light_count = 0u;
    assert(view.read_array_typed(
        FrameFieldId::DynamicLights, kExpectedValueTypes[44],
        &dynamic_lights, &dynamic_light_count));
    assert(dynamic_light_count == 1u && dynamic_lights != nullptr);
    assert(!view.read_array_typed(
        FrameFieldId::DynamicLights, kExpectedValueTypes[61],
        &dynamic_lights, &dynamic_light_count));
    float wrong_output = 0.0f;
    assert(!view.read_scalar(FrameFieldId::Outline, &wrong_output));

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

    assert(validate_frame(nullptr, 9u).error == FrameError::NullFrame);
    assert(validate_frame(&frame, 8u).error == FrameError::StaleWindow);
    frame.abi_version = 2u;
    assert(validate_frame(&frame, 9u).error == FrameError::BadAbiVersion);
    frame.abi_version = kAbiVersion;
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
    return 0;
}
