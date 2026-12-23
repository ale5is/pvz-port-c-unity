#pragma once

#include <GLES2/gl2.h>
#include "gles2_mesh_bounds.h"
#include "gles2_lod_fade.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <set>
#include <thread>
#include <utility>
#include <vector>

namespace pavo {

// 1 GiB Android profile: includes the per-sprite 1px filtering gutters.
constexpr std::size_t kMaxPackedTerrainAtlasBytes = 2u * 1024u * 1024u;
constexpr std::size_t kMaxColoredLights = 16;
constexpr std::size_t kMaxDynamicLights = 16;
constexpr std::size_t kMaxEmissiveLayers = 32;
using Gles2DynamicLightVec4 = std::array<float, 4>;
using Gles2DynamicLightArray = std::array<Gles2DynamicLightVec4, kMaxDynamicLights>;
enum class Gles2DynamicLightDecodeError : std::uint8_t {
    None, TooMany, MissingRecords, NonFinite, InvalidLevel,
};

// Frame v1 field 44 is camera-relative xyz plus an integer block-light level.
// Decode into a temporary fixed array and commit only after every record passes.
inline Gles2DynamicLightDecodeError decode_gles2_dynamic_light_records(
    const float* records, std::size_t count, Gles2DynamicLightArray& output) noexcept {
    if (count > kMaxDynamicLights) return Gles2DynamicLightDecodeError::TooMany;
    if (count != 0 && !records) return Gles2DynamicLightDecodeError::MissingRecords;
    Gles2DynamicLightArray next{};
    for (std::size_t index = 0; index < count; ++index) {
        const float* record = records + index * 4;
        for (std::size_t component = 0; component < 4; ++component) {
            if (!std::isfinite(record[component]))
                return Gles2DynamicLightDecodeError::NonFinite;
        }
        if (record[3] < 1.0f || record[3] > 15.0f || std::floor(record[3]) != record[3])
            return Gles2DynamicLightDecodeError::InvalidLevel;
        next[index] = {record[0], record[1], record[2], record[3]};
    }
    output = next;
    return Gles2DynamicLightDecodeError::None;
}

inline float gles2_dynamic_block_light_level_at(
    const std::array<float, 3>& position,
    const Gles2DynamicLightArray& lights, std::size_t count) noexcept {
    float level = 0.0f;
    count = std::min(count, kMaxDynamicLights);
    for (std::size_t index = 0; index < count; ++index) {
        const float dx = position[0] - lights[index][0];
        const float dy = position[1] - lights[index][1];
        const float dz = position[2] - lights[index][2];
        const float distance = std::sqrt(dx * dx + dy * dy + dz * dz);
        level = std::max(level, lights[index][3] - distance);
    }
    return level * 16.0f;
}

// GLES2 guarantees at least 128 vertex-uniform vectors. The terrain vertex
// stage uses 10 core + 32 colored-light + 16 dynamic-light + 32 emissive-table
// + 3 count vectors. Keep this arithmetic adjacent to the fixed array limits.
constexpr std::size_t kGles2TerrainVertexUniformVectors =
    10u + (2u * kMaxColoredLights) + kMaxDynamicLights + kMaxEmissiveLayers + 3u;
constexpr std::size_t kGles2MinimumVertexUniformVectors = 128u;
static_assert(kGles2TerrainVertexUniformVectors == 93u,
              "GLES2 terrain vertex-uniform accounting changed");
static_assert(kGles2TerrainVertexUniformVectors <= kGles2MinimumVertexUniformVectors,
              "GLES2 terrain shader exceeds the GLES2 minimum uniform budget");
enum class Gles2ColoredLightDecodeError : std::uint8_t {
    None, TooMany, MissingRecords, NonFinite, OutOfRange,
};
using Gles2ColoredLightVec4 = std::array<float, 4>;
using Gles2ColoredLightArray = std::array<Gles2ColoredLightVec4, kMaxColoredLights>;
using Gles2EmissiveLayerArray = std::array<std::array<float, 2>, kMaxEmissiveLayers>;
enum class Gles2EmissiveLayerDecodeError : std::uint8_t {
    None, TooMany, MissingRecords, AtlasRange, ReservedWords, LayerRange, Unsorted,
};

// Frame v1 field 46 records are [base_layer, overlay_layer, 0, 0]. Convert
// into fixed shader storage and commit only after every record passes.
inline Gles2EmissiveLayerDecodeError decode_gles2_emissive_layer_records(
    const std::uint32_t* records, std::size_t count, std::size_t atlas_layer_count,
    Gles2EmissiveLayerArray& output) noexcept {
    if (count > kMaxEmissiveLayers) return Gles2EmissiveLayerDecodeError::TooMany;
    if (count != 0 && !records) return Gles2EmissiveLayerDecodeError::MissingRecords;
    if (count != 0 && (atlas_layer_count == 0 || atlas_layer_count > 0x8000u))
        return Gles2EmissiveLayerDecodeError::AtlasRange;
    Gles2EmissiveLayerArray next{};
    std::uint32_t previous_base = 0;
    for (std::size_t index = 0; index < count; ++index) {
        const std::uint32_t* record = records + index * 4;
        if (record[2] != 0 || record[3] != 0)
            return Gles2EmissiveLayerDecodeError::ReservedWords;
        if (record[0] > 0x7fffu || record[1] > 0x7fffu ||
            record[0] >= atlas_layer_count || record[1] >= atlas_layer_count)
            return Gles2EmissiveLayerDecodeError::LayerRange;
        if (index != 0 && record[0] <= previous_base)
            return Gles2EmissiveLayerDecodeError::Unsorted;
        previous_base = record[0];
        next[index] = {static_cast<float>(record[0]), static_cast<float>(record[1])};
    }
    output = next;
    return Gles2EmissiveLayerDecodeError::None;
}

inline bool gles2_emissive_layers_changed(
    std::size_t current_count, const Gles2EmissiveLayerArray& current,
    std::size_t next_count, const Gles2EmissiveLayerArray& next) noexcept {
    return current_count != next_count || current != next;
}

inline bool gles2_emissive_layers_highp_supported(
    std::size_t count, int atlas_width, int atlas_height,
    bool fragment_highp_available) noexcept {
    return count == 0 || fragment_highp_available ||
        (atlas_width > 0 && atlas_height > 0 && atlas_width <= 512 && atlas_height <= 512);
}

// Pure fixed-capacity validator shared by the GL setter and host tests. Output
// is committed only after every record passes, so invalid input cannot partially
// replace the previous frame's light set.
inline Gles2ColoredLightDecodeError decode_gles2_colored_light_records(
    const float* records, std::size_t count,
    Gles2ColoredLightArray& positions, Gles2ColoredLightArray& colors) noexcept {
    if (count > kMaxColoredLights) return Gles2ColoredLightDecodeError::TooMany;
    if (count != 0 && !records) return Gles2ColoredLightDecodeError::MissingRecords;
    Gles2ColoredLightArray next_positions{};
    Gles2ColoredLightArray next_colors{};
    for (std::size_t index = 0; index < count; ++index) {
        const float* record = records + index * 8;
        for (std::size_t component = 0; component < 8; ++component) {
            if (!std::isfinite(record[component]))
                return Gles2ColoredLightDecodeError::NonFinite;
        }
        if (record[3] < 0.25f || record[3] > 16.0f ||
            record[4] < 0.0f || record[4] > 1.0f ||
            record[5] < 0.0f || record[5] > 1.0f ||
            record[6] < 0.0f || record[6] > 1.0f ||
            record[7] < 0.0f || record[7] > 1.0f)
            return Gles2ColoredLightDecodeError::OutOfRange;
        next_positions[index] = {record[0], record[1], record[2], record[3]};
        next_colors[index] = {record[4], record[5], record[6], record[7]};
    }
    positions = next_positions;
    colors = next_colors;
    return Gles2ColoredLightDecodeError::None;
}
constexpr bool packed_terrain_atlas_bytes_within_budget(std::size_t bytes) {
    return bytes <= kMaxPackedTerrainAtlasBytes;
}
static_assert(packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes - 1));
static_assert(packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes));
static_assert(!packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes + 1));

