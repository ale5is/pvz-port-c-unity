#pragma once
// ABI v1 descriptor implementation; field metadata is checked against the wire schema in CI.
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <type_traits>
#include <limits>
#include <cmath>
#include <array>
#include <algorithm>

namespace pavo::gles2::abi_v1 {

constexpr std::uint32_t kAbiVersion = 1;
constexpr std::uint32_t kFieldCount = 71;
constexpr std::uint32_t kMaxFieldBytes = 8u * 1024u * 1024u;
constexpr std::uint32_t kMaxFrameV1ColoredLights = 16u;
constexpr std::uint32_t kMaxFrameV1EmissiveLayers = 32u;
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
struct FogDataV1 {
    float color[4];
    float environmental_start;
    float environmental_end;
    float render_distance_start;
    float render_distance_end;
    float sky_end;
    float cloud_end;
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
static_assert(sizeof(FogDataV1) == 40, "fog data wire size");
static_assert(offsetof(FogDataV1, color) == 0, "fog color offset");
static_assert(offsetof(FogDataV1, environmental_start) == 16, "fog environmental start offset");
static_assert(offsetof(FogDataV1, cloud_end) == 36, "fog cloud end offset");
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
static_assert(offsetof(HudBatchV1, vertices) == 0, "HUD vertices ref offset");
static_assert(offsetof(HudBatchV1, patches) == 20, "HUD patches ref offset");
static_assert(offsetof(HudBatchV1, blend_runs) == 28, "HUD blend ref offset");
static_assert(offsetof(HudBatchV1, end_portal) == 36, "HUD portal offset");
static_assert(offsetof(CloudsInputV1, bitmap) == 8, "cloud bitmap ref offset");
static_assert(offsetof(CloudsInputV1, camera) == 24, "cloud camera offset");
static_assert(offsetof(LightningInputV1, uv) == 8, "lightning UV offset");
static_assert(offsetof(BorderDrawV1, transforms) == 324, "border transforms offset");
static_assert(offsetof(BorderDrawV1, sides) == 356, "border sides ref offset");
static_assert(offsetof(PostRequestV1, globals) == 16, "post globals offset");

enum class FrameError : std::uint32_t {
    Ok = 0, NullFrame, BadStructSize, BadAbiVersion, StaleWindow,
    InvalidDimensions, BadFieldCount, NullFields, FieldOrder,
    WrongValueType, InvalidStride, NullPayload, MisalignedPayload,
    FieldTooLarge, FrameTooLarge, InvalidCount, NonFinite, InvalidFrameFlags,
    MisalignedDescriptor
};
static_assert(static_cast<std::uint32_t>(FrameError::NonFinite) == 16u, "FrameError ABI ordinal mismatch");
static_assert(static_cast<std::uint32_t>(FrameError::InvalidFrameFlags) == 17u, "FrameError ABI ordinal mismatch");
static_assert(static_cast<std::uint32_t>(FrameError::MisalignedDescriptor) == 18u, "FrameError ABI ordinal mismatch");

struct FrameValidation {
    FrameError error;
    std::uint32_t field_id;
    explicit operator bool() const { return error == FrameError::Ok; }
};

struct FrameFieldBytesV1 {
    std::uint32_t field_id = 0;
    std::uint32_t value_type = 0;
    std::uint32_t element_count = 0;
    std::uint32_t element_stride = 0;
    std::uint32_t element_type = 0;
    std::uint32_t payload_bytes = 0;
    const std::uint8_t* data = nullptr;
};

// Index zero is unused; these arrays are emitted in schema field_id order.
inline constexpr std::uint32_t kExpectedValueTypes[kFieldCount + 1] = {0, 12, 1, 1, 1, 12, 7, 6, 14, 14, 15, 13, 6, 1, 1, 6, 1, 6, 16, 6, 6, 6, 6, 6, 18, 17, 8, 19, 6, 20, 6, 6, 21, 21, 21, 22, 1, 1, 6, 23, 23, 24, 25, 26, 27, 28, 29, 30, 31, 23, 23, 23, 23, 32, 23, 1, 33, 34, 35, 1, 1, 10, 9, 5, 7, 1, 1, 1, 16, 6, 1, 36};
inline constexpr std::uint32_t kExpectedStrides[kFieldCount + 1] = {0, 24, 4, 4, 4, 24, 8, 4, 64, 64, 128, 16, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 16, 8, 12, 40, 4, 48, 4, 4, 32, 32, 32, 84, 4, 4, 4, 44, 44, 28, 80, 16, 16, 32, 16, 88, 16, 44, 44, 44, 44, 68, 44, 4, 200, 208, 364, 4, 4, 32, 16, 8, 8, 4, 4, 4, 4, 4, 4, 52};
inline constexpr std::uint8_t kOptionalFields[kFieldCount + 1] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0};
inline constexpr const char* kFieldNames[kFieldCount + 1] = {nullptr, "camera", "yaw", "pitch", "fov_degrees", "eye", "eye_rotation", "first_person", "bob", "spin", "sky", "shadow_scene_revision", "shadow_cache", "distance", "detail_distance", "distant_terrain", "depth_far", "underwater", "water_plane", "cave_culling", "title", "sky_blocked", "skybox", "end_sky", "end_sky_sprite", "environment_fog", "water_fog", "fog", "dark_disc", "outline", "outline_after_terrain", "outline_high_contrast", "debug_lines", "debug_lines_on_top", "debug_crosshair", "hud", "glint_alpha", "glint_ticks", "nether_lighting", "entities", "glowing", "entity_spans", "weather", "weather_time", "dynamic_lights", "colored_lights", "emissive_layers", "clouds", "lightning", "additive", "see_through", "shadow_only", "celestial", "stars", "hand", "hand_fov_degrees", "screen", "pack", "border", "game_time", "shader_game_time", "end_portal_sprites", "crumbling_sprite", "ticks", "darkness", "night_vision", "block_flicker", "boss_darken", "menu_blur", "menu_blur_cache", "chunk_fade", "post_effects"};

struct FiniteSpanV1 { std::uint32_t field_id, offset, width, scalar_bytes; };
inline constexpr FiniteSpanV1 kFiniteSpans[] = {
    {1u, 0u, 24u, 8u},
    {2u, 0u, 4u, 4u},
    {3u, 0u, 4u, 4u},
    {4u, 0u, 4u, 4u},
    {5u, 0u, 24u, 8u},
    {6u, 0u, 8u, 4u},
    {8u, 0u, 64u, 4u},
    {9u, 0u, 64u, 4u},
    {10u, 0u, 128u, 4u},
    {13u, 0u, 4u, 4u},
    {14u, 0u, 4u, 4u},
    {16u, 0u, 4u, 4u},
    {18u, 0u, 4u, 4u},
    {24u, 0u, 16u, 4u},
    {25u, 0u, 8u, 4u},
    {26u, 0u, 12u, 4u},
    {27u, 0u, 40u, 4u},
    {29u, 0u, 48u, 8u},
    // Debug line colour bytes at [24, 28) are a packed ARGB word, not a float.
    {32u, 0u, 24u, 4u}, {32u, 28u, 4u, 4u},
    {33u, 0u, 24u, 4u}, {33u, 28u, 4u, 4u},
    {34u, 0u, 24u, 4u}, {34u, 28u, 4u, 4u},
    {36u, 0u, 4u, 4u},
    {37u, 0u, 4u, 4u},
    {39u, 0u, 20u, 4u},
    {39u, 36u, 8u, 4u},
    {40u, 0u, 20u, 4u},
    {40u, 36u, 8u, 4u},
    {42u, 0u, 52u, 4u},
    {43u, 0u, 16u, 4u},
    {44u, 0u, 16u, 4u},
    {45u, 0u, 32u, 4u},
    {49u, 0u, 20u, 4u},
    {49u, 36u, 8u, 4u},
    {50u, 0u, 20u, 4u},
    {50u, 36u, 8u, 4u},
    {51u, 0u, 20u, 4u},
    {51u, 36u, 8u, 4u},
    {52u, 0u, 20u, 4u},
    {52u, 36u, 8u, 4u},
    {53u, 0u, 68u, 4u},
    {54u, 0u, 20u, 4u},
    {54u, 36u, 8u, 4u},
    {55u, 0u, 4u, 4u},
    {57u, 8u, 8u, 4u},
    {57u, 20u, 4u, 4u},
    {57u, 36u, 4u, 4u},
    {57u, 52u, 8u, 4u},
    {57u, 80u, 128u, 4u},
    {59u, 0u, 4u, 4u},
    {60u, 0u, 4u, 4u},
    {61u, 0u, 32u, 4u},
    {62u, 0u, 16u, 4u},
    {64u, 0u, 8u, 4u},
    {65u, 0u, 4u, 4u},
    {66u, 0u, 4u, 4u},
    {67u, 0u, 4u, 4u},
    {68u, 0u, 4u, 4u},
    {70u, 0u, 4u, 4u},
};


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

inline std::uint32_t read_u32_le(const std::uint8_t* bytes, std::uint32_t offset) noexcept {
    std::uint32_t value = 0;
    std::memcpy(&value, bytes + offset, sizeof(value));
    return value;
}
inline bool finite_f32_range(const std::uint8_t* bytes, std::uint32_t begin, std::uint32_t end) noexcept {
    if ((end - begin) % 4u) return false;
    for (std::uint32_t at = begin; at < end; at += 4u) {
        float value = 0.0f;
        std::memcpy(&value, bytes + at, sizeof(value));
        if (!std::isfinite(value)) return false;
    }
    return true;
}
inline bool finite_f64_range(const std::uint8_t* bytes, std::uint32_t begin, std::uint32_t end) noexcept {
    if ((end - begin) % 8u) return false;
    for (std::uint32_t at = begin; at < end; at += 8u) {
        double value = 0.0;
        std::memcpy(&value, bytes + at, sizeof(value));
        if (!std::isfinite(value)) return false;
    }
    return true;
}
inline FrameError validate_finite_spans(
    std::uint32_t field_id, const std::uint8_t* bytes,
    std::uint32_t element_count, std::uint32_t element_stride) noexcept {
    if (!element_count) return FrameError::Ok;
    if (!bytes || !element_stride) return FrameError::InvalidStride;
    for (const auto& span : kFiniteSpans) {
        if (span.field_id != field_id) continue;
        if (span.offset > element_stride || span.width > element_stride - span.offset ||
            !span.scalar_bytes || span.width % span.scalar_bytes) return FrameError::InvalidStride;
        for (std::uint32_t element = 0; element < element_count; ++element) {
            const std::uint64_t base = static_cast<std::uint64_t>(element) * element_stride;
            if (base > UINT32_MAX) return FrameError::FieldTooLarge;
            const auto* current = bytes + static_cast<std::uint32_t>(base);
            const bool finite = span.scalar_bytes == 4u
                ? finite_f32_range(current, span.offset, span.offset + span.width)
                : span.scalar_bytes == 8u
                    ? finite_f64_range(current, span.offset, span.offset + span.width)
                    : false;
            if (!finite) return FrameError::NonFinite;
        }
    }
    return FrameError::Ok;
}
inline bool nested_span(
    const std::uint8_t* arena, std::uint32_t arena_bytes,
    std::uint32_t offset, std::uint32_t count, std::uint32_t stride,
    const std::uint8_t** output, std::uint32_t* byte_count) noexcept {
    if (!output || !byte_count || !stride) return false;
    if (!count) {
        if (offset) return false;
        *output = nullptr;
        *byte_count = 0;
        return true;
    }
    const std::uint64_t bytes = static_cast<std::uint64_t>(count) * stride;
    if (!offset || (offset & 7u) || bytes > UINT32_MAX ||
        offset > arena_bytes || bytes > arena_bytes - offset) return false;
    *output = arena + offset;
    *byte_count = static_cast<std::uint32_t>(bytes);
    return true;
}
inline bool valid_utf8(const std::uint8_t* s, std::uint32_t n) noexcept {
    std::uint32_t i = 0;
    while (i < n) {
        const std::uint8_t c = s[i++];
        if (c <= 0x7f) continue;
        std::uint32_t need = 0;
        std::uint32_t code = 0;
        if (c >= 0xc2 && c <= 0xdf) { need = 1; code = c & 0x1fu; }
        else if (c >= 0xe0 && c <= 0xef) { need = 2; code = c & 0x0fu; }
        else if (c >= 0xf0 && c <= 0xf4) { need = 3; code = c & 0x07u; }
        else return false;
        if (need > n - i) return false;
        for (std::uint32_t j = 0; j < need; ++j) {
            const std::uint8_t t = s[i++];
            if ((t & 0xc0u) != 0x80u) return false;
            code = (code << 6) | (t & 0x3fu);
        }
        if ((need == 2 && code < 0x800u) || (need == 3 && code < 0x10000u) ||
            code > 0x10ffffu || (code >= 0xd800u && code <= 0xdfffu)) return false;
    }
    return true;
}
inline bool validate_hud_arena(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n < 84 || !finite_f32_range(b, 8, 20) ||
        !finite_f32_range(b, 36, 80)) return false;
    const std::uint8_t* vertices = nullptr;
    const std::uint8_t* patches = nullptr;
    const std::uint8_t* runs = nullptr;
    std::uint32_t vertex_bytes = 0, patch_bytes = 0, run_bytes = 0;
    const auto vo = read_u32_le(b, 0), vc = read_u32_le(b, 4);
    if (!nested_span(b, n, vo, vc, 36, &vertices, &vertex_bytes)) return false;
    for (std::uint32_t at = 0; at < vertex_bytes; at += 36)
        if (!finite_f32_range(vertices, at, at + 16) ||
            !finite_f32_range(vertices, at + 20, at + 32)) return false;
    if (!nested_span(b, n, read_u32_le(b, 20), read_u32_le(b, 24), 24, &patches, &patch_bytes)) return false;
    for (std::uint32_t at = 0; at < patch_bytes; at += 24) {
        const auto w = read_u32_le(patches + at, 8), h = read_u32_le(patches + at, 12);
        if (!w || !h || static_cast<std::uint64_t>(w) * h * 4u > UINT32_MAX) return false;
        const auto ro = read_u32_le(patches + at, 16), rb = read_u32_le(patches + at, 20);
        const std::uint8_t* pixels = nullptr; std::uint32_t pixel_bytes = 0;
        if (rb != w * h * 4u || !nested_span(b, n, ro, rb, 1, &pixels, &pixel_bytes)) return false;
    }
    if (!nested_span(b, n, read_u32_le(b, 28), read_u32_le(b, 32), 28, &runs, &run_bytes)) return false;
    std::uint32_t previous_end = 0;
    for (std::uint32_t at = 0; at < run_bytes; at += 28) {
        const auto start = read_u32_le(runs + at, 0), end = read_u32_le(runs + at, 4);
        const auto tag = read_u32_le(runs + at, 8);
        if (start > end || end > vc || start < previous_end || tag > 5) return false;
        previous_end = end;
    }
    return true;
}
inline bool validate_clouds_arena(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n < 88) return false;
    const auto w = read_u32_le(b, 0), h = read_u32_le(b, 4);
    if (!w || !h || static_cast<std::uint64_t>(w) * h > 65536u) return false;
    const std::uint8_t* bitmap = nullptr; std::uint32_t bitmap_bytes = 0;
    if (!nested_span(b, n, read_u32_le(b, 8), read_u32_le(b, 12), 1, &bitmap, &bitmap_bytes) ||
        bitmap_bytes != w * h) return false;
    for (std::uint32_t i = 0; i < bitmap_bytes; ++i) if (bitmap[i] > 1) return false;
    if (!finite_f32_range(b, 16, 24) || !finite_f32_range(b, 72, 88)) return false;
    for (std::uint32_t i = 0; i < 3; ++i) {
        double v = 0; std::memcpy(&v, b + 24 + i * 8, 8);
        if (!std::isfinite(v)) return false;
    }
    double partial = 0; std::memcpy(&partial, b + 56, 8);
    return std::isfinite(partial) && read_u32_le(b, 68) <= 1;
}
inline bool validate_lightning_arena(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n < 16 || !finite_f32_range(b, 8, 16)) return false;
    const std::uint8_t* bolts = nullptr; std::uint32_t bolt_bytes = 0;
    if (!nested_span(b, n, read_u32_le(b, 0), read_u32_le(b, 4), 32, &bolts, &bolt_bytes)) return false;
    for (std::uint32_t at = 0; at < bolt_bytes; at += 32)
        for (std::uint32_t axis = 0; axis < 3; ++axis) {
            double v = 0; std::memcpy(&v, bolts + at + axis * 8, 8);
            if (!std::isfinite(v)) return false;
        }
    return true;
}
inline bool validate_border_arena(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n < 364 || read_u32_le(b, 320) > 1 ||
        !finite_f32_range(b, 0, 320) || !finite_f32_range(b, 324, 356)) return false;
    const auto count = read_u32_le(b, 360);
    const auto offset = read_u32_le(b, 356);
    if (count > 4u) return false;
    if (!count) return offset == 0u && n == 364u;
    if (offset != 368u || (offset & 7u)) return false;
    if (b[364] || b[365] || b[366] || b[367]) return false;
    const std::uint8_t* sides = nullptr; std::uint32_t side_bytes = 0;
    if (!nested_span(b, n, offset, count, 4, &sides, &side_bytes) ||
        static_cast<std::uint64_t>(offset) + side_bytes != n) return false;
    std::uint32_t seen = 0u;
    for (std::uint32_t at = 0; at < side_bytes; at += 4) {
        const auto side = read_u32_le(sides, at);
        if (side >= 4u || (seen & (1u << side))) return false;
        seen |= 1u << side;
    }
    return true;
}
inline bool validate_post_arena(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n < 52 || !finite_f32_range(b, 12, 16) ||
        !finite_f32_range(b, 28, 48) || read_u32_le(b, 48) > 1) return false;
    const auto count = read_u32_le(b, 4);
    if (count > 32) return false;
    const std::uint8_t* refs = nullptr; std::uint32_t ref_bytes = 0;
    if (!nested_span(b, n, read_u32_le(b, 0), count, 8, &refs, &ref_bytes)) return false;
    for (std::uint32_t at = 0; at < ref_bytes; at += 8) {
        const auto off = read_u32_le(refs + at, 0), len = read_u32_le(refs + at, 4);
        const std::uint8_t* value = nullptr; std::uint32_t value_bytes = 0;
        if (!len || len > 128 || !nested_span(b, n, off, len, 1, &value, &value_bytes) ||
            !valid_utf8(value, value_bytes)) return false;
    }
    return true;
}
inline bool validate_screen_quads(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (n % 200u || n / 200u > 256u) return false;
    for (std::uint32_t at = 0; at < n; at += 200) {
        if (!finite_f32_range(b + at, 0, 192) ||
            read_u32_le(b + at, 192) > 1 || (read_u32_le(b + at, 196) & ~3u)) return false;
    }
    return true;
}
inline bool composite_has_nonfinite(std::uint32_t id, const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b) return false;
    switch (id) {
        case 35: {
            if (n < 84) return false;
            if (!finite_f32_range(b, 8, 20) || !finite_f32_range(b, 36, 80)) return true;
            const std::uint8_t* vertices = nullptr; std::uint32_t bytes = 0;
            if (!nested_span(b, n, read_u32_le(b, 0), read_u32_le(b, 4), 36, &vertices, &bytes)) return false;
            for (std::uint32_t at = 0; at < bytes; at += 36)
                if (!finite_f32_range(vertices, at, at + 16) ||
                    !finite_f32_range(vertices, at + 20, at + 32)) return true;
            return false;
        }
        case 47: {
            if (n < 88) return false;
            if (!finite_f32_range(b, 16, 24) || !finite_f64_range(b, 24, 48) ||
                !finite_f64_range(b, 56, 64) || !finite_f32_range(b, 72, 88)) return true;
            return false;
        }
        case 48: {
            if (n < 16) return false;
            if (!finite_f32_range(b, 8, 16)) return true;
            const std::uint8_t* bolts = nullptr; std::uint32_t bytes = 0;
            if (!nested_span(b, n, read_u32_le(b, 0), read_u32_le(b, 4), 32, &bolts, &bytes)) return false;
            for (std::uint32_t at = 0; at < bytes; at += 32)
                if (!finite_f64_range(bolts + at, 0, 24)) return true;
            return false;
        }
        case 58:
            return n >= 364 && (!finite_f32_range(b, 0, 320) ||
                !finite_f32_range(b, 324, 356));
        case 71:
            return n >= 52 && (!finite_f32_range(b, 12, 16) ||
                !finite_f32_range(b, 28, 48));
        default:
            return false;
    }
}
inline bool screen_has_nonfinite(const std::uint8_t* b, std::uint32_t n) noexcept {
    if (!b || n % 200u) return false;
    for (std::uint32_t at = 0; at < n; at += 200)
        if (!finite_f32_range(b + at, 0, 192)) return true;
    return false;
}
inline bool validate_composite_payload(std::uint32_t id, const std::uint8_t* b, std::uint32_t n) noexcept {
    switch (id) {
        case 35: return validate_hud_arena(b, n);
        case 47: return validate_clouds_arena(b, n);
        case 48: return validate_lightning_arena(b, n);
        case 58: return validate_border_arena(b, n);
        case 71: return validate_post_arena(b, n);
        default: return true;
    }
}

