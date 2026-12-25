#include "horizon_gles2_frame_v1.h"

#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

using namespace pavo::gles2::abi_v1;

namespace {

bool read_exact(std::istream& input, void* output, std::size_t size) {
    return static_cast<bool>(input.read(static_cast<char*>(output), static_cast<std::streamsize>(size)));
}

template <typename T>
bool read_le(std::istream& input, T* output) {
    static_assert(std::is_unsigned_v<T>);
    std::array<std::uint8_t, sizeof(T)> bytes{};
    if (!read_exact(input, bytes.data(), bytes.size())) return false;
    T value = 0;
    for (std::size_t i = 0; i < bytes.size(); ++i)
        value |= static_cast<T>(bytes[i]) << (i * 8u);
    *output = value;
    return true;
}

bool require(bool condition, const char* message) {
    if (!condition) std::cerr << "Frame v1 Rust-to-C++ fixture: " << message << '\n';
    return condition;
}

template <typename T, std::size_t N>
bool read_and_compare(
    const FrameViewV1& view, FrameFieldId id, std::uint32_t type,
    const std::array<T, N>& expected, const char* name) {
    std::array<T, N> actual{};
    if (!view.read_scalar_typed(id, type, &actual)) {
        std::cerr << "Frame v1 typed read failed: " << name << '\n';
        return false;
    }
    if (std::memcmp(actual.data(), expected.data(), sizeof(actual)) != 0) {
        std::cerr << "Frame v1 bit comparison failed: " << name << '\n';
        return false;
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "usage: frame-v1-rust-fixture-test <fixture.bin>\n";
        return 2;
    }
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) return require(false, "cannot open Rust fixture") ? 0 : 1;

    std::array<char, 8> magic{};
    if (!read_exact(input, magic.data(), magic.size()) ||
        magic != std::array<char, 8>{{'P', 'A', 'V', 'O', 'F', 'V', '1', '\0'}})
        return require(false, "bad or truncated fixture magic") ? 0 : 1;

    std::uint32_t struct_size = 0, abi_version = 0, generation = 0;
    std::uint32_t width = 0, height = 0, frame_flags = 0, storage_size = 0, field_count = 0;
    std::uint64_t frame_id = 0;
    if (!read_le(input, &struct_size) || !read_le(input, &abi_version) ||
        !read_le(input, &generation) || !read_le(input, &frame_id) ||
        !read_le(input, &width) || !read_le(input, &height) ||
        !read_le(input, &frame_flags) ||
        !read_le(input, &storage_size) || !read_le(input, &field_count) ||
        struct_size != sizeof(PavoGles2FrameV1) || abi_version != kAbiVersion ||
        frame_flags != 0u || field_count != kFieldCount ||
        storage_size > kMaxFrameBytes || (storage_size & 7u) != 0u)
        return require(false, "truncated or invalid fixture header") ? 0 : 1;

    struct FieldRecord {
        std::uint32_t id, type, count, stride, payload_bytes, offset;
    };
    std::array<FieldRecord, kFieldCount> records{};
    std::uint64_t previous_end = 0;
    for (std::uint32_t i = 0; i < kFieldCount; ++i) {
        auto& record = records[i];
        if (!read_le(input, &record.id) || !read_le(input, &record.type) ||
            !read_le(input, &record.count) || !read_le(input, &record.stride) ||
            !read_le(input, &record.payload_bytes) || !read_le(input, &record.offset))
            return require(false, "truncated field metadata") ? 0 : 1;
        if (record.id != i + 1u || record.type != kExpectedValueTypes[record.id] ||
            record.stride != kExpectedStrides[record.id] ||
            (record.offset & 7u) != 0u ||
            record.offset < previous_end ||
            static_cast<std::uint64_t>(record.offset) + record.payload_bytes > storage_size)
            return require(false, "field metadata, stride, alignment or bounds mismatch") ? 0 : 1;
        if (record.payload_bytes < static_cast<std::uint64_t>(record.count) * record.stride)
            return require(false, "field payload is shorter than count × stride") ? 0 : 1;
        previous_end = static_cast<std::uint64_t>(record.offset) + record.payload_bytes;
    }

    std::vector<std::uint64_t> storage_words((storage_size + 7u) / 8u);
    auto* storage = reinterpret_cast<std::uint8_t*>(storage_words.data());
    if (!read_exact(input, storage, storage_size) || input.peek() != std::char_traits<char>::eof())
        return require(false, "truncated fixture storage or unexpected trailing bytes") ? 0 : 1;

    std::vector<PavoFrameFieldV1> fields(kFieldCount);
    for (std::uint32_t i = 0; i < kFieldCount; ++i) {
        const auto& record = records[i];
        auto& field = fields[i];
        field.field_id = record.id;
        field.value_type = record.type;
        field.payload.element_count = record.count;
        field.payload.element_stride = record.stride;
        field.payload.element_type = record.type;
        field.payload.payload_bytes = record.payload_bytes;
        field.payload.data = record.count ? storage + record.offset : nullptr;
        if (record.id <= 10u && record.count != 1u)
            return require(false, "camera/view/sky fields must be single-element values") ? 0 : 1;
    }

    PavoGles2FrameV1 descriptor{
        struct_size, abi_version, generation, frame_id,
        width, height, field_count, frame_flags, fields.data(),
    };
    FrameViewV1 view;
    const auto validation = view.bind(&descriptor, generation);
    if (!validation) {
        std::cerr << "FrameViewV1 rejected Rust fixture: error="
                  << static_cast<std::uint32_t>(validation.error)
                  << " field=" << validation.field_id << '\n';
        return 1;
    }

