#pragma once
// ABI v1 descriptor implementation; field metadata is checked against the wire schema in CI.
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <type_traits>
#include <limits>

namespace pavo::gles2::abi_v1 {

constexpr std::uint32_t kAbiVersion = 1;
constexpr std::uint32_t kFieldCount = 71;
constexpr std::uint32_t kMaxFieldBytes = 8u * 1024u * 1024u;
constexpr std::uint64_t kMaxFrameBytes = 16ull * 1024ull * 1024ull;
constexpr std::uint32_t kMaxDrawableDimension = 16384u;

struct PavoSliceV1 {
    const void* data;
    std::uint32_t element_count;
    std::uint32_t element_stride;
    std::uint32_t element_type;
    // Total readable bytes beginning at data, including nested arena records.
    std::uint32_t payload_bytes;
};

struct PavoFrameFieldV1 {
    std::uint32_t field_id;
    std::uint32_t value_type;
    PavoSliceV1 payload;
};

struct alignas(8) PavoGles2FrameV1 {
    std::uint32_t struct_size;
    std::uint32_t abi_version;
    std::uint32_t window_generation;
    std::uint64_t frame_id;
    std::uint32_t drawable_width;
    std::uint32_t drawable_height;
    std::uint32_t field_count;
    std::uint32_t frame_flags;
    const PavoFrameFieldV1* fields;
};

// Embedded composite headers. Offsets are byte offsets from the parent arena;
// bools are canonical u32 values and nested slices carry only offset + count.
struct NestedSliceRefV1 { std::uint32_t offset; std::uint32_t element_count; };
struct EndPortalFillV1 { float sprites[8]; float game_time; };
struct FontPatchV1 { std::uint32_t x, y, width, height; NestedSliceRefV1 rgba; };
struct HudBlendV1 { std::uint32_t tag; std::uint32_t depth_scissor[4]; };
struct HudBlendRunV1 { std::uint32_t start, end; HudBlendV1 blend; };
struct HudBatchV1 {
    NestedSliceRefV1 vertices;
    float scale, width, height;
    NestedSliceRefV1 patches, blend_runs;
    EndPortalFillV1 end_portal;
    float glint_alpha, game_time;
    std::uint32_t blur_at;
};
struct CloudsInputV1 {
    std::uint32_t texture_width, texture_height;
    NestedSliceRefV1 bitmap;
    float uv[2];
    double camera[3];
    std::int64_t time;
    double partial_tick;
    std::int32_t range;
    std::uint32_t fast;
    float color[4];
};
struct LightningBoltV1 { double at[3]; std::int64_t seed; };
struct LightningInputV1 { NestedSliceRefV1 bolts; float uv[2]; };
struct ScreenVertexV1 { float pos[2], uv[2], rect[4], color[4]; };
struct ScreenQuadV1 { ScreenVertexV1 vertices[4]; std::uint32_t blend_tag, sampling; };
struct BorderTransformsV1 { float color[4], model_offset[3], texture_offset; };
struct BorderDrawV1 {
    float vertices[16][5];
    std::uint32_t rebuilt;
    BorderTransformsV1 transforms;
    NestedSliceRefV1 sides;
};
struct PostGlobalsV1 {
    std::int32_t camera_block_pos[3];
    float glint_alpha;
    float camera_offset[3];
    float game_time;
    std::uint32_t use_rgss;
};
struct Utf8RefV1 { std::uint32_t offset, byte_length; };
struct PostRequestV1 {
    NestedSliceRefV1 effects;
    std::uint32_t root_token;
    float menu_blur_radius;
    PostGlobalsV1 globals;
};

static_assert(sizeof(NestedSliceRefV1) == 8, "nested slice wire header");
static_assert(sizeof(EndPortalFillV1) == 36, "End portal fill wire size");
static_assert(sizeof(FontPatchV1) == 24, "font patch wire size");
static_assert(sizeof(HudBlendV1) == 20, "HUD blend wire size");
static_assert(sizeof(HudBlendRunV1) == 28, "HUD blend run wire size");
static_assert(sizeof(HudBatchV1) == 84, "HUD batch wire size");
static_assert(sizeof(CloudsInputV1) == 88, "cloud input wire size");
static_assert(sizeof(LightningBoltV1) == 32, "lightning bolt wire size");
static_assert(sizeof(LightningInputV1) == 16, "lightning input wire size");
static_assert(sizeof(ScreenVertexV1) == 48, "screen vertex wire size");
static_assert(sizeof(ScreenQuadV1) == 200, "screen quad wire size");
static_assert(sizeof(BorderTransformsV1) == 32, "border transforms wire size");
static_assert(sizeof(BorderDrawV1) == 364, "border draw wire size");
static_assert(sizeof(PostGlobalsV1) == 36, "post globals wire size");
static_assert(sizeof(Utf8RefV1) == 8, "UTF-8 reference wire size");
static_assert(sizeof(PostRequestV1) == 52, "post request wire size");

enum class FrameError : std::uint32_t {
    Ok = 0, NullFrame, BadStructSize, BadAbiVersion, StaleWindow,
    InvalidDimensions, BadFieldCount, NullFields, FieldOrder,
    WrongValueType, InvalidStride, NullPayload, MisalignedPayload,
    FieldTooLarge, FrameTooLarge, InvalidCount
};

struct FrameValidation {
    FrameError error;
    std::uint32_t field_id;
    explicit operator bool() const { return error == FrameError::Ok; }
};

// Index zero is unused; these arrays are emitted in schema field_id order.
inline constexpr std::uint32_t kExpectedValueTypes[kFieldCount + 1] = {0, 12, 1, 1, 1, 12, 7, 6, 14, 14, 15, 13, 6, 1, 1, 6, 1, 6, 16, 6, 6, 6, 6, 6, 18, 17, 8, 19, 6, 20, 6, 6, 21, 21, 21, 22, 1, 1, 6, 23, 23, 24, 25, 26, 27, 28, 29, 30, 31, 23, 23, 23, 23, 32, 23, 1, 33, 34, 35, 1, 1, 10, 9, 5, 7, 1, 1, 1, 16, 6, 1, 36};
inline constexpr std::uint32_t kExpectedStrides[kFieldCount + 1] = {0, 24, 4, 4, 4, 24, 8, 4, 64, 64, 128, 16, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 16, 8, 12, 40, 4, 48, 4, 4, 32, 32, 32, 84, 4, 4, 4, 44, 44, 28, 80, 16, 16, 32, 16, 88, 16, 44, 44, 44, 44, 68, 44, 4, 200, 208, 364, 4, 4, 32, 16, 8, 8, 4, 4, 4, 4, 4, 4, 52};
inline constexpr std::uint8_t kOptionalFields[kFieldCount + 1] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0};
inline constexpr const char* kFieldNames[kFieldCount + 1] = {nullptr, "camera", "yaw", "pitch", "fov_degrees", "eye", "eye_rotation", "first_person", "bob", "spin", "sky", "shadow_scene_revision", "shadow_cache", "distance", "detail_distance", "distant_terrain", "depth_far", "underwater", "water_plane", "cave_culling", "title", "sky_blocked", "skybox", "end_sky", "end_sky_sprite", "environment_fog", "water_fog", "fog", "dark_disc", "outline", "outline_after_terrain", "outline_high_contrast", "debug_lines", "debug_lines_on_top", "debug_crosshair", "hud", "glint_alpha", "glint_ticks", "nether_lighting", "entities", "glowing", "entity_spans", "weather", "weather_time", "dynamic_lights", "colored_lights", "emissive_layers", "clouds", "lightning", "additive", "see_through", "shadow_only", "celestial", "stars", "hand", "hand_fov_degrees", "screen", "pack", "border", "game_time", "shader_game_time", "end_portal_sprites", "crumbling_sprite", "ticks", "darkness", "night_vision", "block_flicker", "boss_darken", "menu_blur", "menu_blur_cache", "chunk_fade", "post_effects"};