inline bool is_collection_field(std::uint32_t field_id) noexcept {
    switch (field_id) {
        case 29u: // outline
        case 32u: // debug_lines
        case 33u: // debug_lines_on_top
        case 34u: // debug_crosshair
        case 39u: // entities
        case 40u: // glowing
        case 41u: // entity_spans
        case 42u: // weather
        case 44u: // dynamic_lights
        case 45u: // colored_lights
        case 46u: // emissive_layers
        case 49u: // additive
        case 50u: // see_through
        case 51u: // shadow_only
        case 52u: // celestial
        case 54u: // hand
        case 56u: // screen
            return true;
        default:
            return false;
    }
}

inline bool is_quad_vertex_field(std::uint32_t field_id) noexcept {
    // Horizon stores these render batches as complete four-vertex quads.
    // Downstream EntityBatch/Weather paths use as_chunks<4>(); reject partial
    // quads here instead of silently dropping trailing vertices.
    switch (field_id) {
        case 39u: // entities
        case 40u: // glowing
        case 42u: // weather
        case 49u: // additive
        case 50u: // see_through
        case 51u: // shadow_only
        case 52u: // celestial
        case 54u: // hand
            return true;
        default:
            return false;
    }
}

inline bool is_borrowed_entity_vertex_field(std::uint32_t field_id) noexcept {
    // Rust borrows repr(C) Pod Vertex slices directly: sizeof=44, alignof=4.
    // Every other Frame v1 payload remains in the 8-byte-aligned wire arena.
    switch (field_id) {
        case 39u: // entities
        case 40u: // glowing
        case 49u: // additive
        case 50u: // see-through
        case 51u: // shadow-only
        case 52u: // celestial
        case 54u: // hand
            return true;
        default:
            return false;
    }
}

