#pragma once

#include <cstddef>
#include <cstdint>
#include "horizon_terrain_adapter.h"
#include "gles2_hud_renderer.h"
#include "gles2_weather_renderer.h"
#include "gles2_border_renderer.h"
#include "gles2_entity_outline_renderer.h"
#include "gles2-line-renderer.h"
#include "horizon_gles2_frame_v1.h"

using PavoHorizonTerrainVertex = pavo::HorizonTerrainVertex;
using PavoGles2EntityVertex = pavo::Gles2TerrainVertex;
using PavoGles2HudVertex = pavo::Gles2HudVertex;
using PavoGles2HudRun = pavo::Gles2HudRun;
using PavoGles2HudPatch = pavo::Gles2HudPatch;
using PavoGles2ScreenQuad = pavo::Gles2ScreenQuad;
using PavoGles2WeatherVertex = pavo::Gles2WeatherVertex;
using PavoGles2CloudVertex = pavo::Gles2CloudVertex;

#if defined(__cplusplus)
extern "C" {
#endif

typedef struct PavoGles2Handle PavoGles2Handle;

typedef struct PavoGles2FrameFieldViewV1 {
    std::uint32_t field_id;
    std::uint32_t value_type;
    std::uint32_t element_count;
    std::uint32_t element_stride;
    std::uint32_t element_type;
    std::uint32_t payload_bytes;
    const std::uint8_t* data; // Borrowed from the Frame packet; valid only while it remains alive.
} PavoGles2FrameFieldViewV1;

enum PavoGles2FrameEntityPassV1 : std::uint32_t {
    PAVO_FRAME_ENTITY_PASS_DEFAULT = 0u,
    PAVO_FRAME_ENTITY_PASS_TEXT = 1u,
    PAVO_FRAME_ENTITY_PASS_TRANSLUCENT_ITEM = 2u,
    PAVO_FRAME_ENTITY_PASS_CRUMBLING_OPAQUE = 3u,
    PAVO_FRAME_ENTITY_PASS_SHADOW = 4u,
    PAVO_FRAME_ENTITY_PASS_WATER_MASK = 5u,
    PAVO_FRAME_ENTITY_PASS_ENERGY_SWIRL = 6u,
    PAVO_FRAME_ENTITY_PASS_TRANSLUCENT_PARTICLE = 7u,
    PAVO_FRAME_ENTITY_PASS_CRUMBLING_TRANSLUCENT = 8u,
    PAVO_FRAME_ENTITY_PASS_ADDITIVE = 9u,
    PAVO_FRAME_ENTITY_PASS_SEE_THROUGH = 10u,
    PAVO_FRAME_ENTITY_PASS_CELESTIAL = 11u,
    PAVO_FRAME_ENTITY_PASS_HAND = 12u,
};


int pavo_gles2_validate_frame_v1(
    const pavo::gles2::abi_v1::PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation,
    std::uint32_t* error_field_id);
// Reads all 71 schema fields through one validated, non-aliasing FrameViewV1.
// Returned data pointers are borrowed and must not outlive the Rust FrameArena.
int pavo_gles2_frame_v1_read_fields(
    PavoGles2Handle* handle,
    const pavo::gles2::abi_v1::PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation,
    PavoGles2FrameFieldViewV1* output,
    std::uint32_t output_capacity,
    std::uint32_t* error_field_id);
void pavo_gles2_invalidate_frame_v1_cache(PavoGles2Handle* handle);
// Decode and draw one vanilla material pass directly from the borrowed 71-field
// table, using bounded native scratch instead of Rust-owned converted Vecs.
int pavo_gles2_draw_frame_entity_pass_v1(
    PavoGles2Handle* handle,
    const PavoGles2FrameFieldViewV1* fields,
    std::uint32_t field_count,
    const pavo::gles2::abi_v1::PavoGles2FrameV1* descriptor,
    std::uint64_t frame_id,
    std::uint32_t window_generation,
    std::uint32_t pass_id,
    const float mvp[16], const float camera_position[3],
    const float fog_color[4], const float fog_range[4],
    float glint_alpha, float glint_ticks, int nether_lighting,
    const float end_portal_sprites[8], float shader_game_time,
    const float crumbling_sprite_size[2]);
int pavo_gles2_prepare_frame_crumbling_atlas_v1(
    PavoGles2Handle* handle,
    const PavoGles2FrameFieldViewV1* fields,
    std::uint32_t field_count,
    const pavo::gles2::abi_v1::PavoGles2FrameV1* descriptor,
    std::uint64_t frame_id,
    std::uint32_t window_generation);
PavoGles2Handle* pavo_gles2_create();
void pavo_gles2_destroy(PavoGles2Handle* handle);
void pavo_gles2_abandon(PavoGles2Handle* handle);
// Computes the exact guttered packed-atlas size without allocating CPU or GL memory.
int pavo_gles2_atlas_preflight(PavoGles2Handle* handle,
    std::size_t sprite_pixel_bytes, std::size_t sprite_layer_count,
    int sprite_size, std::size_t* packed_bytes);

int pavo_gles2_initialize(
    PavoGles2Handle* handle,
    const std::uint8_t* sprite_layers_rgba,
    std::size_t sprite_pixel_bytes,
    std::size_t sprite_layer_count,
    int sprite_size,
    const std::uint8_t* lightmap_rgba,
    int lightmap_width,
    int lightmap_height,
    float uv_steps);
int pavo_gles2_initialize_border(PavoGles2Handle* handle,
    const std::uint8_t* forcefield_mips, std::size_t mip_bytes,
    std::uint32_t width, std::uint32_t height, std::uint32_t levels);
int pavo_gles2_prepare_border(PavoGles2Handle* handle, const float* vertices, int rebuilt);
int pavo_gles2_draw_border(PavoGles2Handle* handle, const float* mvp,
    const pavo::Gles2BorderTransforms* transforms, const std::uint32_t* sides, std::size_t side_count);

int pavo_gles2_upload_section(
    PavoGles2Handle* handle,
    const std::int32_t key[3],
    const PavoHorizonTerrainVertex* solid,
    std::size_t solid_count,
    const PavoHorizonTerrainVertex* translucent,
    std::size_t translucent_count,
    const std::uint32_t* solid_first_count_pairs,
    std::size_t solid_range_count);

int pavo_gles2_upload_lod(
    PavoGles2Handle* handle,
    const std::int32_t key[3],
    const PavoHorizonTerrainVertex* solid,
    std::size_t solid_count,
    const PavoHorizonTerrainVertex* translucent,
    std::size_t translucent_count);
void pavo_gles2_remove_lod(PavoGles2Handle* handle, const std::int32_t key[3]);
void pavo_gles2_clear_lods(PavoGles2Handle* handle);
void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z);
void pavo_gles2_clear_sections(PavoGles2Handle* handle);
int pavo_gles2_set_dynamic_lights(PavoGles2Handle* handle,
    const float* camera_relative_xyz_level, std::size_t count);