enum class FrameFieldId : std::uint32_t {
    Camera = 1,
    Yaw = 2,
    Pitch = 3,
    FovDegrees = 4,
    Eye = 5,
    EyeRotation = 6,
    FirstPerson = 7,
    Bob = 8,
    Spin = 9,
    Sky = 10,
    ShadowSceneRevision = 11,
    ShadowCache = 12,
    Distance = 13,
    DetailDistance = 14,
    DistantTerrain = 15,
    DepthFar = 16,
    Underwater = 17,
    WaterPlane = 18,
    CaveCulling = 19,
    Title = 20,
    SkyBlocked = 21,
    Skybox = 22,
    EndSky = 23,
    EndSkySprite = 24,
    EnvironmentFog = 25,
    WaterFog = 26,
    Fog = 27,
    DarkDisc = 28,
    Outline = 29,
    OutlineAfterTerrain = 30,
    OutlineHighContrast = 31,
    DebugLines = 32,
    DebugLinesOnTop = 33,
    DebugCrosshair = 34,
    Hud = 35,
    GlintAlpha = 36,
    GlintTicks = 37,
    NetherLighting = 38,
    Entities = 39,
    Glowing = 40,
    EntitySpans = 41,
    Weather = 42,
    WeatherTime = 43,
    DynamicLights = 44,
    ColoredLights = 45,
    EmissiveLayers = 46,
    Clouds = 47,
    Lightning = 48,
    Additive = 49,
    SeeThrough = 50,
    ShadowOnly = 51,
    Celestial = 52,
    Stars = 53,
    Hand = 54,
    HandFovDegrees = 55,
    Screen = 56,
    Pack = 57,
    Border = 58,
    GameTime = 59,
    ShaderGameTime = 60,
    EndPortalSprites = 61,
    CrumblingSprite = 62,
    Ticks = 63,
    Darkness = 64,
    NightVision = 65,
    BlockFlicker = 66,
    BossDarken = 67,
    MenuBlur = 68,
    MenuBlurCache = 69,
    ChunkFade = 70,
    PostEffects = 71,
};