inline FrameValidation validate_frame(
    const PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation) noexcept {
    const auto fail = [](FrameError error, std::uint32_t id = 0u) {
        return FrameValidation{error, id};
    };
    if (!frame) return fail(FrameError::NullFrame);
    if ((reinterpret_cast<std::uintptr_t>(frame) & (alignof(PavoGles2FrameV1) - 1u)) != 0u)
        return fail(FrameError::MisalignedDescriptor);
    if (frame->struct_size != sizeof(PavoGles2FrameV1)) return fail(FrameError::BadStructSize);
    if (frame->abi_version != kAbiVersion) return fail(FrameError::BadAbiVersion);
    // ABI v1 defines no frame flags. Reject unknown bits rather than silently
    // accepting semantics this renderer does not understand.
    if (frame->frame_flags != 0u) return fail(FrameError::InvalidFrameFlags);
    if (frame->window_generation != expected_window_generation) return fail(FrameError::StaleWindow);
    if (!frame->drawable_width || !frame->drawable_height ||
        frame->drawable_width > kMaxDrawableDimension ||
        frame->drawable_height > kMaxDrawableDimension) return fail(FrameError::InvalidDimensions);
    if (frame->field_count != kFieldCount) return fail(FrameError::BadFieldCount);
    if (!frame->fields) return fail(FrameError::NullFields);
    if ((reinterpret_cast<std::uintptr_t>(frame->fields) & (alignof(PavoFrameFieldV1) - 1u)) != 0u)
        return fail(FrameError::MisalignedDescriptor);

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
        if (expected_id == 45u && payload.element_count > kMaxFrameV1ColoredLights)
            return fail(FrameError::FieldTooLarge, expected_id);
        if (expected_id == 46u && payload.element_count > kMaxFrameV1EmissiveLayers)
            return fail(FrameError::FieldTooLarge, expected_id);
        const std::uint64_t bytes = static_cast<std::uint64_t>(payload.element_count) *
                                    static_cast<std::uint64_t>(payload.element_stride);
        if (bytes > kMaxFieldBytes) return fail(FrameError::FieldTooLarge, expected_id);
        const bool collection = (expected_id == 29u || expected_id == 32u ||
            expected_id == 33u || expected_id == 34u || expected_id == 39u || expected_id == 40u ||
            expected_id == 41u || expected_id == 42u || expected_id == 44u ||
            expected_id == 45u || expected_id == 46u || expected_id == 49u ||
            expected_id == 50u || expected_id == 51u || expected_id == 52u ||
            expected_id == 54u || expected_id == 56u);
        if (is_quad_vertex_field(expected_id) && (payload.element_count % 4u) != 0u)
            return fail(FrameError::InvalidCount, expected_id);
        if (kOptionalFields[expected_id] && payload.element_count > 1u)
            return fail(FrameError::InvalidCount, expected_id);
        if (!kOptionalFields[expected_id] && !collection && payload.element_count != 1u)
            return fail(payload.element_count == 0u ? FrameError::NullPayload : FrameError::InvalidCount, expected_id);
        if (payload.element_count && !payload.data) return fail(FrameError::NullPayload, expected_id);
        if (!payload.element_count && payload.payload_bytes) return fail(FrameError::InvalidCount, expected_id);
        const std::uintptr_t payload_alignment_mask =
            is_borrowed_entity_vertex_field(expected_id) ? 3u : 7u;
        if (payload.element_count &&
            (reinterpret_cast<std::uintptr_t>(payload.data) & payload_alignment_mask))
            return fail(FrameError::MisalignedPayload, expected_id);

        const bool composite = (expected_id == 35u || expected_id == 47u ||
            expected_id == 48u || expected_id == 58u ||
            expected_id == 71u);
        if (composite ? (payload.payload_bytes < bytes) : (payload.payload_bytes != bytes))
            return fail(FrameError::InvalidStride, expected_id);
        if (payload.payload_bytes > kMaxFieldBytes) return fail(FrameError::FieldTooLarge, expected_id);
        if (payload.payload_bytes > kMaxFrameBytes - total_bytes) return fail(FrameError::FrameTooLarge, expected_id);
        total_bytes += payload.payload_bytes;
    }

    // Validate every descriptor and the aggregate byte cap before reading
    // any payload. The ABI caller guarantees declared payload ranges remain
    // readable for this synchronous call.
    for (std::uint32_t index = 0; index < kFieldCount; ++index) {
        const std::uint32_t expected_id = index + 1u;
        const auto& payload = frame->fields[index].payload;
        if (!payload.element_count) continue;
        const auto* bytes_ptr = static_cast<const std::uint8_t*>(payload.data);
        // ABI value type 6 is BOOL32. The schema requires canonical 0/1,
        // not merely a four-byte integer. Reject malformed booleans before
        // any consumer can branch on attacker-controlled noncanonical bits.
        if (kExpectedValueTypes[expected_id] == 6u &&
            read_u32_le(bytes_ptr, 0u) > 1u)
            return fail(FrameError::InvalidCount, expected_id);
        if ((expected_id == 35u || expected_id == 47u || expected_id == 48u ||
             expected_id == 58u || expected_id == 71u) && payload.element_count == 1u) {
            if (composite_has_nonfinite(expected_id, bytes_ptr, payload.payload_bytes))
                return fail(FrameError::NonFinite, expected_id);
            if (!validate_composite_payload(expected_id, bytes_ptr, payload.payload_bytes))
                return fail(FrameError::InvalidCount, expected_id);
        } else if (expected_id == 56u) {
            if (screen_has_nonfinite(bytes_ptr, payload.payload_bytes))
                return fail(FrameError::NonFinite, expected_id);
            if (!validate_screen_quads(bytes_ptr, payload.payload_bytes))
                return fail(FrameError::InvalidCount, expected_id);
        } else {
            const auto finite = validate_finite_spans(
                expected_id, bytes_ptr, payload.element_count, payload.element_stride);
            if (finite != FrameError::Ok) return fail(finite, expected_id);
        }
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

    // Unified, non-aliasing view used by the native frame consumer. It exposes
    // every one of the 71 schema entries while preserving their exact wire
    // metadata; callers must still decode records with typed readers below.
    bool read_field_bytes(
        FrameFieldId id, FrameFieldBytesV1* output) const noexcept {
        if (output) *output = FrameFieldBytesV1{};
        if (!output) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const auto* source = field(id);
        if (!source || numeric_id == 0u || numeric_id > kFieldCount ||
            source->field_id != numeric_id ||
            source->value_type != kExpectedValueTypes[numeric_id] ||
            source->payload.element_type != source->value_type ||
            source->payload.element_stride != kExpectedStrides[numeric_id] ||
            source->payload.payload_bytes > kMaxFieldBytes ||
            source->payload.payload_bytes <
                static_cast<std::uint64_t>(source->payload.element_count) *
                    source->payload.element_stride ||
            (source->payload.element_count != 0u && !source->payload.data) ||
            (source->payload.element_count == 0u &&
                (source->payload.payload_bytes != 0u || source->payload.data != nullptr)))
            return false;
        output->field_id = source->field_id;
        output->value_type = source->value_type;
        output->element_count = source->payload.element_count;
        output->element_stride = source->payload.element_stride;
        output->element_type = source->payload.element_type;
        output->payload_bytes = source->payload.payload_bytes;
        output->data = static_cast<const std::uint8_t*>(source->payload.data);
        return true;
    }

    // Materialize the bounded metadata view for all schema fields after
    // bind() has validated the descriptor. Payload bytes remain borrowed.
    bool read_all_fields(
        FrameFieldBytesV1* output, std::uint32_t output_capacity,
        std::uint32_t* error_field_id = nullptr) const noexcept {
        if (error_field_id) *error_field_id = 0u;
        if (output) {
            const auto clear_count = output_capacity < kFieldCount
                ? output_capacity : kFieldCount;
            for (std::uint32_t index = 0; index < clear_count; ++index)
                output[index] = FrameFieldBytesV1{};
        }
        if (!frame_ || !output || output_capacity < kFieldCount) {
            if (error_field_id) *error_field_id = output_capacity;
            return false;
        }
        for (std::uint32_t id = 1u; id <= kFieldCount; ++id) {
            FrameFieldBytesV1 field_bytes{};
            if (!read_field_bytes(static_cast<FrameFieldId>(id), &field_bytes)) {
                for (std::uint32_t index = 0; index < kFieldCount; ++index)
                    output[index] = FrameFieldBytesV1{};
                if (error_field_id) *error_field_id = id;
                return false;
            }
            output[id - 1u] = field_bytes;
        }
        return true;
    }

    std::uint64_t frame_id() const noexcept {
        return frame_ ? frame_->frame_id : 0u;
    }

    const PavoGles2FrameV1* descriptor() const noexcept {
        return frame_;
    }
    std::uint32_t window_generation() const noexcept {
        return frame_ ? frame_->window_generation : 0u;
    }
    std::uint32_t drawable_width() const noexcept {
        return frame_ ? frame_->drawable_width : 0u;
    }
    std::uint32_t drawable_height() const noexcept {
        return frame_ ? frame_->drawable_height : 0u;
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
            value->payload.element_stride != sizeof(T) || value->payload.payload_bytes != sizeof(T) || !value->payload.data) return false;
        std::memcpy(output, value->payload.data, sizeof(T));
        return true;
    }

    // Expose ABI arrays as bytes, never as aliased C++ objects: the storage is
    // owned by Rust and contains serialized wire records, not live T instances.
    bool read_array_bytes(
        FrameFieldId id, std::uint32_t expected_value_type,
        const std::uint8_t** output, std::uint32_t* count,
        std::uint32_t* stride) const noexcept {
        if (output) *output = nullptr;
        if (count) *count = 0u;
        if (stride) *stride = 0u;
        if (!output || !count || !stride) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        // Fields 61/62 are fixed arrays (the two End Portal rects and one
        // crumbling rect), not collection batches. Permit them here without
        // changing is_collection_field() or broadening the collection allowlist.
        const bool fixed_array_field = numeric_id == 61u || numeric_id == 62u;
        const auto* value = field(id);
        if (!value || numeric_id == 0u ||
            (!is_collection_field(numeric_id) && !fixed_array_field) ||
            value->value_type != expected_value_type ||
            value->payload.element_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_stride != kExpectedStrides[numeric_id] ||
            value->payload.payload_bytes < static_cast<std::uint64_t>(value->payload.element_count) *
                value->payload.element_stride) return false;
        if (fixed_array_field && (value->payload.element_count != 1u ||
            value->payload.payload_bytes != value->payload.element_stride ||
            value->payload.data == nullptr)) return false;
        if (value->payload.element_count != 0u && !value->payload.data) return false;
        *output = static_cast<const std::uint8_t*>(value->payload.data);
        *count = value->payload.element_count;
        *stride = value->payload.element_stride;
        return true;
    }

    template <typename T>
    bool read_array_element_typed(
        FrameFieldId id, std::uint32_t expected_value_type,
        std::uint32_t index, T* output, std::uint32_t* count) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Frame element must be trivially copyable");
        if (count) *count = 0u;
        if (!output || !count) return false;
        const std::uint8_t* bytes = nullptr;
        std::uint32_t element_count = 0u, stride = 0u;
        if (!read_array_bytes(id, expected_value_type, &bytes, &element_count, &stride) ||
            stride != sizeof(T) || index >= element_count || !bytes) return false;
        const std::uint64_t offset = static_cast<std::uint64_t>(index) * stride;
        if (offset > std::numeric_limits<std::uint32_t>::max()) return false;
        std::memcpy(output, bytes + static_cast<std::uint32_t>(offset), sizeof(T));
        *count = element_count;
        return true;
    }

    // Returns the complete bounded view of a composite arena. validate_frame()
    // has already revalidated every known nested span and tag; callers should
    // still use read_nested_span/read_nested_element rather than hand arithmetic.
    bool read_composite(
        FrameFieldId id, std::uint32_t expected_value_type,
        const std::uint8_t** output, std::uint32_t* byte_count) const noexcept {
        if (output) *output = nullptr;
        if (byte_count) *byte_count = 0u;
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

    // Optional composite arenas use the same canonical absence encoding as
    // optional scalars, but a present arena may contain nested records beyond
    // its fixed header. Return the complete bounded byte extent for decoding.
    bool read_optional_composite(
        FrameFieldId id, std::uint32_t expected_value_type,
        const std::uint8_t** output, std::uint32_t* byte_count,
        bool* present) const noexcept {
        if (output) *output = nullptr;
        if (byte_count) *byte_count = 0u;
        if (present) *present = false;
        if (!output || !byte_count || !present) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const bool composite = numeric_id == 47u || numeric_id == 58u;
        const auto* value = field(id);
        if (!composite || !value || numeric_id == 0u ||
            numeric_id > kFieldCount || !kOptionalFields[numeric_id] ||
            value->value_type != expected_value_type ||
            value->payload.element_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_stride != kExpectedStrides[numeric_id])
            return false;
        if (value->payload.element_count == 0u) {
            if (value->payload.payload_bytes != 0u ||
                value->payload.data != nullptr) return false;
            return true;
        }
        if (value->payload.element_count != 1u ||
            value->payload.payload_bytes < value->payload.element_stride ||
            value->payload.payload_bytes > kMaxFieldBytes ||
            !value->payload.data) return false;
        *output = static_cast<const std::uint8_t*>(value->payload.data);
        *byte_count = value->payload.payload_bytes;
        *present = true;
        return true;
    }

    template <typename T>
    bool read_composite_header(
        FrameFieldId id, std::uint32_t expected_value_type, T* output) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Composite header must be trivially copyable");
        if (!output) return false;
        const std::uint8_t* arena = nullptr;
        std::uint32_t arena_bytes = 0u;
        const auto* value = field(id);
        if (!value || sizeof(T) != value->payload.element_stride ||
            !read_composite(id, expected_value_type, &arena, &arena_bytes) ||
            sizeof(T) > arena_bytes) return false;
        std::memcpy(output, arena, sizeof(T));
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
        if (output) *output = nullptr;
        if (byte_count) *byte_count = 0u;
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

    template <typename T>
    bool read_nested_element(
        FrameFieldId id, std::uint32_t expected_value_type,
        std::uint32_t offset, std::uint32_t count, std::uint32_t index,
        std::uint32_t expected_stride, T* output) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Nested element must be trivially copyable");
        if (!output || expected_stride != sizeof(T) || index >= count) return false;
        const std::uint8_t* bytes = nullptr;
        std::uint32_t byte_count = 0u;
        if (!read_nested_span(
                id, expected_value_type, offset, count,
                static_cast<std::uint32_t>(sizeof(T)),
                expected_stride, &bytes, &byte_count) || !bytes)
            return false;
        const std::uint64_t offset_bytes = static_cast<std::uint64_t>(index) * sizeof(T);
        if (offset_bytes > byte_count || sizeof(T) > byte_count - offset_bytes) return false;
        std::memcpy(output, bytes + static_cast<std::uint32_t>(offset_bytes), sizeof(T));
        return true;
    }

    // Optional fixed-size values encode absence as a canonical empty slice and
    // presence as exactly one typed record. Clear both outputs before reading so
    // callers can never accidentally reuse a previous frame's optional value.
    template <typename T>
    bool read_optional_value_typed(
        FrameFieldId id, std::uint32_t expected_value_type,
        T* output, bool* present) const noexcept {
        static_assert(std::is_trivially_copyable_v<T>, "Optional value must be trivially copyable");
        if (output) *output = T{};
        if (present) *present = false;
        if (!output || !present) return false;
        const auto numeric_id = static_cast<std::uint32_t>(id);
        const auto* value = field(id);
        if (!value || numeric_id == 0u || numeric_id > kFieldCount ||
            !kOptionalFields[numeric_id] ||
            value->value_type != expected_value_type ||
            kExpectedValueTypes[numeric_id] != expected_value_type ||
            value->payload.element_stride != sizeof(T) ||
            value->payload.element_type != expected_value_type) return false;
        if (value->payload.element_count == 0u) {
            if (value->payload.payload_bytes != 0u || value->payload.data != nullptr)
                return false;
            return true;
        }
        if (value->payload.element_count != 1u ||
            value->payload.payload_bytes != sizeof(T) || !value->payload.data)
            return false;
        std::memcpy(output, value->payload.data, sizeof(T));
        *present = true;
        return true;
    }

    // Legacy scalar reads still copy bytes into caller-owned objects.
    template <typename T>
    bool read_scalar(FrameFieldId id, T* output) const noexcept {
        const auto numeric_id = static_cast<std::uint32_t>(id);
        return numeric_id > 0u && numeric_id <= kFieldCount &&
            read_scalar_typed(id, kExpectedValueTypes[numeric_id], output);
    }