struct Gles2TerrainVertex {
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

static_assert(offsetof(Gles2TerrainVertex, position) == 0);
static_assert(offsetof(Gles2TerrainVertex, uv) == 12);
static_assert(offsetof(Gles2TerrainVertex, atlas_origin) == 20);
static_assert(offsetof(Gles2TerrainVertex, atlas_scale) == 28);
static_assert(offsetof(Gles2TerrainVertex, color) == 36);
static_assert(offsetof(Gles2TerrainVertex, emission) == 40);
static_assert(offsetof(Gles2TerrainVertex, material_flags) == 41);
static_assert(offsetof(Gles2TerrainVertex, light) == 42);
static_assert(offsetof(Gles2TerrainVertex, opaque_layer) == 44);
static_assert(offsetof(Gles2TerrainVertex, entity_tier) == 48);
static_assert(offsetof(Gles2TerrainVertex, glint_uv) == 52);
static_assert(sizeof(Gles2TerrainVertex) == 60);

// Section and LOD VBOs share one 32 MiB resident budget. Replacing a mesh
// allocates its new VBOs before deleting the old ones, so cap the transient
// old+new allocation separately at 48 MiB.
constexpr std::size_t kMaximumResidentTerrainVboBytes = 32u * 1024u * 1024u;
constexpr std::size_t kMaximumTerrainVboReplacementPeakBytes = 48u * 1024u * 1024u;
constexpr bool terrain_vbo_replacement_peak_within_budget(
    std::size_t used_bytes, std::size_t new_bytes) {
    return used_bytes <= kMaximumTerrainVboReplacementPeakBytes &&
        new_bytes <= kMaximumTerrainVboReplacementPeakBytes - used_bytes;
}
static_assert(terrain_vbo_replacement_peak_within_budget(
    kMaximumTerrainVboReplacementPeakBytes - 1, 1));
static_assert(terrain_vbo_replacement_peak_within_budget(
    kMaximumTerrainVboReplacementPeakBytes, 0));
static_assert(!terrain_vbo_replacement_peak_within_budget(
    kMaximumTerrainVboReplacementPeakBytes, 1));

// Every GL-facing method, including destruction/release, must run on the
// thread that owns the current EGL context. Destroy this object before EGL teardown.
class Gles2TerrainRenderer {
public:
    Gles2TerrainRenderer() = default;
    ~Gles2TerrainRenderer();
    Gles2TerrainRenderer(const Gles2TerrainRenderer&) = delete;
    Gles2TerrainRenderer& operator=(const Gles2TerrainRenderer&) = delete;