inline FrameValidation validate_frame(
    const PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation) noexcept {
    const auto fail = [](FrameError error, std::uint32_t id = 0u) {
        return FrameValidation{error, id};
    };
    if (!frame) return fail(FrameError::NullFrame);
    if (frame->struct_size != sizeof(PavoGles2FrameV1)) return fail(FrameError::BadStructSize);
    if (frame->abi_version != kAbiVersion) return fail(FrameError::BadAbiVersion);
    if (frame->window_generation != expected_window_generation) return fail(FrameError::StaleWindow);
    if (!frame->drawable_width || !frame->drawable_height ||
        frame->drawable_width > kMaxDrawableDimension ||
        frame->drawable_height > kMaxDrawableDimension) return fail(FrameError::InvalidDimensions);
    if (frame->field_count != kFieldCount) return fail(FrameError::BadFieldCount);
    if (!frame->fields) return fail(FrameError::NullFields);

    std::uint64_t total_bytes = 0;
    for (std::uint32_t i = 0; i < kFieldCount; ++i) {
        const auto& field = frame->fields[i];
        const std::uint32_t expected_id = i + 1u;
        if (field.field_id != expected_id) return fail(FrameError::FieldOrder, field.field_id);
        if (field.value_type != kExpectedValueTypes[expected_id])
            return fail(FrameError::WrongValueType, expected_id);
        const auto& payload = field.payload;
        if (payload.element_stride != kExpectedStrides[expected_id]) return fail(FrameError::InvalidStride, expected_id);
        if (payload.element_type != field.value_type) return fail(FrameError::WrongValueType, expected_id);
        const bool collection = (expected_id == 29u || expected_id == 32u ||
            expected_id == 33u || expected_id == 34u || expected_id == 39u || expected_id == 40u ||
            expected_id == 41u || expected_id == 42u || expected_id == 44u ||
            expected_id == 45u || expected_id == 46u || expected_id == 49u ||
            expected_id == 50u || expected_id == 51u || expected_id == 52u ||
            expected_id == 54u || expected_id == 56u);
        if (kOptionalFields[expected_id] && payload.element_count > 1u)
            return fail(FrameError::InvalidCount, expected_id);
        if (!kOptionalFields[expected_id] && !collection && payload.element_count != 1u)
            return fail(payload.element_count == 0u ? FrameError::NullPayload : FrameError::InvalidCount, expected_id);
        if (payload.element_count && !payload.data) return fail(FrameError::NullPayload, expected_id);
        if (!payload.element_count && payload.payload_bytes) return fail(FrameError::InvalidCount, expected_id);
        if (payload.element_count && (reinterpret_cast<std::uintptr_t>(payload.data) & 7u))
            return fail(FrameError::MisalignedPayload, expected_id);
        const std::uint64_t bytes = static_cast<std::uint64_t>(payload.element_count) *
                                    static_cast<std::uint64_t>(payload.element_stride);
        if (bytes > kMaxFieldBytes) return fail(FrameError::FieldTooLarge, expected_id);
        const bool composite = (expected_id == 35u || expected_id == 47u ||
            expected_id == 48u || expected_id == 56u || expected_id == 58u ||
            expected_id == 71u);
        if (composite ? (payload.payload_bytes < bytes) : (payload.payload_bytes != bytes))
            return fail(FrameError::InvalidStride, expected_id);
        if (payload.payload_bytes > kMaxFieldBytes) return fail(FrameError::FieldTooLarge, expected_id);
        if (payload.payload_bytes > kMaxFrameBytes - total_bytes) return fail(FrameError::FrameTooLarge, expected_id);
        total_bytes += payload.payload_bytes;
    }
    return fail(FrameError::Ok);
}