private:
    const PavoGles2FrameV1* frame_ = nullptr;
};

// One converted entity quad, not a frame-sized duplicate. The Frame v1 source
// remains borrowed from Rust; the native consumer reuses this six-vertex
// scratch for each ordered material batch and submits it before decoding the
// next batch. Layout is intentionally identical to Gles2TerrainVertex.
struct FrameEntityVertexV1Native {
    float position[3];
    float uv[2];
    float atlas_origin[2];
    float atlas_scale[2];
    std::uint8_t color[4];
    std::uint8_t emission;
    std::uint8_t material_flags;
    std::uint8_t light[2];
    float opaque_layer;
    float entity_tier;
    float glint_uv[2];
};
static_assert(offsetof(FrameEntityVertexV1Native, uv) == 12);
static_assert(offsetof(FrameEntityVertexV1Native, atlas_origin) == 20);
static_assert(offsetof(FrameEntityVertexV1Native, atlas_scale) == 28);
static_assert(offsetof(FrameEntityVertexV1Native, color) == 36);
static_assert(offsetof(FrameEntityVertexV1Native, emission) == 40);
static_assert(offsetof(FrameEntityVertexV1Native, light) == 42);
static_assert(offsetof(FrameEntityVertexV1Native, opaque_layer) == 44);
static_assert(offsetof(FrameEntityVertexV1Native, entity_tier) == 48);
static_assert(offsetof(FrameEntityVertexV1Native, glint_uv) == 52);
static_assert(sizeof(FrameEntityVertexV1Native) == 60);