int pavo_gles2_set_colored_lights(PavoGles2Handle* handle,
    const float* interleaved_position_radius_color_intensity, std::size_t count);
int pavo_gles2_set_emissive_layers(PavoGles2Handle* handle,
    const std::uint32_t* base_overlay_reserved_records, std::size_t count);
int pavo_gles2_draw_sections(
    PavoGles2Handle* handle,
    const float mvp[16],
    const double camera_position[3],
    const float fog_color[4],
    const float fog_range[4],
    float max_section_distance, std::uint64_t chunk_fade_ms,
    std::int32_t world_min_y,
    const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,
    int apply_visibility,
    int draw_solid, int draw_translucent);
int pavo_gles2_initialize_lines(PavoGles2Handle* handle);
int pavo_gles2_reserve_lines(PavoGles2Handle* handle, std::size_t line_count);
int pavo_gles2_draw_lines(
    PavoGles2Handle* handle, const float* line_records, std::size_t line_count,
    const float mvp[16], const float fog_color[4], const float fog_range[4],
    float framebuffer_width, float framebuffer_height, float layer_scale,
    int outline, int depth_test, int depth_write, int fog_enabled);
int pavo_gles2_draw_entity_batch(
    PavoGles2Handle* handle,
    const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3],
    const float fog_color[4], const float fog_range[4], float glint_alpha, float glint_ticks, int additive,
    int see_through, int polygon_offset, int water_mask, int entity_shadow, int translucent_item, int nether_lighting,
    const float end_portal_sprites[8], float shader_game_time);