    const std::array<double, 3> camera{{1'600'000'000.125, -64.5, -1'600'000'000.875}};
    const std::array<double, 3> eye{{1'600'000'000.375, 70.25, -1'600'000'000.625}};
    const std::array<float, 1> yaw{{123.25f}}, pitch{{-47.5f}}, fov{{73.125f}};
    const std::array<float, 2> eye_rotation{{0.3125f, -0.6875f}};
    const std::array<std::uint32_t, 1> first_person{{1u}};
    const std::array<float, 16> bob{{
        1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
    }};
    const std::array<float, 16> spin{{
        -16, 15, -14, 13, -12, 11, -10, 9, -8, 7, -6, 5, -4, 3, -2, 1,
    }};
    std::array<float, 32> sky{};
    for (std::size_t i = 0; i < sky.size(); ++i) sky[i] = static_cast<float>(i + 1u);

    if (!read_and_compare(view, FrameFieldId::Camera, 12u, camera, "camera F64X3") ||
        !read_and_compare(view, FrameFieldId::Yaw, 1u, yaw, "yaw F32") ||
        !read_and_compare(view, FrameFieldId::Pitch, 1u, pitch, "pitch F32") ||
        !read_and_compare(view, FrameFieldId::FovDegrees, 1u, fov, "fov F32") ||
        !read_and_compare(view, FrameFieldId::Eye, 12u, eye, "eye F64X3") ||
        !read_and_compare(view, FrameFieldId::EyeRotation, 7u, eye_rotation, "eye rotation F32X2") ||
        !read_and_compare(view, FrameFieldId::FirstPerson, 6u, first_person, "first-person BOOL32") ||
        !read_and_compare(view, FrameFieldId::Bob, 14u, bob, "bob MAT4") ||
        !read_and_compare(view, FrameFieldId::Spin, 14u, spin, "spin MAT4") ||
        !read_and_compare(view, FrameFieldId::Sky, 15u, sky, "sky F32[32]"))
        return 1;

    // Exercise the native quad decoder through FrameViewV1 itself. The helper
    // must borrow field 39 and field 44 bytes directly rather than creating a
    // Rust-layout vertex array or aliasing wire bytes as float records.
    const std::uint16_t entity_overlay_filter[] = {7u};
    FrameEntityDecodeContextV1 entity_context{};
    if (!require(prepare_frame_entity_decode_context_v1(view, &entity_context) == FrameEntityDecodeError::Ok,
                 "FrameViewV1 dynamic-light context preparation failed")) return 1;
    if (!require(entity_context.dynamic_light_count == 1u &&
                 entity_context.dynamic_lights[0][3] == 12.0f &&
                 entity_context.bound_to_frame && entity_context.frame_id == frame_id &&
                 entity_context.window_generation == generation,
                 "FrameViewV1 dynamic-light context did not preserve field 44 and frame identity")) return 1;
    if (!require(validate_frame_entity_spans_empty_v1(view) == FrameEntityDecodeError::UnsupportedMaterialBatch,
                 "non-empty shader-pack entity spans must fail closed before the frame is cleared")) return 1;
    if (!require(validate_frame_entity_dispatch_v1(view, &entity_context, 1024u, 1024u) ==
                     FrameEntityDecodeError::UnsupportedMaterialBatch,
                 "the full vanilla entity preflight must reject shader-pack span routing")) return 1;