enum class FrameEntityDecodeError : std::uint32_t {
    Ok = 0, InvalidArguments, InvalidPayload, NonFinite, ReservedLayerBits,
    MixedQuadMetadata, UnsupportedMaterialBatch, InvalidBeaconMetadata,
    InvalidDynamicLights, InvalidEndPortalMetadata, InvalidCrumblingMetadata,
    InvalidEnergySwirlMetadata, InvalidCelestialMetadata, InvalidHandMetadata,
    InvalidAtlasMetadata
};

// Per-frame, fixed-size dynamic-light decode. Prepare this once after binding
// FrameViewV1, then reuse it for every entity quad/material batch; its light
// cache is 256 bytes and avoids reparsing field 44 for every vertex or pass. A bound
// context is call-scoped and must never outlive its borrowed Frame descriptor.
struct FrameEntityDecodeContextV1 {
    std::array<std::array<float, 4>, 16> dynamic_lights{};
    std::size_t dynamic_light_count = 0u;
    std::uint64_t frame_id = 0u;
    std::uint32_t window_generation = 0u;
    const PavoGles2FrameV1* descriptor = nullptr;
    std::uint64_t validated_entity_field_mask = 0u;
    std::uint32_t failed_field_id = 0u;
    std::uint32_t atlas_width = 0u;
    std::uint32_t atlas_height = 0u;
    bool has_end_portal = false;
    bool has_crumbling = false;
    bool has_energy_swirl = false;
    bool dispatch_validated = false;
    bool bound_to_frame = false;
};

inline float frame_entity_read_f32_le(const std::uint8_t* bytes, std::size_t offset) noexcept {
    const std::uint32_t bits = read_u32_le(bytes, static_cast<std::uint32_t>(offset));
    float value = 0.0f;
    std::memcpy(&value, &bits, sizeof(value));
    return value;
}

inline float frame_entity_snorm8(std::int8_t value) noexcept {
    return static_cast<float>(value < -127 ? -127 : value) / 127.0f;
}

inline bool frame_entity_hand_overlay_supported(std::uint32_t layer) noexcept {
    const std::uint32_t overlay = layer & 0xffffu;
    const bool allowed = overlay == 0u || overlay == 1u || overlay == 7u || overlay == 8u ||
        (overlay >= 16u && overlay <= 31u) || overlay == 32u || overlay == 33u || overlay == 36u;
    return allowed && (layer & 0x01ff0000u) == 0u && (layer & 0xfe000000u) == 0u;
}

inline bool frame_entity_overlay_supported(std::uint32_t layer) noexcept {
    const std::uint32_t overlay = layer & 0xffffu;
    return overlay == 0u || overlay == 1u || overlay == 5u || overlay == 6u ||
        overlay == 7u || overlay == 8u || overlay == 9u || overlay == 10u ||
        overlay == 11u || overlay == 12u || overlay == 13u || overlay == 14u ||
        overlay == 15u || (overlay >= 16u && overlay <= 31u) || overlay == 32u ||
        overlay == 33u || overlay == 34u || overlay == 35u || overlay == 36u;
}

inline bool frame_entity_energy_axis_fits(std::uint16_t origin, std::uint16_t size,
                                           std::uint32_t dimension) noexcept {
    if (dimension == 0u) return false;
    // Match gles2_energy_swirl_contract::valid_sprite_rect exactly: unpack in
    // float, multiply by the float atlas extent, then round with lround.
    constexpr float scale = 1.0f / 65535.0f;
    const float origin_px = static_cast<float>(origin) * scale * static_cast<float>(dimension);
    const float size_px = static_cast<float>(size) * scale * static_cast<float>(dimension);
    if (!std::isfinite(origin_px) || !std::isfinite(size_px)) return false;
    const long rounded_origin = std::lround(origin_px);
    const long rounded_size = std::lround(size_px);
    return rounded_origin >= 0 && rounded_size >= 1 &&
        rounded_origin + rounded_size <= static_cast<long>(dimension);
}

inline bool frame_entity_all_zero_uv(const std::uint8_t* record) noexcept {
    return frame_entity_read_f32_le(record, 12u) == 0.0f &&
        frame_entity_read_f32_le(record, 16u) == 0.0f &&
        frame_entity_read_f32_le(record, 36u) == 0.0f &&
        frame_entity_read_f32_le(record, 40u) == 0.0f;
}

inline bool frame_entity_normalized_rect(const std::uint8_t* bytes,
                                         std::size_t offset) noexcept {
    const float u = frame_entity_read_f32_le(bytes, offset + 0u);
    const float v = frame_entity_read_f32_le(bytes, offset + 4u);
    const float width = frame_entity_read_f32_le(bytes, offset + 8u);
    const float height = frame_entity_read_f32_le(bytes, offset + 12u);
    if (!std::isfinite(u) || !std::isfinite(v) ||
        !std::isfinite(width) || !std::isfinite(height)) return false;
    if (u == 0.0f && v == 0.0f && width == 0.0f && height == 0.0f) return true;
    const float u_end = u + width;
    const float v_end = v + height;
    return std::isfinite(u_end) && std::isfinite(v_end) &&
        u >= 0.0f && v >= 0.0f && width > 0.0f && height > 0.0f &&
        u_end <= 1.00001f && v_end <= 1.00001f;
}

inline FrameEntityDecodeError validate_frame_entity_resources_v1(
    const FrameViewV1& view, FrameEntityDecodeContextV1* context,
    std::uint32_t atlas_width, std::uint32_t atlas_height,
    bool shared_atlas_ready, bool energy_swirl_supported) noexcept {
    if (!context || !context->bound_to_frame || context->descriptor != view.descriptor() ||
        context->frame_id != view.frame_id() ||
        context->window_generation != view.window_generation())
        return FrameEntityDecodeError::InvalidDynamicLights;
    const std::uint8_t* end_portal = nullptr;
    const std::uint8_t* crumbling = nullptr;
    std::uint32_t end_count = 0u, end_stride = 0u;
    std::uint32_t crumble_count = 0u, crumble_stride = 0u;
    if (!view.read_array_bytes(FrameFieldId::EndPortalSprites,
                               kExpectedValueTypes[61u], &end_portal, &end_count, &end_stride) ||
        end_count != 1u || end_stride != 32u || !end_portal) {
        context->failed_field_id = 61u;
        return FrameEntityDecodeError::InvalidAtlasMetadata;
    }
    if (!view.read_array_bytes(FrameFieldId::CrumblingSprite,
                               kExpectedValueTypes[62u], &crumbling, &crumble_count, &crumble_stride) ||
        crumble_count != 1u || crumble_stride != 16u || !crumbling) {
        context->failed_field_id = 62u;
        return FrameEntityDecodeError::InvalidAtlasMetadata;
    }

    for (std::size_t offset = 0u; offset < 32u; offset += 16u) {
        if (!frame_entity_normalized_rect(end_portal, offset)) {
            context->failed_field_id = 61u;
            return FrameEntityDecodeError::InvalidAtlasMetadata;
        }
    }
    if (!frame_entity_normalized_rect(crumbling, 0u)) {
        context->failed_field_id = 62u;
        return FrameEntityDecodeError::InvalidAtlasMetadata;
    }

    if (context->has_end_portal) {
        if (!shared_atlas_ready || atlas_width == 0u || atlas_height == 0u) {
            context->failed_field_id = 61u;
            return FrameEntityDecodeError::InvalidAtlasMetadata;
        }
        for (std::size_t offset = 0u; offset < 32u; offset += 16u) {
            const float width = frame_entity_read_f32_le(end_portal, offset + 8u);
            const float height = frame_entity_read_f32_le(end_portal, offset + 12u);
            if (!frame_entity_normalized_rect(end_portal, offset) ||
                width <= 0.0f || height <= 0.0f ||
                width * static_cast<float>(atlas_width) < 1.0f ||
                height * static_cast<float>(atlas_height) < 1.0f) {
                context->failed_field_id = 61u;
                return FrameEntityDecodeError::InvalidAtlasMetadata;
            }
        }
    }
    if (context->has_crumbling) {
        const float width = frame_entity_read_f32_le(crumbling, 8u);
        const float height = frame_entity_read_f32_le(crumbling, 12u);
        if (!frame_entity_normalized_rect(crumbling, 0u) || width <= 0.0f || height <= 0.0f) {
            context->failed_field_id = 62u;
            return FrameEntityDecodeError::InvalidAtlasMetadata;
        }
    }
    if (context->has_energy_swirl && !energy_swirl_supported) {
        context->failed_field_id = 39u;
        return FrameEntityDecodeError::UnsupportedMaterialBatch;
    }
    context->atlas_width = atlas_width;
    context->atlas_height = atlas_height;
    return FrameEntityDecodeError::Ok;
}