class FrameViewV1 {
public:
    FrameValidation bind(const PavoGles2FrameV1* frame, std::uint32_t expected_window_generation) noexcept {
        const auto result = validate_frame(frame, expected_window_generation);
        frame_ = result ? frame : nullptr;
        return result;
    }

    const PavoFrameFieldV1* field(FrameFieldId id) const noexcept {
        const auto value = static_cast<std::uint32_t>(id);
        if (!frame_ || value == 0u || value > kFieldCount) return nullptr;
        return &frame_->fields[value - 1u];
    }

    // Typed reads require the schema value-type ID as well as the C++ size.
    // Several unrelated ABI types share a byte stride (for example f32 and u32);
    // stride-only decoding can therefore reinterpret a valid frame incorrectly.
    template <typename T>
    bool read_scalar_typed(
        FrameFieldId id, std::uint32_t expected_value_type, T* output) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Frame scalar must be trivially copyable");
        if (!output) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const auto* value = field(id);
        if (!value || numeric_id == 0u || value->value_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_count != 1u ||
            value->payload.element_stride != sizeof(T) || value->payload.payload_bytes < sizeof(T) || !value->payload.data) return false;
        std::memcpy(output, value->payload.data, sizeof(T));
        return true;
    }

    template <typename T>
    bool read_array_typed(
        FrameFieldId id, std::uint32_t expected_value_type,
        const T** output, std::uint32_t* count) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Frame element must be trivially copyable");
        if (!output || !count) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const auto* value = field(id);
        if (!value || numeric_id == 0u || value->value_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_stride != sizeof(T) ||
            value->payload.payload_bytes < static_cast<std::uint64_t>(value->payload.element_count) * sizeof(T)) return false;
        if (value->payload.element_count != 0u && !value->payload.data) return false;
        *output = static_cast<const T*>(value->payload.data);
        *count = value->payload.element_count;
        return true;
    }

    // Returns a bounded view of one composite arena. Nested offsets must still
    // be checked against byte_count before every read; never trust an offset
    // merely because the top-level descriptor passed validation.
    bool read_composite(
        FrameFieldId id, std::uint32_t expected_value_type,
        const std::uint8_t** output, std::uint32_t* byte_count) const noexcept {
        if (!output || !byte_count) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const bool composite = numeric_id == 35u || numeric_id == 47u ||
            numeric_id == 48u || numeric_id == 58u ||
            numeric_id == 71u;
        const auto* value = field(id);
        if (!composite || !value || value->value_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_count != 1u ||
            value->payload.payload_bytes < value->payload.element_stride ||
            !value->payload.data) return false;
        *output = static_cast<const std::uint8_t*>(value->payload.data);
        *byte_count = value->payload.payload_bytes;
        return true;
    }

    // Resolves an offset/count pair inside a previously validated composite
    // arena. The caller supplies the schema stride for the selected nested
    // record; every arithmetic operation and the final byte range are checked.
    bool read_nested_span(
        FrameFieldId id, std::uint32_t expected_value_type,
        std::uint32_t offset, std::uint32_t count, std::uint32_t stride,
        std::uint32_t expected_stride,
        const std::uint8_t** output, std::uint32_t* byte_count) const noexcept {
        if (!output || !byte_count || stride == 0u || stride != expected_stride)
            return false;
        const std::uint8_t* arena = nullptr;
        std::uint32_t arena_bytes = 0u;
        if (!read_composite(id, expected_value_type, &arena, &arena_bytes)) return false;
        if (count == 0u) {
            if (offset != 0u) return false;
            *output = nullptr;
            *byte_count = 0u;
            return true;
        }
        if (offset == 0u || (offset & 7u) != 0u) return false;
        const std::uint64_t bytes = static_cast<std::uint64_t>(count) * stride;
        if (bytes > std::numeric_limits<std::uint32_t>::max()) return false;
        if (offset > arena_bytes || bytes > arena_bytes - offset) return false;
        *output = arena + offset;
        *byte_count = static_cast<std::uint32_t>(bytes);
        return true;
    }

    // Legacy size-checked accessors remain for existing prototype callers.
    // Production frame decoding must use the schema-typed variants above.
    template <typename T>
    bool read_scalar(FrameFieldId id, T* output) const noexcept {
        const auto numeric_id = static_cast<std::uint32_t>(id);
        return numeric_id > 0u && numeric_id <= kFieldCount &&
            read_scalar_typed(id, kExpectedValueTypes[numeric_id], output);
    }

    template <typename T>
    bool read_array(FrameFieldId id, const T** output, std::uint32_t* count) const noexcept {
        const auto numeric_id = static_cast<std::uint32_t>(id);
        return numeric_id > 0u && numeric_id <= kFieldCount &&
            read_array_typed(id, kExpectedValueTypes[numeric_id], output, count);
    }