    bool initialize(const std::uint8_t* atlas_rgba, int atlas_width, int atlas_height,
                    const std::uint8_t* lightmap_rgba, int lightmap_width, int lightmap_height,
                    int sprite_size);
    bool upload_solid(const Gles2TerrainVertex* vertices, std::size_t count);
    bool upload_translucent(const Gles2TerrainVertex* vertices, std::size_t count);
    bool update_atlas_layer(std::uint32_t layer, const std::uint8_t* rgba,
                            std::size_t byte_count);
    bool update_lightmap(const std::uint8_t* rgba, std::size_t byte_count);
    bool prepare_crumbling_atlas(GLuint entity_atlas_texture, int entity_atlas_width,
                                 int entity_atlas_height, int sprite_width, int sprite_height,
                                 const Gles2TerrainVertex* vertices, std::size_t vertex_count);
    bool upload_section(const std::int32_t key[3],
                        const Gles2TerrainVertex* opaque, std::size_t opaque_count,
                        const Gles2TerrainVertex* cutout, std::size_t cutout_count,
                        const Gles2TerrainVertex* translucent, std::size_t translucent_count,
                        const std::uint32_t* opaque_first_count_pairs,
                        std::size_t opaque_range_count,
                        const std::uint32_t* cutout_first_count_pairs,
                        std::size_t cutout_range_count,
                        bool partitioned, bool use_solid_ranges);
    // Compatibility path for the standalone native demo, whose input is one
    // ordered solid batch and has no opaque/cutout side-range metadata.
    bool upload_section(const std::int32_t key[3],
                        const Gles2TerrainVertex* solid, std::size_t solid_count,
                        const Gles2TerrainVertex* translucent, std::size_t translucent_count,
                        const std::uint32_t* first_count_pairs = nullptr,
                        std::size_t range_count = 0, bool use_solid_ranges = false) {
        return upload_section(key, solid, solid_count, nullptr, 0,
                              translucent, translucent_count,
                              first_count_pairs, range_count, nullptr, 0,
                              false, use_solid_ranges);
    }
    bool upload_lod(const std::int32_t key[3],
                    const Gles2TerrainVertex* opaque, std::size_t opaque_count,
                    const Gles2TerrainVertex* cutout, std::size_t cutout_count,
                    const Gles2TerrainVertex* translucent, std::size_t translucent_count);
    // Starts a Horizon-length fade-out; clear_lods() remains an immediate teardown.
    void remove_lod(const std::int32_t key[3]);
    void clear_lods();
    std::size_t lod_count() const { return lods_.size(); }
    bool set_section_solid_ranges(const std::int32_t key[3],
                                  const std::uint32_t* first_count_pairs,
                                  std::size_t range_count);
    void remove_section(const std::int32_t key[3]);
    void remove_column(std::int32_t section_x, std::int32_t section_z);
    bool set_lod_cutout(const std::int32_t* columns, std::size_t count);
    bool set_section_lod_retiring(const std::int32_t key[3], bool retiring);
    void clear_sections();
    std::size_t section_count() const { return sections_.size(); }
    void draw_sections(const float* mvp, const double camera_position[3],
                       const float fog_color[4], const float fog_range[4],
                       float max_section_distance, std::uint64_t chunk_fade_ms,
                       std::int32_t world_min_y,
                       const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,
                       bool apply_visibility,
                       bool draw_solid, bool draw_translucent);
    // Copy bounded Frame v1 field-44/45 records. The caller's frame storage is
    // borrowed only for this call; fixed arrays are retained by the renderer.
    bool set_dynamic_lights(const float* records, std::size_t count);
    bool set_colored_lights(const float* records, std::size_t count);
    bool set_emissive_layers(const std::uint32_t* records, std::size_t count,
                             std::size_t atlas_layer_count);
    // Frame v1 fields 59/60/61 are copied into fixed storage before clear.
    // A failed validation clears the previous snapshot atomically.
    bool set_frame_shader_state(float game_clock, float shader_game_time,
                                const float* end_portal_sprites);
    bool supports_energy_swirl(int atlas_width, int atlas_height) const;
    // Match GameRenderer's first-person pass: clear the reversed-Z depth buffer
    // to zero across the full drawable while preserving the caller's GL state.
    bool clear_depth_for_hand();
    // Draw a camera-relative entity batch after terrain using the retained frame VBO.
    bool draw_entity_batch(const Gles2TerrainVertex* vertices, std::size_t count,
                           const float* mvp, const float camera_position[3],
                           const float fog_color[4], const float fog_range[4],
                           GLuint entity_atlas_texture, int entity_atlas_width, int entity_atlas_height,
                           GLuint item_glint_texture, GLuint armor_glint_texture,
                           float glint_alpha, float glint_ticks,
                           bool additive = false, bool see_through = false,
                           bool polygon_offset = false, bool water_mask = false,
                           bool entity_shadow = false, bool translucent_item = false,
                           bool nether_lighting = false, bool celestial = false,
                           bool crumbling = false, bool translucent_crumbling = false,
                           const float crumbling_sprite_size[2] = nullptr);
    void draw(const float* mvp, const float section_origin[3],
              const float camera_position[3], const float fog_color[4],
              const float fog_range[4]);
    void release();
    void abandon_context() noexcept;