inline FrameEntityDecodeError validate_frame_entity_batch_v1(
    const FrameViewV1& view, FrameEntityDecodeContextV1* context,
    std::uint32_t entity_field_id, std::uint32_t atlas_width,
    std::uint32_t atlas_height) noexcept {
    if (!context || !context->bound_to_frame || context->descriptor != view.descriptor() ||
        context->frame_id != view.frame_id() ||
        context->window_generation != view.window_generation())
        return FrameEntityDecodeError::InvalidDynamicLights;
    const bool supported_field = entity_field_id == 39u || entity_field_id == 49u ||
        entity_field_id == 50u || entity_field_id == 52u || entity_field_id == 54u;
    if (!supported_field) return FrameEntityDecodeError::InvalidArguments;

    const auto field_id = static_cast<FrameFieldId>(entity_field_id);
    const std::uint8_t* payload = nullptr;
    std::uint32_t vertex_count = 0u, stride = 0u;
    if (!view.read_array_bytes(field_id, kExpectedValueTypes[entity_field_id],
                               &payload, &vertex_count, &stride) || stride != 44u ||
        (vertex_count & 3u) != 0u ||
        (vertex_count != 0u && !payload))
        return FrameEntityDecodeError::InvalidPayload;
    const std::uint64_t payload_bytes = static_cast<std::uint64_t>(vertex_count) * stride;
    if (payload_bytes > kMaxFieldBytes || payload_bytes > std::numeric_limits<std::size_t>::max())
        return FrameEntityDecodeError::InvalidPayload;

    const std::size_t quad_count = vertex_count / 4u;
    bool has_end_portal = false;
    bool has_crumbling = false;
    bool has_energy_swirl = false;
    for (std::size_t quad_index = 0; quad_index < quad_count; ++quad_index) {
        const std::uint8_t* first = payload + quad_index * 176u;
        const std::uint32_t layer = read_u32_le(first, 20u);
        const std::uint32_t overlay = layer & 0xffffu;
        if (entity_field_id == 39u) {
            has_end_portal = has_end_portal || overlay == 9u || overlay == 10u;
            has_crumbling = has_crumbling || overlay == 11u || overlay == 12u;
            has_energy_swirl = has_energy_swirl || overlay == 34u;
        }
        if ((layer & 0xfe000000u) != 0u)
            return FrameEntityDecodeError::ReservedLayerBits;
        if (entity_field_id == 39u && !frame_entity_overlay_supported(layer))
            return FrameEntityDecodeError::UnsupportedMaterialBatch;
        if (entity_field_id == 49u && overlay != 2u)
            return FrameEntityDecodeError::UnsupportedMaterialBatch;
        if (entity_field_id == 50u && (overlay != 2u || (layer & 0x01ff0000u) != 0u))
            return FrameEntityDecodeError::UnsupportedMaterialBatch;
        if (entity_field_id == 52u && (overlay != 2u || ((layer >> 16u) & 0xffu) > 4u ||
                                       (layer & 0x01000000u) != 0u))
            return FrameEntityDecodeError::InvalidCelestialMetadata;
        if (entity_field_id == 54u && !frame_entity_hand_overlay_supported(layer))
            return FrameEntityDecodeError::InvalidHandMetadata;

        const std::uint32_t first_color = read_u32_le(first, 24u);
        const std::uint32_t first_light = read_u32_le(first, 28u);
        std::int8_t first_normal[4]{};
        std::memcpy(first_normal, first + 32u, sizeof(first_normal));
        const bool culls_back = frame_entity_snorm8(first_normal[3]) > 0.0f &&
            frame_entity_snorm8(first_normal[3]) < 0.5f;
        for (std::size_t vertex = 0; vertex < 4u; ++vertex) {
            const std::uint8_t* record = first + vertex * 44u;
            const std::uint32_t vertex_layer = read_u32_le(record, 20u);
            const std::uint32_t color = read_u32_le(record, 24u);
            const std::uint32_t light = read_u32_le(record, 28u);
            std::int8_t normal[4]{};
            std::memcpy(normal, record + 32u, sizeof(normal));
            const bool vertex_culls_back = frame_entity_snorm8(normal[3]) > 0.0f &&
                frame_entity_snorm8(normal[3]) < 0.5f;
            if (vertex_layer != layer || vertex_culls_back != culls_back)
                return FrameEntityDecodeError::MixedQuadMetadata;

            const float u = frame_entity_read_f32_le(record, 12u);
            const float v = frame_entity_read_f32_le(record, 16u);
            const float gu = frame_entity_read_f32_le(record, 36u);
            const float gv = frame_entity_read_f32_le(record, 40u);
            if (!std::isfinite(u) || !std::isfinite(v) || !std::isfinite(gu) || !std::isfinite(gv))
                return FrameEntityDecodeError::NonFinite;

            if (entity_field_id == 52u) {
                if (light != 0u || normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0 ||
                    u < 0.0f || u > 1.0f || v < 0.0f || v > 1.0f)
                    return FrameEntityDecodeError::InvalidCelestialMetadata;
            }

            if (entity_field_id == 39u && overlay == 6u) {
                const std::uint32_t origin = first_light & 0xffffu;
                const std::uint32_t range = first_light >> 16u;
                if (range == 0u || static_cast<std::uint64_t>(origin) + range > 65536u ||
                    light != first_light || color != first_color ||
                    normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0)
                    return FrameEntityDecodeError::InvalidBeaconMetadata;
            }
            if (entity_field_id == 39u && (overlay == 9u || overlay == 10u)) {
                if ((layer & 0x01ff0000u) != 0u || color != 0u || light != 0u ||
                    normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0 ||
                    !frame_entity_all_zero_uv(record))
                    return FrameEntityDecodeError::InvalidEndPortalMetadata;
            }
            if (entity_field_id == 39u && (overlay == 11u || overlay == 12u)) {
                if ((layer & 0x01ff0000u) != 0u || color != 0xffffffffu || light != first_light ||
                    std::abs(u) > 2.0f || std::abs(v) > 2.0f)
                    return FrameEntityDecodeError::InvalidCrumblingMetadata;
            }
            if (entity_field_id == 39u && overlay == 34u) {
                const std::uint16_t origin_u = static_cast<std::uint16_t>(first_light & 0xffffu);
                const std::uint16_t origin_v = static_cast<std::uint16_t>(first_light >> 16u);
                const std::uint16_t size_u = static_cast<std::uint16_t>(first_color & 0xffffu);
                const std::uint16_t size_v = static_cast<std::uint16_t>(first_color >> 16u);
                if ((layer & 0x01ff0000u) != 0u || color != first_color || light != first_light ||
                    normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0 ||
                    std::abs(u) > 2.0f || std::abs(v) > 2.0f || gu != 0.0f || gv != 0.0f ||
                    !frame_entity_energy_axis_fits(origin_u, size_u, atlas_width) ||
                    !frame_entity_energy_axis_fits(origin_v, size_v, atlas_height))
                    return FrameEntityDecodeError::InvalidEnergySwirlMetadata;
            }
        }
    }
    if (entity_field_id == 39u) {
        context->has_end_portal = has_end_portal;
        context->has_crumbling = has_crumbling;
        context->has_energy_swirl = has_energy_swirl;
    }
    context->atlas_width = atlas_width;
    context->atlas_height = atlas_height;
    context->validated_entity_field_mask |= (std::uint64_t{1} << entity_field_id);
    return FrameEntityDecodeError::Ok;
}

inline FrameEntityDecodeError validate_frame_glowing_field_v1(
    const FrameViewV1& view, FrameEntityDecodeContextV1* context) noexcept {
    if (!context || !context->bound_to_frame || context->descriptor != view.descriptor() ||
        context->frame_id != view.frame_id() || context->window_generation != view.window_generation())
        return FrameEntityDecodeError::InvalidDynamicLights;
    const auto field_id = static_cast<FrameFieldId>(40u);
    const std::uint8_t* payload = nullptr;
    std::uint32_t vertex_count = 0u, stride = 0u;
    if (!view.read_array_bytes(field_id, kExpectedValueTypes[40u], &payload, &vertex_count, &stride) ||
        stride != 44u || (vertex_count & 3u) != 0u || vertex_count > 65536u ||
        (vertex_count != 0u && !payload))
        return FrameEntityDecodeError::InvalidPayload;
    for (std::size_t quad = 0; quad < vertex_count / 4u; ++quad) {
        const std::uint8_t* first = payload + quad * 176u;
        const std::uint32_t layer = read_u32_le(first, 20u);
        if ((layer & 0xfe000000u) != 0u) return FrameEntityDecodeError::ReservedLayerBits;
        const std::int8_t first_cull = static_cast<std::int8_t>(first[35]);
        const bool culls_back = frame_entity_snorm8(first_cull) > 0.0f && frame_entity_snorm8(first_cull) < 0.5f;
        for (std::size_t vertex = 1; vertex < 4u; ++vertex) {
            const std::uint8_t* record = first + vertex * 44u;
            std::int8_t normal_w = static_cast<std::int8_t>(record[35]);
            const bool vertex_culls_back = frame_entity_snorm8(normal_w) > 0.0f &&
                frame_entity_snorm8(normal_w) < 0.5f;
            if (read_u32_le(record, 20u) != layer || vertex_culls_back != culls_back)
                return FrameEntityDecodeError::MixedQuadMetadata;
        }
    }
    context->validated_entity_field_mask |= (std::uint64_t{1} << 40u);
    return FrameEntityDecodeError::Ok;
}