    // Shadow-only field 51 is validated structurally but remains inert in the
    // vanilla path. With shader-pack spans removed, all five vanilla batches
    // plus glowing must preflight successfully even though field 51 is nonempty.
    std::array<PavoFrameFieldV1, kFieldCount> fields_without_spans{};
    std::memcpy(fields_without_spans.data(), descriptor.fields,
                fields_without_spans.size() * sizeof(PavoFrameFieldV1));
    auto& empty_spans = fields_without_spans[40u].payload;
    empty_spans.data = nullptr;
    empty_spans.element_count = 0u;
    empty_spans.element_stride = 28u;
    empty_spans.payload_bytes = 0u;
    PavoGles2FrameV1 descriptor_without_spans = descriptor;
    descriptor_without_spans.fields = fields_without_spans.data();
    FrameViewV1 view_without_spans;
    if (!require(static_cast<bool>(view_without_spans.bind(&descriptor_without_spans, generation)),
                 "FrameViewV1 no-span descriptor fixture failed validation")) return 1;
    FrameEntityDecodeContextV1 no_spans_context{};
    if (!require(prepare_frame_entity_decode_context_v1(view_without_spans, &no_spans_context) ==
                     FrameEntityDecodeError::Ok,
                 "FrameViewV1 no-span dynamic-light context preparation failed")) return 1;
    std::array<FrameEntityVertexV1Native, 6> native_entity_quad{};
    bool native_entity_included = false;
    const FrameEntityDecodeContextV1 unbound_entity_context{};
    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, unbound_entity_context, 39u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidDynamicLights &&
            !native_entity_included,
            "an unbound or stale dynamic-light context must not be used with a FrameView")) return 1;
    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, no_spans_context, 39u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidPayload &&
            !native_entity_included,
            "entity batches must not decode before the complete pre-clear dispatch preflight")) return 1;
    auto stale_entity_context = no_spans_context;
    ++stale_entity_context.frame_id;
    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, stale_entity_context, 39u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidDynamicLights &&
            !native_entity_included,
            "a dynamic-light context from another frame must be rejected")) return 1;
    if (!require(decode_frame_entity_quad_v1(
            view, no_spans_context, 39u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidDynamicLights &&
            !native_entity_included,
            "a dynamic-light context must be bound to the exact descriptor, not only matching IDs")) return 1;
    if (!require(validate_frame_entity_dispatch_v1(view_without_spans, &no_spans_context, 1024u, 1024u) ==
                     FrameEntityDecodeError::Ok && no_spans_context.dispatch_validated,
                 "vanilla entity preflight must ignore shadow-only field 51 when shader spans are empty")) return 1;

    const auto validate_modified_field = [&](std::uint32_t field_id,
                                              const std::array<std::uint8_t, 176>& payload) {
        std::array<PavoFrameFieldV1, kFieldCount> modified_fields{};
        std::memcpy(modified_fields.data(), descriptor_without_spans.fields,
                    modified_fields.size() * sizeof(PavoFrameFieldV1));
        modified_fields[field_id - 1u].payload.data = payload.data();
        PavoGles2FrameV1 modified_descriptor = descriptor_without_spans;
        modified_descriptor.fields = modified_fields.data();
        FrameViewV1 modified_view;
        if (!modified_view.bind(&modified_descriptor, generation))
            return FrameEntityDecodeError::InvalidPayload;
        FrameEntityDecodeContextV1 modified_context{};
        const auto context_result = prepare_frame_entity_decode_context_v1(modified_view, &modified_context);
        if (context_result != FrameEntityDecodeError::Ok) return context_result;
        return validate_frame_entity_dispatch_v1(modified_view, &modified_context, 1024u, 1024u);
    };
    const auto with_layer = [&](std::uint32_t layer) {
        std::array<std::uint8_t, 176> bytes{};
        std::memcpy(bytes.data(), descriptor_without_spans.fields[38].payload.data, bytes.size());
        for (std::size_t vertex = 0; vertex < 4u; ++vertex)
            std::memcpy(bytes.data() + vertex * 44u + 20u, &layer, sizeof(layer));
        return bytes;
    };
    auto unsupported_overlay = with_layer(4u);
    if (!require(validate_modified_field(39u, unsupported_overlay) ==
                     FrameEntityDecodeError::UnsupportedMaterialBatch,
                 "default entity preflight must reject unsupported overlay IDs")) return 1;
    auto invalid_beacon = with_layer(6u);
    if (!require(validate_modified_field(39u, invalid_beacon) ==
                     FrameEntityDecodeError::InvalidBeaconMetadata,
                 "Beacon preflight must reject nonzero normal metadata")) return 1;
    auto invalid_end_portal = with_layer(9u);
    if (!require(validate_modified_field(39u, invalid_end_portal) ==
                     FrameEntityDecodeError::InvalidEndPortalMetadata,
                 "End portal preflight must reject nonzero packed UV/color/light metadata")) return 1;
    auto invalid_crumbling = with_layer(11u);
    if (!require(validate_modified_field(39u, invalid_crumbling) ==
                     FrameEntityDecodeError::InvalidCrumblingMetadata,
                 "crumbling preflight must reject non-white tint")) return 1;
    auto invalid_energy_swirl = with_layer(34u);
    if (!require(validate_modified_field(39u, invalid_energy_swirl) ==
                     FrameEntityDecodeError::InvalidEnergySwirlMetadata,
                 "Energy Swirl preflight must reject invalid normal/glint atlas metadata")) return 1;
    auto invalid_see_through = with_layer(0x00010002u);
    if (!require(validate_modified_field(50u, invalid_see_through) ==
                     FrameEntityDecodeError::UnsupportedMaterialBatch,
                 "see-through pass must reject nonzero tier bits")) return 1;
    auto invalid_celestial = with_layer(0x00050002u);
    if (!require(validate_modified_field(52u, invalid_celestial) ==
                     FrameEntityDecodeError::InvalidCelestialMetadata,
                 "celestial pass must reject tiers above four")) return 1;
    auto invalid_hand = with_layer(0x00010007u);
    if (!require(validate_modified_field(54u, invalid_hand) ==
                     FrameEntityDecodeError::InvalidHandMetadata,
                 "hand pass must reject tier and OIT bits")) return 1;

    const auto validate_resource_case = [&](std::uint32_t layer, std::uint32_t color,
                                             std::uint32_t packed_light,
                                             const std::array<float, 8>& portal_rects,
                                             const std::array<float, 4>& crumble_rect,
                                             bool energy_supported) {
        alignas(8) std::array<std::uint8_t, 176> entity_bytes{};
        for (std::size_t vertex = 0u; vertex < 4u; ++vertex) {
            const float x = static_cast<float>(vertex);
            std::memcpy(entity_bytes.data() + vertex * 44u, &x, sizeof(x));
            std::memcpy(entity_bytes.data() + vertex * 44u + 20u, &layer, sizeof(layer));
            std::memcpy(entity_bytes.data() + vertex * 44u + 24u, &color, sizeof(color));
            std::memcpy(entity_bytes.data() + vertex * 44u + 28u, &packed_light, sizeof(packed_light));
        }
        alignas(8) std::array<std::uint8_t, 32> portal_bytes{};
        alignas(8) std::array<std::uint8_t, 16> crumble_bytes{};
        std::memcpy(portal_bytes.data(), portal_rects.data(), portal_bytes.size());
        std::memcpy(crumble_bytes.data(), crumble_rect.data(), crumble_bytes.size());
        std::array<PavoFrameFieldV1, kFieldCount> resource_fields{};
        std::memcpy(resource_fields.data(), descriptor_without_spans.fields,
                    resource_fields.size() * sizeof(PavoFrameFieldV1));
        resource_fields[38].payload.data = entity_bytes.data();
        resource_fields[60].payload.data = portal_bytes.data();
        resource_fields[61].payload.data = crumble_bytes.data();
        PavoGles2FrameV1 resource_descriptor = descriptor_without_spans;
        resource_descriptor.fields = resource_fields.data();
        FrameViewV1 resource_view;
        if (!resource_view.bind(&resource_descriptor, generation))
            return FrameEntityDecodeError::InvalidPayload;
        FrameEntityDecodeContextV1 resource_context{};
        const auto context_result = prepare_frame_entity_decode_context_v1(resource_view, &resource_context);
        if (context_result != FrameEntityDecodeError::Ok) return context_result;
        return validate_frame_entity_dispatch_v1(
            resource_view, &resource_context, 1024u, 1024u, true, energy_supported);
    };
    const std::array<float, 8> valid_portal_rects{{
        0.25f, 0.25f, 0.25f, 0.25f, 0.5f, 0.5f, 0.25f, 0.25f,
    }};
    const std::array<float, 4> valid_crumble_rect{{0.25f, 0.25f, 0.125f, 0.125f}};
    const std::array<float, 8> empty_portal_rects{};
    const std::array<float, 4> empty_crumble_rect{};
    if (!require(validate_resource_case(9u, 0u, 0u, valid_portal_rects,
                                       empty_crumble_rect, true) == FrameEntityDecodeError::Ok,
                 "End Portal preflight must accept two non-empty normalized atlas rectangles")) return 1;
    auto invalid_portal_rects = valid_portal_rects;
    invalid_portal_rects[0] = 0.9f;
    invalid_portal_rects[2] = 0.2f;
    if (!require(validate_resource_case(9u, 0u, 0u, invalid_portal_rects,
                                       empty_crumble_rect, true) == FrameEntityDecodeError::InvalidAtlasMetadata,
                 "End Portal preflight must reject atlas rectangles extending beyond normalized bounds")) return 1;
    if (!require(validate_resource_case(11u, 0xffffffffu, 0u, empty_portal_rects,
                                       valid_crumble_rect, true) == FrameEntityDecodeError::Ok,
                 "crumbling preflight must accept a non-empty normalized sprite rectangle")) return 1;
    if (!require(validate_resource_case(11u, 0xffffffffu, 0u, empty_portal_rects,
                                       empty_crumble_rect, true) == FrameEntityDecodeError::InvalidAtlasMetadata,
                 "crumbling preflight must reject a missing destroy-stage sprite rectangle")) return 1;
    constexpr std::uint32_t energy_packed = (32768u << 16u) | 32768u;
    constexpr std::uint32_t energy_origin = (16384u << 16u) | 16384u;
    if (!require(validate_resource_case(34u, energy_packed, energy_origin,
                                       empty_portal_rects, empty_crumble_rect, false) ==
                     FrameEntityDecodeError::UnsupportedMaterialBatch,
                 "Energy Swirl preflight must fail closed when the live atlas cannot be sampled exactly")) return 1;
    if (!require(validate_resource_case(34u, energy_packed, energy_origin,
                                       empty_portal_rects, empty_crumble_rect, true) ==
                     FrameEntityDecodeError::Ok,
                 "Energy Swirl preflight must accept valid packed atlas metadata when capability is available")) return 1;

    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, no_spans_context, 39u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::Ok &&
            native_entity_included,
            "FrameViewV1 direct entity quad decode failed")) return 1;
    if (!require(native_entity_quad[0].position[0] == 1.25f &&
                 native_entity_quad[0].position[1] == -2.5f &&
                 native_entity_quad[0].position[2] == 3.75f &&
                 native_entity_quad[0].uv[0] == 0.125f &&
                 native_entity_quad[0].uv[1] == 0.875f &&
                 native_entity_quad[0].color[0] == 0x78u &&
                 native_entity_quad[0].color[1] == 0x56u &&
                 native_entity_quad[0].color[2] == 0x34u &&
                 native_entity_quad[0].color[3] == 0x12u &&
                 native_entity_quad[0].light[0] == 0xe0u &&
                 native_entity_quad[0].opaque_layer == 7.0f &&
                 native_entity_quad[5].position[0] == 1.25f,
                 "FrameViewV1 direct entity quad conversion changed wire values or triangle order")) return 1;
    for (const std::uint32_t field_id : {49u, 50u, 52u, 54u}) {
        const auto decode_result = decode_frame_entity_quad_v1(
            view_without_spans, no_spans_context, field_id, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included);
        if (!require(decode_result == FrameEntityDecodeError::Ok && native_entity_included,
                     "FrameViewV1 direct decode failed for an additional vanilla entity family")) {
            std::cerr << "  field_id=" << field_id << " error=" << static_cast<std::uint32_t>(decode_result)
                      << " included=" << native_entity_included << '\n';
            return 1;
        }
    }
    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, no_spans_context, 40u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidArguments &&
            !native_entity_included,
            "glowing outline field 40 must remain on its dedicated decoder")) return 1;
    if (!require(decode_frame_entity_quad_v1(
            view_without_spans, no_spans_context, 51u, 0u, entity_overlay_filter, 1u,
            &native_entity_quad, &native_entity_included) == FrameEntityDecodeError::InvalidArguments &&
            !native_entity_included,
            "shadow-only field 51 must remain outside the vanilla entity draw family")) return 1;

    const auto require_record = [&](std::uint32_t id, std::uint32_t count,
                                    std::uint32_t stride, std::uint32_t bytes,
                                    const char* name) {
        const auto& record = records[id - 1u];
        return require(record.count == count && record.stride == stride &&
                       record.payload_bytes == bytes, name);
    };
    const auto& hud = records[34];
    std::array<std::uint8_t, 188> expected_hud{};
    const std::uint32_t hud_vertex_offset = 88u, hud_vertex_count = 1u;
    const float hud_scale = 1.0f, hud_width = 320.0f, hud_height = 240.0f;
    const std::uint32_t hud_patch_offset = 136u, hud_patch_count = 1u;
    const std::uint32_t hud_blend_offset = 160u, hud_blend_count = 1u;
    std::memcpy(expected_hud.data(), &hud_vertex_offset, sizeof(hud_vertex_offset));
    std::memcpy(expected_hud.data() + 4, &hud_vertex_count, sizeof(hud_vertex_count));
    std::memcpy(expected_hud.data() + 8, &hud_scale, sizeof(hud_scale));
    std::memcpy(expected_hud.data() + 12, &hud_width, sizeof(hud_width));
    std::memcpy(expected_hud.data() + 16, &hud_height, sizeof(hud_height));
    std::memcpy(expected_hud.data() + 20, &hud_patch_offset, sizeof(hud_patch_offset));
    std::memcpy(expected_hud.data() + 24, &hud_patch_count, sizeof(hud_patch_count));
    std::memcpy(expected_hud.data() + 28, &hud_blend_offset, sizeof(hud_blend_offset));
    std::memcpy(expected_hud.data() + 32, &hud_blend_count, sizeof(hud_blend_count));
    const std::array<float, 8> hud_sprites{{0.1f, 0.2f, 0.3f, 0.4f, 0.5f, 0.6f, 0.7f, 0.8f}};
    std::memcpy(expected_hud.data() + 36, hud_sprites.data(), sizeof(hud_sprites));
    const float hud_portal_time = 0.75f, hud_glint_alpha = 0.5f, hud_game_time = 1.25f;
    const std::uint32_t hud_blur_at = 1u;
    std::memcpy(expected_hud.data() + 68, &hud_portal_time, sizeof(hud_portal_time));
    std::memcpy(expected_hud.data() + 72, &hud_glint_alpha, sizeof(hud_glint_alpha));
    std::memcpy(expected_hud.data() + 76, &hud_game_time, sizeof(hud_game_time));
    std::memcpy(expected_hud.data() + 80, &hud_blur_at, sizeof(hud_blur_at));
    const std::array<float, 2> hud_pos{{1.0f, 2.0f}}, hud_uv{{0.25f, 0.75f}}, hud_glint_uv{{2.25f, 3.5f}};
    const std::uint32_t hud_vertex_color = 0x11223344u, hud_text = 1u;
    const float hud_depth = 0.5f;
    std::memcpy(expected_hud.data() + 88, hud_pos.data(), sizeof(hud_pos));
    std::memcpy(expected_hud.data() + 96, hud_uv.data(), sizeof(hud_uv));
    std::memcpy(expected_hud.data() + 104, &hud_vertex_color, sizeof(hud_vertex_color));
    std::memcpy(expected_hud.data() + 108, &hud_depth, sizeof(hud_depth));
    std::memcpy(expected_hud.data() + 112, hud_glint_uv.data(), sizeof(hud_glint_uv));
    std::memcpy(expected_hud.data() + 120, &hud_text, sizeof(hud_text));
    expected_hud[128] = 0x11u; expected_hud[129] = 0x22u;
    expected_hud[130] = 0x33u; expected_hud[131] = 0x44u;
    const std::array<std::uint32_t, 6> hud_patch{{3u, 5u, 1u, 1u, 128u, 4u}};
    std::memcpy(expected_hud.data() + 136, hud_patch.data(), sizeof(hud_patch));
    const std::array<std::uint32_t, 7> hud_blend{{0u, 1u, 3u, 10u, 20u, 30u, 40u}};
    std::memcpy(expected_hud.data() + 160, hud_blend.data(), sizeof(hud_blend));
    if (!require_record(35u, 1u, 84u, 188u, "field 35 direct HUD composite shape") ||
        !require(std::memcmp(storage + hud.offset, expected_hud.data(), expected_hud.size()) == 0,
                 "field 35 direct HUD header, vertex, patch RGBA/reference and blend-run bytes differ")) return 1;

    const auto& outline = records[28];
    const std::array<double, 6> expected_outline{{1.0, 2.0, 3.0, 4.0, 5.0, 6.0}};
    if (!require_record(29u, 1u, 48u, 48u, "field 29 direct outline record shape") ||
        !require(std::memcmp(storage + outline.offset, expected_outline.data(),
                             sizeof(expected_outline)) == 0,
                 "field 29 direct outline bytes differ from the expected six F64 values")) return 1;

    const std::array<float, 8> expected_debug{{1, 2, 3, 4, 5, 6, 7, 8}};
    for (const auto id : {32u, 33u, 34u}) {
        const auto& record = records[id - 1u];
        if (!require_record(id, 1u, 32u, 32u, "debug field direct record shape") ||
            !require(std::memcmp(storage + record.offset, expected_debug.data(),
                                 sizeof(expected_debug)) == 0,
                     "direct debug-line bytes differ from the expected eight F32 values")) return 1;
    }

    std::array<std::uint8_t, 44> expected_vertex{};
    const std::array<float, 3> vertex_pos{{1.25f, -2.5f, 3.75f}};
    const std::array<float, 2> vertex_uv{{0.125f, 0.875f}};
    const std::array<float, 2> vertex_glint{{0.25f, 0.5f}};
    const std::uint32_t vertex_layer = 7u, vertex_color = 0x12345678u, vertex_light = 0x000f00e0u;
    std::memcpy(expected_vertex.data(), vertex_pos.data(), sizeof(vertex_pos));
    std::memcpy(expected_vertex.data() + 12, vertex_uv.data(), sizeof(vertex_uv));
    std::memcpy(expected_vertex.data() + 20, &vertex_layer, sizeof(vertex_layer));
    std::memcpy(expected_vertex.data() + 24, &vertex_color, sizeof(vertex_color));
    std::memcpy(expected_vertex.data() + 28, &vertex_light, sizeof(vertex_light));
    expected_vertex[32] = 0x81u;
    expected_vertex[33] = 0xffu;
    expected_vertex[34] = 0u;
    expected_vertex[35] = 0x7fu;
    std::memcpy(expected_vertex.data() + 36, vertex_glint.data(), sizeof(vertex_glint));
    for (const auto id : {39u, 40u, 49u, 50u, 51u, 52u, 54u}) {
        const auto& record = records[id - 1u];
        if (!require_record(id, 4u, 44u, 176u, "direct entity-group quad record shape")) return 1;
        for (std::size_t vertex = 0; vertex < 4; ++vertex) {
            if (!require(std::memcmp(storage + record.offset + vertex * 44u, expected_vertex.data(),
                                     expected_vertex.size()) == 0,
                         "direct entity-group quad bytes differ from the expected 44-byte vertex")) return 1;
        }
    }

    const auto& spans = records[40];
    const std::array<std::uint32_t, 7> expected_span{{0u, 5u, 42u, 1u, 0u, 1u, 1u}};
    if (!require_record(41u, 1u, 28u, 28u, "field 41 direct entity-span record shape") ||
        !require(std::memcmp(storage + spans.offset, expected_span.data(), sizeof(expected_span)) == 0,
                 "field 41 direct entity-span bytes differ from the expected start/stage/id/flags")) return 1;

    const auto& weather = records[41];
    std::array<std::uint8_t, 80> expected_weather{};
    const std::array<float, 3> weather_pos{{1, 2, 3}};
    const std::array<float, 2> weather_uv{{0.25f, 0.75f}};
    const std::array<float, 4> weather_rect{{0.1f, 0.2f, 0.3f, 0.4f}};
    const std::array<float, 4> weather_animation{{1, 2, 3, 4}};
    const std::array<std::uint32_t, 4> weather_bases{{5u, 6u, 7u, 8u}};
    const std::uint32_t weather_color = 0xaabbccddu, weather_light = 0x000f00e0u, weather_snow = 1u;
    std::memcpy(expected_weather.data(), weather_pos.data(), sizeof(weather_pos));
    std::memcpy(expected_weather.data() + 12, weather_uv.data(), sizeof(weather_uv));
    std::memcpy(expected_weather.data() + 20, weather_rect.data(), sizeof(weather_rect));
    std::memcpy(expected_weather.data() + 36, weather_animation.data(), sizeof(weather_animation));
    std::memcpy(expected_weather.data() + 52, weather_bases.data(), sizeof(weather_bases));
    std::memcpy(expected_weather.data() + 68, &weather_color, sizeof(weather_color));
    std::memcpy(expected_weather.data() + 72, &weather_light, sizeof(weather_light));
    std::memcpy(expected_weather.data() + 76, &weather_snow, sizeof(weather_snow));
    if (!require_record(42u, 4u, 80u, 320u, "field 42 complete weather quad shape")) return 1;
    for (std::uint32_t vertex = 0; vertex < 4u; ++vertex) {
        if (!require(std::memcmp(storage + weather.offset + vertex * expected_weather.size(),
                                 expected_weather.data(), expected_weather.size()) == 0,
                      "field 42 weather quad vertex differs from the expected 80-byte record")) return 1;
    }

    const auto& clouds = records[46];
    std::array<std::uint8_t, 90> expected_clouds{};
    const std::uint32_t cloud_width = 2u, cloud_height = 1u, cloud_bitmap_offset = 88u, cloud_bitmap_count = 2u;
    const std::array<float, 2> cloud_uv{{0.25f, 0.75f}};
    const std::array<double, 3> cloud_camera{{1.0, 2.0, 3.0}};
    const std::int64_t cloud_time = 17;
    const double cloud_partial_tick = 0.5;
    const std::int32_t cloud_range = 4;
    const std::uint32_t cloud_fast = 0u;
    const std::array<float, 4> cloud_color{{0.1f, 0.2f, 0.3f, 0.4f}};
    std::memcpy(expected_clouds.data(), &cloud_width, sizeof(cloud_width));
    std::memcpy(expected_clouds.data() + 4, &cloud_height, sizeof(cloud_height));
    std::memcpy(expected_clouds.data() + 8, &cloud_bitmap_offset, sizeof(cloud_bitmap_offset));
    std::memcpy(expected_clouds.data() + 12, &cloud_bitmap_count, sizeof(cloud_bitmap_count));
    std::memcpy(expected_clouds.data() + 16, cloud_uv.data(), sizeof(cloud_uv));
    std::memcpy(expected_clouds.data() + 24, cloud_camera.data(), sizeof(cloud_camera));
    std::memcpy(expected_clouds.data() + 48, &cloud_time, sizeof(cloud_time));
    std::memcpy(expected_clouds.data() + 56, &cloud_partial_tick, sizeof(cloud_partial_tick));
    std::memcpy(expected_clouds.data() + 64, &cloud_range, sizeof(cloud_range));
    std::memcpy(expected_clouds.data() + 68, &cloud_fast, sizeof(cloud_fast));
    std::memcpy(expected_clouds.data() + 72, cloud_color.data(), sizeof(cloud_color));
    expected_clouds[88] = 1u;
    expected_clouds[89] = 0u;
    if (!require_record(47u, 1u, 88u, 90u, "field 47 direct clouds composite shape") ||
        !require(std::memcmp(storage + clouds.offset, expected_clouds.data(), expected_clouds.size()) == 0,
                 "field 47 direct clouds header, bitmap reference, camera and time bytes differ")) return 1;

    const auto& lightning = records[47];
    std::array<std::uint8_t, 48> expected_lightning{};
    const std::uint32_t lightning_offset = 16u, lightning_count = 1u;
    const std::array<float, 2> lightning_uv{{0.375f, 0.625f}};
    const std::array<double, 3> lightning_at{{1'600'000'000.125, 72.5, -1'600'000'000.875}};
    const std::int64_t lightning_seed = -918273645;
    std::memcpy(expected_lightning.data(), &lightning_offset, sizeof(lightning_offset));
    std::memcpy(expected_lightning.data() + 4, &lightning_count, sizeof(lightning_count));
    std::memcpy(expected_lightning.data() + 8, lightning_uv.data(), sizeof(lightning_uv));
    std::memcpy(expected_lightning.data() + 16, lightning_at.data(), sizeof(lightning_at));
    std::memcpy(expected_lightning.data() + 40, &lightning_seed, sizeof(lightning_seed));
    if (!require_record(48u, 1u, 16u, 48u, "field 48 direct lightning composite shape") ||
        !require(std::memcmp(storage + lightning.offset, expected_lightning.data(), expected_lightning.size()) == 0,
                 "field 48 direct lightning header/bolt bytes differ from the expected nested payload")) return 1;

    const auto& border = records[57];
    std::array<std::uint8_t, 376> expected_border{};
    for (std::size_t vertex = 0; vertex < 16; ++vertex) {
        const float n = static_cast<float>(vertex);
        const std::array<float, 5> components{{n + 0.1f, n + 0.2f, n + 0.3f, n + 0.4f, n + 0.5f}};
        std::memcpy(expected_border.data() + vertex * 20, components.data(), sizeof(components));
    }
    const std::uint32_t border_rebuilt = 1u, border_side_offset = 368u, border_side_count = 2u;
    const std::array<float, 4> border_color{{0.25f, 0.5f, 0.75f, 1.0f}};
    const std::array<float, 3> border_model_offset{{1.0f, 2.0f, 3.0f}};
    const float border_texture_offset = 0.125f;
    const std::array<std::uint32_t, 2> border_sides{{3u, 1u}};
    std::memcpy(expected_border.data() + 320, &border_rebuilt, sizeof(border_rebuilt));
    std::memcpy(expected_border.data() + 324, border_color.data(), sizeof(border_color));
    std::memcpy(expected_border.data() + 340, border_model_offset.data(), sizeof(border_model_offset));
    std::memcpy(expected_border.data() + 352, &border_texture_offset, sizeof(border_texture_offset));
    std::memcpy(expected_border.data() + 356, &border_side_offset, sizeof(border_side_offset));
    std::memcpy(expected_border.data() + 360, &border_side_count, sizeof(border_side_count));
    std::memcpy(expected_border.data() + 368, border_sides.data(), sizeof(border_sides));
    if (!require_record(58u, 1u, 364u, 376u, "field 58 direct border composite shape") ||
        !require(std::memcmp(storage + border.offset, expected_border.data(), expected_border.size()) == 0,
                 "field 58 direct border header, transform, side-reference and side bytes differ")) return 1;

    const auto& post = records[70];
    std::array<std::uint8_t, 104> expected_post{};
    const std::uint32_t post_effect_offset = 88u, post_effect_count = 2u, post_root_token = 1u;
    const float post_blur = 1.5f, post_glint = 0.25f, post_game_time = 1.25f;
    const std::array<std::int32_t, 3> post_camera_block{{1, 2, 3}};
    const std::array<float, 3> post_camera_offset{{0.5f, 0.75f, 1.0f}};
    const std::uint32_t post_rgss = 1u;
    std::memcpy(expected_post.data(), &post_effect_offset, sizeof(post_effect_offset));
    std::memcpy(expected_post.data() + 4, &post_effect_count, sizeof(post_effect_count));
    std::memcpy(expected_post.data() + 8, &post_root_token, sizeof(post_root_token));
    std::memcpy(expected_post.data() + 12, &post_blur, sizeof(post_blur));
    std::memcpy(expected_post.data() + 16, post_camera_block.data(), sizeof(post_camera_block));
    std::memcpy(expected_post.data() + 28, &post_glint, sizeof(post_glint));
    std::memcpy(expected_post.data() + 32, post_camera_offset.data(), sizeof(post_camera_offset));
    std::memcpy(expected_post.data() + 44, &post_game_time, sizeof(post_game_time));
    std::memcpy(expected_post.data() + 48, &post_rgss, sizeof(post_rgss));
    std::memcpy(expected_post.data() + 56, "minecraft:foo", 13);
    std::memcpy(expected_post.data() + 72, "minecraft:bar", 13);
    const std::array<std::uint32_t, 4> post_refs{{56u, 13u, 72u, 13u}};
    std::memcpy(expected_post.data() + 88, post_refs.data(), sizeof(post_refs));
    if (!require_record(71u, 1u, 52u, 104u, "field 71 direct post-effects composite shape") ||
        !require(std::memcmp(storage + post.offset, expected_post.data(), expected_post.size()) == 0,
                 "field 71 direct post-effects header, UTF-8 strings and references differ")) return 1;

    const auto& screen = records[55];
    std::array<std::uint8_t, 200> expected_screen{};
    for (std::size_t vertex = 0; vertex < 4; ++vertex) {
        const float n = static_cast<float>(vertex);
        const std::array<float, 12> components{{
            n + 0.1f, n + 0.2f, n + 0.3f, n + 0.4f,
            n + 0.5f, n + 0.6f, n + 0.7f, n + 0.8f,
            n + 0.9f, n + 1.0f, n + 1.1f, n + 1.2f,
        }};
        std::memcpy(expected_screen.data() + vertex * 48, components.data(), sizeof(components));
    }
    const std::uint32_t screen_blend = 1u, screen_sampling = 3u;
    std::memcpy(expected_screen.data() + 192, &screen_blend, sizeof(screen_blend));
    std::memcpy(expected_screen.data() + 196, &screen_sampling, sizeof(screen_sampling));
    if (!require_record(56u, 1u, 200u, 200u, "field 56 direct screen-quad record shape") ||
        !require(std::memcmp(storage + screen.offset, expected_screen.data(), expected_screen.size()) == 0,
                 "field 56 direct screen-quad bytes differ from the expected 200-byte record")) return 1;

    const auto& colored_lights = records[44];
    if (!require(colored_lights.count == 1u && colored_lights.stride == 32u &&
                 colored_lights.payload_bytes == 32u,
                 "Frame v1 field 45 did not preserve one 32-byte colored-light record")) return 1;
    const std::array<float, 8> expected_colored_light{{
        1.25f, -2.5f, 3.75f, 4.0f, 0.25f, 0.5f, 0.75f, 1.0f,
    }};
    if (!require(std::memcmp(storage + colored_lights.offset, expected_colored_light.data(),
                             sizeof(expected_colored_light)) == 0,
                 "Frame v1 field 45 encoder bytes differ from the expected position/radius and RGB/intensity"))
        return 1;

    const auto& emissive_layers = records[45];
    if (!require(emissive_layers.count == 1u && emissive_layers.stride == 16u &&
                 emissive_layers.payload_bytes == 16u,
                 "Frame v1 field 46 did not preserve one 16-byte emissive-layer record")) return 1;
    const std::array<std::uint32_t, 4> expected_emissive_layer{{3u, 9u, 0u, 0u}};
    if (!require(std::memcmp(storage + emissive_layers.offset, expected_emissive_layer.data(),
                             sizeof(expected_emissive_layer)) == 0,
                 "Frame v1 field 46 encoder bytes differ from base/overlay/reserved words"))
        return 1;

    // Descriptor truncation and byte-count overflow must fail closed.
    auto malformed_fields = fields;
    auto malformed_descriptor = descriptor;
    malformed_descriptor.fields = malformed_fields.data();
    malformed_descriptor.field_count = kFieldCount - 1u;
    FrameViewV1 truncated_descriptor_view;
    const auto truncated_descriptor = truncated_descriptor_view.bind(&malformed_descriptor, generation);
    if (!require(!truncated_descriptor && truncated_descriptor.error == FrameError::BadFieldCount,
                 "truncated field descriptor was accepted or misclassified")) return 1;

    malformed_descriptor.field_count = kFieldCount;
    malformed_fields[0].payload.payload_bytes = 23u;
    FrameViewV1 truncated_payload_view;
    const auto truncated_payload = truncated_payload_view.bind(&malformed_descriptor, generation);
    if (!require(!truncated_payload && truncated_payload.error == FrameError::InvalidStride,
                 "truncated camera payload was accepted or misclassified")) return 1;

    malformed_fields[0].payload.element_count = std::numeric_limits<std::uint32_t>::max();
    malformed_fields[0].payload.payload_bytes = std::numeric_limits<std::uint32_t>::max();
    FrameViewV1 overflow_view;
    const auto overflow = overflow_view.bind(&malformed_descriptor, generation);
    if (!require(!overflow && overflow.error == FrameError::FieldTooLarge && overflow.field_id == 1u,
                 "overflowing camera payload length was accepted or misclassified")) return 1;

    std::cout << "PASS: Rust Frame::encode_frame fields 1-10, 29, 32-35, 39-42, 45-48, 49-52, 54, 56, 58 and 71 survived FrameViewV1 validation bit-exactly.\n";
    return 0;
}