int pavo_gles2_supports_energy_swirl(PavoGles2Handle* handle, int atlas_width, int atlas_height);
// Prepare the field-40 outline batch and its bounded targets before the back-buffer clear.
int pavo_gles2_prepare_entity_outline(PavoGles2Handle* handle,
    const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    int drawable_width, int drawable_height, const float* entity_mvp);
// Draw the already-prepared outline after the first-person hand and before the crosshair.
int pavo_gles2_draw_entity_outline(PavoGles2Handle* handle, const float mvp[16]);
int pavo_gles2_draw_celestial_batch(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3], int nether_lighting);
int pavo_gles2_draw_crumbling_batch(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3], const float fog_color[4],
    const float fog_range[4], const float sprite_size[2], int translucent);
int pavo_gles2_prepare_crumbling_atlas(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float sprite_size[2]);
int pavo_gles2_clear_depth_for_hand(PavoGles2Handle* handle);
// Weather samples the real shared HudAtlas uploaded by pavo_gles2_hud_initialize,
// plus the terrain renderer's existing 16x16 lightmap.
int pavo_gles2_prepare_weather(PavoGles2Handle* handle,
    const PavoGles2WeatherVertex* vertices, std::size_t vertex_count);
int pavo_gles2_draw_weather(PavoGles2Handle* handle, const float mvp[16],
    const float fog_color[4], const float fog_range[4]);
int pavo_gles2_prepare_clouds(PavoGles2Handle* handle,
    const PavoGles2CloudVertex* vertices, std::size_t vertex_count);
int pavo_gles2_draw_clouds(PavoGles2Handle* handle, const float mvp[16],
    const float offset[3], const float colors[16], const float white_uv[2], float cloud_fog_end);
int pavo_gles2_update_lightmap(PavoGles2Handle* handle, const std::uint8_t* rgba, std::size_t byte_count);
int pavo_gles2_update_atlas_layer(
    PavoGles2Handle* handle,
    std::uint32_t layer,
    const std::uint8_t* rgba,
    std::size_t byte_count);
int pavo_gles2_hud_initialize(
    PavoGles2Handle* handle,
    const std::uint8_t* atlas_rgba, int atlas_width, int atlas_height,
    const std::uint8_t* glint_rgba, int glint_width, int glint_height,
    const std::uint8_t* glint_armor_rgba, int glint_armor_width, int glint_armor_height);
int pavo_gles2_upload_hud_patches(
    PavoGles2Handle* handle, const PavoGles2HudPatch* patches, std::size_t patch_count);
int pavo_gles2_draw_hud(
    PavoGles2Handle* handle,
    float gui_width, float gui_height, float scale, float glint_alpha,
    const float end_portal[12],
    const PavoGles2HudVertex* vertices, std::size_t vertex_count,
    const PavoGles2HudRun* runs, std::size_t run_count,
    const PavoGles2HudPatch* patches, std::size_t patch_count,
    int framebuffer_width, int framebuffer_height);
int pavo_gles2_supports_screen_quads(
    PavoGles2Handle* handle, int atlas_width, int atlas_height);
int pavo_gles2_draw_screen_quads(
    PavoGles2Handle* handle,
    const PavoGles2ScreenQuad* quads, std::size_t quad_count,
    int framebuffer_width, int framebuffer_height);
void pavo_gles2_hud_release(PavoGles2Handle* handle);
const char* pavo_gles2_last_error(const PavoGles2Handle* handle);