    const char* last_error() const { return error_; }
    GLuint lightmap_texture() const { return lightmap_texture_; }

private:
    struct SectionBuffers {
        GLuint opaque_vbo = 0;
        GLuint cutout_vbo = 0;
        GLuint translucent_vbo = 0;
        GLsizei opaque_count = 0;
        GLsizei cutout_count = 0;
        GLsizei translucent_count = 0;
        std::size_t byte_size = 0;
        float center_y = 8.0f;
        Gles2TerrainBounds bounds{};
        bool partitioned_solid = false;
        bool has_solid_ranges = false;
        std::vector<std::pair<GLint, GLsizei>> opaque_ranges;
        std::vector<std::pair<GLint, GLsizei>> cutout_ranges;
        Gles2LodFade::TimePoint uploaded_at{};
        Gles2LodFade::TimePoint lod_shown_at{};
        Gles2LodFade::TimePoint lod_dying_at{};
        bool lod_dying = false;
    };

    // Reused per-frame visibility records. Entries only borrow map nodes while
    // draw_sections is active; clear before rebuilding after every frame.
    struct VisibleSection {
        double distance_squared;
        const SectionBuffers* buffers;
        float origin[3];
        std::array<std::int32_t, 3> key;
        std::uint32_t fade_code;
        std::uint32_t fade_level;
        float visibility;
        bool is_lod;
    };