inline FrameEntityDecodeError validate_frame_entity_spans_empty_v1(const FrameViewV1& view) noexcept {
    const auto field_id = static_cast<FrameFieldId>(41u);
    const std::uint8_t* payload = nullptr;
    std::uint32_t count = 0u, stride = 0u;
    if (!view.read_array_bytes(field_id, kExpectedValueTypes[41u], &payload, &count, &stride) ||
        stride != 28u || (count != 0u && !payload))
        return FrameEntityDecodeError::InvalidPayload;
    return count == 0u ? FrameEntityDecodeError::Ok : FrameEntityDecodeError::UnsupportedMaterialBatch;
}

inline FrameEntityDecodeError validate_frame_entity_dispatch_v1(
    const FrameViewV1& view, FrameEntityDecodeContextV1* context,
    std::uint32_t atlas_width, std::uint32_t atlas_height,
    bool shared_atlas_ready = false, bool energy_swirl_supported = false) noexcept {
    if (!context) return FrameEntityDecodeError::InvalidArguments;
    if (!context->bound_to_frame || context->descriptor != view.descriptor() ||
        context->frame_id != view.frame_id() ||
        context->window_generation != view.window_generation())
        return FrameEntityDecodeError::InvalidDynamicLights;
    context->validated_entity_field_mask = 0u;
    context->failed_field_id = 0u;
    context->has_end_portal = false;
    context->has_crumbling = false;
    context->has_energy_swirl = false;
    context->dispatch_validated = false;
    const auto spans = validate_frame_entity_spans_empty_v1(view);
    if (spans != FrameEntityDecodeError::Ok) {
        context->failed_field_id = 41u;
        return spans;
    }
    constexpr std::uint32_t kVanillaEntityFields[] = {39u, 49u, 50u, 52u, 54u};
    for (const std::uint32_t field_id : kVanillaEntityFields) {
        context->failed_field_id = field_id;
        const auto result = validate_frame_entity_batch_v1(
            view, context, field_id, atlas_width, atlas_height);
        if (result != FrameEntityDecodeError::Ok) {
            context->validated_entity_field_mask = 0u;
            return result;
        }
    }
    context->failed_field_id = 0u;
    const auto resources = validate_frame_entity_resources_v1(
        view, context, atlas_width, atlas_height, shared_atlas_ready, energy_swirl_supported);
    if (resources != FrameEntityDecodeError::Ok) {
        context->validated_entity_field_mask = 0u;
        return resources;
    }
    context->failed_field_id = 40u;
    const auto glowing = validate_frame_glowing_field_v1(view, context);
    if (glowing != FrameEntityDecodeError::Ok) {
        context->validated_entity_field_mask = 0u;
        return glowing;
    }
    // Shadow-only field 51 is validated by FrameView but remains inert,
    // matching the vanilla renderer's current pass behavior.
    context->failed_field_id = 0u;
    context->dispatch_validated = true;
    return FrameEntityDecodeError::Ok;
}

inline FrameEntityDecodeError prepare_frame_entity_decode_context_v1(
    const std::uint8_t* dynamic_light_bytes, std::size_t dynamic_light_payload_bytes,
    std::size_t dynamic_light_count, FrameEntityDecodeContextV1* output) noexcept {
    if (output) *output = {};
    if (!output || (dynamic_light_count && !dynamic_light_bytes) ||
        dynamic_light_count > 16u || dynamic_light_payload_bytes != dynamic_light_count * 16u)
        return FrameEntityDecodeError::InvalidDynamicLights;
    for (std::size_t light = 0; light < dynamic_light_count; ++light) {
        const std::size_t offset = light * 16u;
        const std::array<float, 4> record{{
            frame_entity_read_f32_le(dynamic_light_bytes, offset + 0u),
            frame_entity_read_f32_le(dynamic_light_bytes, offset + 4u),
            frame_entity_read_f32_le(dynamic_light_bytes, offset + 8u),
            frame_entity_read_f32_le(dynamic_light_bytes, offset + 12u),
        }};
        if (!std::isfinite(record[0]) || !std::isfinite(record[1]) ||
            !std::isfinite(record[2]) || !std::isfinite(record[3]) ||
            record[3] < 1.0f || record[3] > 15.0f || std::floor(record[3]) != record[3])
            return FrameEntityDecodeError::InvalidDynamicLights;
        output->dynamic_lights[light] = record;
    }
    output->dynamic_light_count = dynamic_light_count;
    return FrameEntityDecodeError::Ok;
}

inline FrameEntityDecodeError prepare_frame_entity_decode_context_v1(
    const FrameViewV1& view, FrameEntityDecodeContextV1* output) noexcept {
    if (output) *output = {};
    if (!output) return FrameEntityDecodeError::InvalidArguments;
    const auto light_id = static_cast<FrameFieldId>(44u);
    const std::uint8_t* light_bytes = nullptr;
    std::uint32_t light_count = 0u, light_stride = 0u;
    if (!view.read_array_bytes(light_id, kExpectedValueTypes[44u],
                               &light_bytes, &light_count, &light_stride) ||
        light_stride != 16u || light_count > 16u)
        return FrameEntityDecodeError::InvalidDynamicLights;
    const std::uint64_t light_bytes_count = static_cast<std::uint64_t>(light_count) * light_stride;
    if (light_bytes_count > kMaxFieldBytes ||
        light_bytes_count > std::numeric_limits<std::size_t>::max())
        return FrameEntityDecodeError::InvalidDynamicLights;
    const auto result = prepare_frame_entity_decode_context_v1(
        light_bytes, static_cast<std::size_t>(light_bytes_count), light_count, output);
    if (result == FrameEntityDecodeError::Ok) {
        output->frame_id = view.frame_id();
        output->window_generation = view.window_generation();
        output->descriptor = view.descriptor();
        output->bound_to_frame = true;
    }
    return result;
}

