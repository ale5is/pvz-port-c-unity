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

    std::cout << "PASS: Rust Frame::encode_frame fields 1-10, 45 and 46 survived FrameViewV1 validation bit-exactly.\n";
    return 0;
}