    struct UniformLocations {
        GLint mvp = -1;
        GLint section_origin = -1;
        GLint camera_position = -1;
        GLint fog_color = -1;
        GLint fog_range = -1;
        GLint atlas_size = -1;
        GLint sprite_size = -1;
        GLint direct_uv = -1;
        GLint nether_lighting = -1;
        GLint terrain_atlas = -1;
        GLint lightmap = -1;
        GLint item_glint = -1;
        GLint armor_glint = -1;
        GLint glint_alpha = -1;
        GLint glint_offset_u = -1;
        GLint glint_offset_v = -1;
        GLint lod_fade_code = -1;
        GLint lod_level = -1;
        GLint section_visibility = -1;
        GLint celestial = -1;
        GLint crumbling = -1;
        GLint crumbling_sprite = -1;
        GLint dynamic_light_count = -1;
        GLint dynamic_lights = -1;
        mutable std::uint64_t dynamic_lights_revision = 0;
        GLint colored_light_count = -1;
        GLint colored_light_position_radius = -1;
        GLint colored_light_color_intensity = -1;
        mutable std::uint64_t colored_lights_revision = 0;
        GLint emissive_layer_count = -1;
        GLint emissive_layers = -1;
        mutable std::uint64_t emissive_layers_revision = 0;
        GLint end_portal_sprites = -1;
        GLint shader_game_time = -1;
    };

    bool bind_or_check_owner_thread(const char* operation);
    bool check_owner_thread(const char* operation);
    bool create_programs();
    bool cache_uniforms(GLuint program, UniformLocations* uniforms);
    bool upload_texture(GLuint* texture, const std::uint8_t* pixels,
                        int width, int height, GLint filter);
    bool upload_buffer(GLuint* buffer, GLsizei* vertex_count,
                        const Gles2TerrainVertex* vertices, std::size_t count);
    void draw_buffer_range(GLuint program, const UniformLocations& uniforms,
                     GLuint buffer, GLint first, GLsizei count, const float* mvp,
                     const float section_origin[3],
                     const float camera_position[3], const float fog_color[4],
                     const float fog_range[4], std::uint32_t lod_fade_code = 0u,
                     std::uint32_t lod_level = 0u, bool direct_uv = false,
                     bool nether_lighting = false, GLuint item_glint_texture = 0,
                     GLuint armor_glint_texture = 0, float glint_alpha = 0.0f,
                      float glint_ticks = 0.0f, GLuint atlas_override = 0,
                      int atlas_width_override = 0, int atlas_height_override = 0,
                      float celestial_mode = 0.0f, bool crumbling = false,
                      const float crumbling_sprite_size[2] = nullptr,
                      float section_visibility = 1.0f);
    void draw_section_range(GLuint program, const UniformLocations& uniforms,
                            GLuint buffer, GLint first, GLsizei count, const float* mvp,
                            const float section_origin[3], const float camera_position[3],
                            const float fog_color[4], const float fog_range[4],
                            std::uint32_t lod_fade_code, std::uint32_t lod_level,
                            float section_visibility);