#if defined(__cplusplus)
}
#endif

namespace pavo::gles2::abi_v1 {

// Owns only decoded values. Descriptor identity is stored as an integer key;
// no pointer into the borrowed FrameArena is retained between bridge calls.
class FrameEntityDecodeContextCacheV1 final {
public:
    void invalidate() noexcept {
        descriptor_identity_ = 0u;
        frame_id_ = 0u;
        window_generation_ = 0u;
        context_ = {};
        valid_ = false;
    }

    bool store(const PavoGles2FrameV1* descriptor, std::uint64_t frame_id,
               std::uint32_t window_generation,
               const PavoGles2FrameFieldViewV1* fields, std::uint32_t field_count,
               const FrameEntityDecodeContextV1& prepared) noexcept {
        invalidate();
        if (!descriptor || !descriptor->fields || !fields || field_count != kFieldCount ||
            descriptor->field_count != kFieldCount || descriptor->frame_id != frame_id ||
            descriptor->window_generation != window_generation ||
            !prepared.bound_to_frame || !prepared.dispatch_validated ||
            prepared.descriptor != descriptor || prepared.frame_id != frame_id ||
            prepared.window_generation != window_generation ||
            prepared.dynamic_light_count > kMaxFrameV1ColoredLights) return false;
        if (!matches_dynamic_light_field(descriptor, fields)) return false;

        context_ = prepared;
        context_.descriptor = nullptr;
        context_.frame_id = 0u;
        context_.window_generation = 0u;
        context_.bound_to_frame = false;
        descriptor_identity_ = reinterpret_cast<std::uintptr_t>(descriptor);
        frame_id_ = frame_id;
        window_generation_ = window_generation;
        valid_ = true;
        return true;
    }

    const FrameEntityDecodeContextV1* get(
        const PavoGles2FrameV1* descriptor, std::uint64_t frame_id,
        std::uint32_t window_generation, const PavoGles2FrameFieldViewV1* fields,
        std::uint32_t field_count) noexcept {
        if (!valid_) return nullptr;
        if (!descriptor || !fields || field_count != kFieldCount ||
            descriptor_identity_ != reinterpret_cast<std::uintptr_t>(descriptor) ||
            frame_id_ != frame_id || window_generation_ != window_generation ||
            descriptor->frame_id != frame_id || descriptor->window_generation != window_generation ||
            descriptor->field_count != kFieldCount || !descriptor->fields ||
            !matches_dynamic_light_field(descriptor, fields)) {
            invalidate();
            return nullptr;
        }
        return &context_;
    }

private:
    static bool matches_dynamic_light_field(
        const PavoGles2FrameV1* descriptor,
        const PavoGles2FrameFieldViewV1* fields) noexcept {
        const auto& source = descriptor->fields[43u];
        const auto& view = fields[43u];
        return source.field_id == 44u && view.field_id == 44u &&
            source.value_type == view.value_type && view.value_type == kExpectedValueTypes[44u] &&
            source.payload.element_count == view.element_count && view.element_count <= 16u &&
            source.payload.element_stride == view.element_stride && view.element_stride == 16u &&
            source.payload.element_type == view.element_type &&
            source.payload.payload_bytes == view.payload_bytes &&
            view.payload_bytes == view.element_count * 16u &&
            source.payload.data == view.data && (view.payload_bytes == 0u || view.data);
    }

    std::uintptr_t descriptor_identity_ = 0u;
    std::uint64_t frame_id_ = 0u;
    std::uint32_t window_generation_ = 0u;
    FrameEntityDecodeContextV1 context_{};
    bool valid_ = false;
};

} // namespace pavo::gles2::abi_v1

static_assert(offsetof(PavoGles2FrameFieldViewV1, data) == 24,
    "Frame v1 field-view pointer offset must match the C ABI");
static_assert(sizeof(PavoGles2FrameFieldViewV1) == (sizeof(void*) == 4 ? 28u : 32u),
    "Frame v1 field-view size must match the active pointer width");