// Decode exactly one quad from a borrowed 44-byte-per-vertex Frame field.
// `output` receives Horizon's [0,1,2,2,3,0] triangle order. The caller can
// immediately draw this one batch using the existing retained native VBO;
// no Vec containing all Frame.entities is allocated or copied.
inline FrameEntityDecodeError decode_frame_entity_quad_v1(
    const std::uint8_t* payload, std::size_t payload_bytes,
    std::size_t quad_index, const FrameEntityDecodeContextV1& context,
    const std::uint16_t* overlay_filter,
    std::size_t overlay_filter_count,
    std::array<FrameEntityVertexV1Native, 6>* output,
    bool* included) noexcept {
    if (output) *output = {};
    if (included) *included = false;
    if (!output || !included || (payload_bytes && !payload) ||
        (overlay_filter_count && !overlay_filter) || context.dynamic_light_count > 16u ||
        payload_bytes % 176u != 0u || quad_index >= payload_bytes / 176u)
        return FrameEntityDecodeError::InvalidArguments;

    for (std::size_t light = 0; light < context.dynamic_light_count; ++light) {
        const auto& record = context.dynamic_lights[light];
        if (!std::isfinite(record[0]) || !std::isfinite(record[1]) ||
            !std::isfinite(record[2]) || !std::isfinite(record[3]) ||
            record[3] < 1.0f || record[3] > 15.0f || std::floor(record[3]) != record[3])
            return FrameEntityDecodeError::InvalidDynamicLights;
    }

    constexpr std::size_t kSourceStride = 44u;
    constexpr std::size_t kTriangleOrder[6] = {0u, 1u, 2u, 2u, 3u, 0u};
    const std::size_t base = quad_index * 4u * kSourceStride;
    std::array<FrameEntityVertexV1Native, 4> quad{};
    std::uint32_t quad_layer = 0u;
    std::uint32_t quad_light = 0u;
    std::uint32_t quad_color = 0u;
    bool quad_culls_back = false;

    for (std::size_t vertex_index = 0; vertex_index < 4u; ++vertex_index) {
        const std::uint8_t* record = payload + base + vertex_index * kSourceStride;
        float position[3] = {
            frame_entity_read_f32_le(record, 0u),
            frame_entity_read_f32_le(record, 4u),
            frame_entity_read_f32_le(record, 8u)};
        float uv[2] = {
            frame_entity_read_f32_le(record, 12u),
            frame_entity_read_f32_le(record, 16u)};
        float glint_uv[2] = {
            frame_entity_read_f32_le(record, 36u),
            frame_entity_read_f32_le(record, 40u)};
        if (!std::isfinite(position[0]) || !std::isfinite(position[1]) ||
            !std::isfinite(position[2]) || !std::isfinite(uv[0]) ||
            !std::isfinite(uv[1]) || !std::isfinite(glint_uv[0]) ||
            !std::isfinite(glint_uv[1]))
            return FrameEntityDecodeError::NonFinite;

        const std::uint32_t layer = read_u32_le(record, 20u);
        const std::uint32_t color = read_u32_le(record, 24u);
        const std::uint32_t packed_light = read_u32_le(record, 28u);
        std::int8_t normal[4]{};
        std::memcpy(normal, record + 32u, sizeof(normal));
        if ((layer & 0xfe000000u) != 0u)
            return FrameEntityDecodeError::ReservedLayerBits;
        const float cull_value = frame_entity_snorm8(normal[3]);
        const bool culls_back = cull_value > 0.0f && cull_value < 0.5f;
        if (vertex_index == 0u) {
            quad_layer = layer;
            quad_light = packed_light;
            quad_color = color;
            quad_culls_back = culls_back;
        } else if (layer != quad_layer || culls_back != quad_culls_back) {
            return FrameEntityDecodeError::MixedQuadMetadata;
        }

        const std::uint32_t overlay = layer & 0xffffu;
        const bool beacon = overlay == 6u;
        // End Portal uses the vanilla default material batch, but its shader
        // contract requires both packed and dynamic block light to stay zero.
        const bool end_portal = overlay == 9u || overlay == 10u;
        const bool crumbling = overlay == 11u || overlay == 12u;
        const bool energy_swirl = overlay == 34u;
        const bool packed_uv_metadata = beacon || end_portal || crumbling || energy_swirl;
        if (beacon && (normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0 ||
                       color != quad_color || packed_light != quad_light))
            return FrameEntityDecodeError::InvalidBeaconMetadata;
        if (crumbling && color != 0xffffffffu)
            return FrameEntityDecodeError::UnsupportedMaterialBatch;
        if (energy_swirl && (normal[0] != 0 || normal[1] != 0 || normal[2] != 0 || normal[3] != 0 ||
                             color != quad_color || packed_light != quad_light))
            return FrameEntityDecodeError::MixedQuadMetadata;
        if (vertex_index == 0u && overlay_filter_count == 0u &&
            (crumbling || energy_swirl))
            return FrameEntityDecodeError::UnsupportedMaterialBatch;

        const std::uint32_t beacon_origin = packed_light & 0xffffu;
        const std::uint32_t beacon_range = packed_light >> 16u;
        if (beacon && (beacon_range == 0u ||
                       static_cast<std::uint64_t>(beacon_origin) + beacon_range > 65536u))
            return FrameEntityDecodeError::InvalidBeaconMetadata;

        float dynamic_block_light = 0.0f;
        if (!packed_uv_metadata) {
            for (std::size_t light = 0; light < context.dynamic_light_count; ++light) {
                const auto& light_record = context.dynamic_lights[light];
                const float dx = position[0] - light_record[0];
                const float dy = position[1] - light_record[1];
                const float dz = position[2] - light_record[2];
                const float level = light_record[3] - std::sqrt(dx * dx + dy * dy + dz * dz);
                dynamic_block_light = std::max(dynamic_block_light, level);
            }
        }
        const float block_light = packed_uv_metadata ? 0.0f :
            std::max(static_cast<float>((packed_light >> 8u) & 0xffu),
                     std::clamp(dynamic_block_light, 0.0f, 15.0f) * 16.0f);
        const auto rounded_block = static_cast<std::uint8_t>(std::floor(block_light + 0.5f));
        FrameEntityVertexV1Native native{};
        std::copy(position, position + 3, native.position);
        std::copy(uv, uv + 2, native.uv);
        native.atlas_origin[0] = packed_uv_metadata ? 0.0f : frame_entity_snorm8(normal[0]);
        native.atlas_origin[1] = packed_uv_metadata ? 0.0f : frame_entity_snorm8(normal[1]);
        native.atlas_scale[0] = packed_uv_metadata ? 0.0f : frame_entity_snorm8(normal[2]);
        native.atlas_scale[1] = packed_uv_metadata ? 0.0f : frame_entity_snorm8(normal[3]);
        native.color[0] = static_cast<std::uint8_t>(color & 0xffu);
        native.color[1] = static_cast<std::uint8_t>((color >> 8u) & 0xffu);
        native.color[2] = static_cast<std::uint8_t>((color >> 16u) & 0xffu);
        native.color[3] = static_cast<std::uint8_t>((color >> 24u) & 0xffu);
        native.emission = 0u;
        native.material_flags = static_cast<std::uint8_t>(layer & 0xffu);
        native.light[0] = packed_uv_metadata ? 0u : static_cast<std::uint8_t>(packed_light & 0xffu);
        native.light[1] = packed_uv_metadata ? 0u : rounded_block;
        native.opaque_layer = static_cast<float>(overlay);
        native.entity_tier = static_cast<float>((layer >> 16u) & 0xffu);
        if (packed_uv_metadata) {
            native.glint_uv[0] = static_cast<float>(packed_light & 0xffffu) / 65535.0f;
            native.glint_uv[1] = static_cast<float>(packed_light >> 16u) / 65535.0f;
        } else {
            std::copy(glint_uv, glint_uv + 2, native.glint_uv);
        }
        quad[vertex_index] = native;
    }

    bool selected = overlay_filter_count == 0u;
    const auto overlay = static_cast<std::uint16_t>(quad_layer & 0xffffu);
    for (std::size_t index = 0; index < overlay_filter_count; ++index)
        selected = selected || overlay_filter[index] == overlay;
    if (!selected) return FrameEntityDecodeError::Ok;
    for (std::size_t index = 0; index < 6u; ++index)
        (*output)[index] = quad[kTriangleOrder[index]];
    *included = true;
    return FrameEntityDecodeError::Ok;
}

// FrameView overload: obtain an entity payload directly from the validated
// descriptor while reusing a dynamic-light context prepared once for this
// exact frame ID/generation. These are byte views, never typed aliases of
// Rust-owned storage; all scalar reads above use memcpy-based little-endian
// loads. Only the five vanilla entity material families use this 44-byte
// vertex contract. Outline/shadow-only records have their own consumers.
inline FrameEntityDecodeError decode_frame_entity_quad_v1(
    const FrameViewV1& view, const FrameEntityDecodeContextV1& context,
    std::uint32_t entity_field_id,
    std::size_t quad_index, const std::uint16_t* overlay_filter,
    std::size_t overlay_filter_count,
    std::array<FrameEntityVertexV1Native, 6>* output,
    bool* included) noexcept {
    if (output) *output = {};
    if (included) *included = false;
    if (!output || !included) return FrameEntityDecodeError::InvalidArguments;
    if (!context.bound_to_frame || context.descriptor != view.descriptor() ||
        context.frame_id != view.frame_id() ||
        context.window_generation != view.window_generation())
        return FrameEntityDecodeError::InvalidDynamicLights;
    const bool supported_field = entity_field_id == 39u || entity_field_id == 49u ||
        entity_field_id == 50u || entity_field_id == 52u || entity_field_id == 54u;
    if (!supported_field) return FrameEntityDecodeError::InvalidArguments;
    if (!context.dispatch_validated)
        return FrameEntityDecodeError::InvalidPayload;
    if ((context.validated_entity_field_mask & (std::uint64_t{1} << entity_field_id)) == 0u)
        return FrameEntityDecodeError::InvalidPayload;

    const auto entity_id = static_cast<FrameFieldId>(entity_field_id);
    const std::uint8_t* entity_bytes = nullptr;
    std::uint32_t entity_count = 0u, entity_stride = 0u;
    if (!view.read_array_bytes(entity_id, kExpectedValueTypes[entity_field_id],
                               &entity_bytes, &entity_count, &entity_stride) ||
        entity_stride != 44u || (entity_count & 3u) != 0u)
        return FrameEntityDecodeError::InvalidPayload;
    const std::uint64_t entity_bytes_count = static_cast<std::uint64_t>(entity_count) * entity_stride;
    if (entity_bytes_count > kMaxFieldBytes ||
        entity_bytes_count > std::numeric_limits<std::size_t>::max())
        return FrameEntityDecodeError::InvalidPayload;
    // The filter describes subsets of the combined default entity field 39.
    // Fields 49/50/52/54 are already pass-separated by the Frame ABI and must
    // not inherit field 39's overlay filter.
    const std::uint16_t* effective_filter = entity_field_id == 39u ? overlay_filter : nullptr;
    const std::size_t effective_filter_count = entity_field_id == 39u ? overlay_filter_count : 0u;
    return decode_frame_entity_quad_v1(
        entity_bytes, static_cast<std::size_t>(entity_bytes_count), quad_index, context,
        effective_filter, effective_filter_count, output, included);
}

#if defined(__arm__) && UINTPTR_MAX == UINT32_MAX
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
#elif defined(__i386__) && UINTPTR_MAX == UINT32_MAX
// The Android x86 emulator uses the i386 ABI: pointers and uint64_t members
// have 4-byte natural alignment even though the top-level descriptor is
// explicitly alignas(8). Keep this layout checked independently from ARMv7.
static_assert(sizeof(PavoSliceV1) == 20, "x86 PavoSliceV1 size");
static_assert(alignof(PavoSliceV1) == 4, "x86 PavoSliceV1 alignment");
static_assert(offsetof(PavoSliceV1, data) == 0, "x86 slice data offset");
static_assert(offsetof(PavoSliceV1, element_count) == 4, "x86 slice count offset");
static_assert(offsetof(PavoSliceV1, element_stride) == 8, "x86 slice stride offset");
static_assert(offsetof(PavoSliceV1, element_type) == 12, "x86 slice type offset");
static_assert(offsetof(PavoSliceV1, payload_bytes) == 16, "x86 slice byte length offset");
static_assert(sizeof(PavoFrameFieldV1) == 28, "x86 PavoFrameFieldV1 size");
static_assert(alignof(PavoFrameFieldV1) == 4, "x86 PavoFrameFieldV1 alignment");
static_assert(offsetof(PavoFrameFieldV1, field_id) == 0, "x86 field ID offset");
static_assert(offsetof(PavoFrameFieldV1, value_type) == 4, "x86 value type offset");
static_assert(offsetof(PavoFrameFieldV1, payload) == 8, "x86 field payload offset");
static_assert(sizeof(PavoGles2FrameV1) == 40, "x86 PavoGles2FrameV1 size");
static_assert(alignof(PavoGles2FrameV1) == 8, "x86 PavoGles2FrameV1 alignment");
static_assert(offsetof(PavoGles2FrameV1, struct_size) == 0, "x86 struct size offset");
static_assert(offsetof(PavoGles2FrameV1, abi_version) == 4, "x86 ABI version offset");
static_assert(offsetof(PavoGles2FrameV1, window_generation) == 8, "x86 generation offset");
static_assert(offsetof(PavoGles2FrameV1, frame_id) == 12, "x86 frame_id offset");
static_assert(offsetof(PavoGles2FrameV1, drawable_width) == 20, "x86 width offset");
static_assert(offsetof(PavoGles2FrameV1, drawable_height) == 24, "x86 height offset");
static_assert(offsetof(PavoGles2FrameV1, field_count) == 28, "x86 field count offset");
static_assert(offsetof(PavoGles2FrameV1, frame_flags) == 32, "x86 frame flags offset");
static_assert(offsetof(PavoGles2FrameV1, fields) == 36, "x86 fields offset");
#endif

} // namespace pavo::gles2::abi_v1
