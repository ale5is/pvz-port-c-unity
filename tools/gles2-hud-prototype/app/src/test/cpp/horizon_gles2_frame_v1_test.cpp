#include "horizon_gles2_frame_v1.h"
#include <cassert>
#include <cstdint>

using namespace pavo::gles2::abi_v1;

int main() {
    alignas(8) static std::uint32_t payload[2] = {0, 0};
    PavoFrameFieldV1 fields[kFieldCount]{};
    for (std::uint32_t i = 0; i < kFieldCount; ++i) {
        fields[i].field_id = i + 1u;
        fields[i].value_type = kExpectedValueTypes[i + 1u];
        fields[i].payload.data = payload;
        fields[i].payload.element_count = 1u;
        fields[i].payload.element_stride = kExpectedStrides[i + 1u];
        fields[i].payload.element_type = fields[i].value_type;
    }
    // Empty collection and absent optional payloads are legal and retain stride/type.
    fields[28].payload.element_count = 0u;
    fields[28].payload.data = nullptr;
    fields[17].payload.element_count = 0u;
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
    assert(validate_frame(&frame, 9u));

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
    fields[4].payload.element_stride = 0u;
    assert(validate_frame(&frame, 9u).error == FrameError::InvalidStride);
    fields[4].payload.element_stride = kExpectedStrides[5u];
    fields[4].payload.element_count = kMaxFieldBytes / 4u + 1u;
    assert(validate_frame(&frame, 9u).error == FrameError::FieldTooLarge);
    fields[4].payload.element_count = 1u;
    fields[4].payload.data = nullptr;
    assert(validate_frame(&frame, 9u).error == FrameError::NullPayload);
    return 0;
}