    GLuint opaque_program_ = 0;
    GLuint solid_program_ = 0;
    GLuint translucent_program_ = 0;
    GLuint water_mask_program_ = 0;
    GLuint entity_shadow_program_ = 0;
    GLuint energy_swirl_program_ = 0;
    UniformLocations opaque_uniforms_;
    UniformLocations solid_uniforms_;
    UniformLocations translucent_uniforms_;
    UniformLocations water_mask_uniforms_;
    UniformLocations entity_shadow_uniforms_;
    UniformLocations energy_swirl_uniforms_;
    GLuint atlas_texture_ = 0;
    GLuint lightmap_texture_ = 0;
    GLuint crumbling_framebuffer_ = 0;
    GLuint crumbling_stage_texture_ = 0;
    bool crumbling_stage_texture_ready_ = false;
    int crumbling_stage_texture_width_ = 256;
    int crumbling_stage_texture_height_ = 192;
    GLuint crumbling_atlas_texture_ = 0;
    int crumbling_atlas_width_ = 0;
    int crumbling_atlas_height_ = 0;
    int crumbling_sprite_width_ = 0;
    int crumbling_sprite_height_ = 0;
    int crumbling_stage_origin_x_[10] = {};
    int crumbling_stage_origin_y_[10] = {};
    std::size_t crumbling_stage_count_ = 0;
    GLuint solid_vbo_ = 0;
    GLuint translucent_vbo_ = 0;
    // Reused for per-frame entity batches; grow only when a larger frame arrives.
    GLuint entity_vbo_ = 0;
    std::size_t entity_vbo_capacity_bytes_ = 0;
    GLsizei solid_count_ = 0;
    GLsizei translucent_count_ = 0;
    std::map<std::array<std::int32_t, 3>, SectionBuffers> sections_;
    std::map<std::array<std::int32_t, 3>, SectionBuffers> lods_;
    std::set<std::pair<std::int32_t, std::int32_t>> lod_cutout_;
    // Capacity is retained across frames to avoid repeated visible-list heap churn.
    std::vector<VisibleSection> visible_scratch_;
    std::size_t resident_bytes_ = 0;
    Gles2DynamicLightArray dynamic_lights_{};
    std::size_t dynamic_light_count_ = 0;
    std::uint64_t dynamic_lights_revision_ = 1;
    std::array<std::array<float, 4>, kMaxColoredLights> colored_light_position_radius_{};
    std::array<std::array<float, 4>, kMaxColoredLights> colored_light_color_intensity_{};
    std::size_t colored_light_count_ = 0;
    std::uint64_t colored_lights_revision_ = 1;
    Gles2EmissiveLayerArray emissive_layers_{};
    std::size_t emissive_layer_count_ = 0;
    std::uint64_t emissive_layers_revision_ = 1;
    float frame_game_clock_ = 0.0f;
    float frame_shader_game_time_ = 0.0f;
    std::array<float, 8> frame_end_portal_sprites_{};
    bool frame_shader_state_valid_ = false;
    bool fragment_highp_available_ = false;
    int atlas_width_ = 0;
    int atlas_height_ = 0;
    int sprite_size_ = 0;
    std::thread::id owner_thread_;
    bool owner_thread_set_ = false;
    char error_[512] = {};
};

}  // namespace pavo