private:
    const PavoGles2FrameV1* frame_ = nullptr;
};

#if UINTPTR_MAX == UINT32_MAX
static_assert(sizeof(PavoSliceV1) == 20, "ARMv7 PavoSliceV1 size");
static_assert(alignof(PavoSliceV1) == 4, "ARMv7 PavoSliceV1 alignment");
static_assert(offsetof(PavoSliceV1, data) == 0, "ARMv7 slice data offset");
static_assert(offsetof(PavoSliceV1, element_count) == 4, "ARMv7 slice count offset");
static_assert(offsetof(PavoSliceV1, element_stride) == 8, "ARMv7 slice stride offset");
static_assert(offsetof(PavoSliceV1, element_type) == 12, "ARMv7 slice type offset");
static_assert(offsetof(PavoSliceV1, payload_bytes) == 16, "ARMv7 slice byte length offset");
static_assert(sizeof(PavoFrameFieldV1) == 28, "ARMv7 PavoFrameFieldV1 size");
static_assert(alignof(PavoFrameFieldV1) == 4, "ARMv7 PavoFrameFieldV1 alignment");
static_assert(offsetof(PavoFrameFieldV1, field_id) == 0, "ARMv7 field ID offset");
static_assert(offsetof(PavoFrameFieldV1, value_type) == 4, "ARMv7 value type offset");
static_assert(offsetof(PavoFrameFieldV1, payload) == 8, "ARMv7 field payload offset");
static_assert(sizeof(PavoGles2FrameV1) == 48, "ARMv7 PavoGles2FrameV1 size");
static_assert(alignof(PavoGles2FrameV1) == 8, "ARMv7 PavoGles2FrameV1 alignment");
static_assert(offsetof(PavoGles2FrameV1, struct_size) == 0, "ARMv7 struct size offset");
static_assert(offsetof(PavoGles2FrameV1, abi_version) == 4, "ARMv7 ABI version offset");
static_assert(offsetof(PavoGles2FrameV1, window_generation) == 8, "ARMv7 generation offset");
static_assert(offsetof(PavoGles2FrameV1, frame_id) == 16, "ARMv7 frame_id offset");
static_assert(offsetof(PavoGles2FrameV1, drawable_width) == 24, "ARMv7 width offset");
static_assert(offsetof(PavoGles2FrameV1, drawable_height) == 28, "ARMv7 height offset");
static_assert(offsetof(PavoGles2FrameV1, field_count) == 32, "ARMv7 field count offset");
static_assert(offsetof(PavoGles2FrameV1, frame_flags) == 36, "ARMv7 frame flags offset");
static_assert(offsetof(PavoGles2FrameV1, fields) == 40, "ARMv7 fields offset");
#endif

} // namespace pavo::gles2::abi_v1
