#include "horizon_gles2_bridge.h"

#include "horizon_terrain_adapter.h"
#include "gles2_hud_renderer.h"
#include "gles2-sky-background.h"
#include "gles2-stars-renderer.h"
#include "gles2-line-renderer.h"
#include "gles2_weather_renderer.h"

#include <GLES2/gl2.h>
#include <algorithm>
#include <cmath>
#include <array>
#include <cmath>
#include <new>
#include <string>

struct PavoGles2Handle {
    pavo::Gles2TerrainRenderer renderer;
    pavo::Gles2HudRenderer hud_renderer;
    pavo::Gles2SkyBackground sky_background;
    pavo::Gles2StarsRenderer stars_renderer;
    pavo::Gles2LineRenderer line_renderer;
    pavo::Gles2WeatherRenderer weather_renderer;
    pavo::Gles2BorderRenderer border_renderer;
    pavo::Gles2EntityOutlineRenderer entity_outline_renderer;
    pavo::Gles2CloudRenderer cloud_renderer;
    pavo::Gles2TerrainAtlas atlas;
    std::string error;
    float uv_steps = 32768.0f;
    bool initialized = false;
};

namespace {
void set_error(PavoGles2Handle* handle, const char* message) {
    if (handle) handle->error = message ? message : "Unknown GLES2 bridge error";
}

bool valid_handle(PavoGles2Handle* handle) {
    if (handle) return true;
    return false;
}
}

extern "C" int pavo_gles2_validate_frame_v1(
    const pavo::gles2::abi_v1::PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation,
    std::uint32_t* error_field_id) {
    const auto result = pavo::gles2::abi_v1::validate_frame(frame, expected_window_generation);
    if (error_field_id) *error_field_id = result.field_id;
    return static_cast<int>(result.error);
}

extern "C" int pavo_gles2_frame_v1_read_fields(
    const pavo::gles2::abi_v1::PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation,
    PavoGles2FrameFieldViewV1* output,
    std::uint32_t output_capacity,
    std::uint32_t* error_field_id) {
    using namespace pavo::gles2::abi_v1;
    if (error_field_id) *error_field_id = 0u;
    if (output) {
        const auto clear_count = std::min(output_capacity, kFieldCount);
        for (std::uint32_t index = 0; index < clear_count; ++index)
            output[index] = PavoGles2FrameFieldViewV1{};
    }
    if (!output || output_capacity < kFieldCount) {
        if (error_field_id) *error_field_id = output_capacity;
        return static_cast<int>(FrameError::InvalidCount);
    }

    // Validate the complete packet exactly once. Rebinding for every field
    // would repeatedly scan potentially megabytes of nested arena payloads.
    FrameViewV1 view;
    const auto validation = view.bind(frame, expected_window_generation);
    if (!validation) {
        if (error_field_id) *error_field_id = validation.field_id;
        return static_cast<int>(validation.error);
    }

    std::array<FrameFieldBytesV1, kFieldCount> fields{};
    std::uint32_t failed_field = 0u;
    if (!view.read_all_fields(fields.data(), kFieldCount, &failed_field)) {
        if (error_field_id) *error_field_id = failed_field;
        return static_cast<int>(FrameError::InvalidStride);
    }
    for (std::uint32_t index = 0; index < kFieldCount; ++index) {
        const auto& field = fields[index];
        auto& destination = output[index];
        destination.field_id = field.field_id;
        destination.value_type = field.value_type;
        destination.element_count = field.element_count;
        destination.element_stride = field.element_stride;
        destination.element_type = field.element_type;
        destination.payload_bytes = field.payload_bytes;
        destination.data = field.data;
    }
    return static_cast<int>(FrameError::Ok);
}

extern "C" PavoGles2Handle* pavo_gles2_create() {
    try {
        return new PavoGles2Handle();
    } catch (...) {
        return nullptr;
    }
}

extern "C" void pavo_gles2_destroy(PavoGles2Handle* handle) {
    if (!handle) return;
    // release() is safe before initialization and after partial initialization:
    // it frees every GL name allocated before a later setup step failed.
    handle->entity_outline_renderer.release();
    handle->renderer.release();
    handle->hud_renderer.release();
    handle->line_renderer.release();
    handle->weather_renderer.release();
    handle->border_renderer.release();
    handle->cloud_renderer.release();
    handle->sky_background.release();
    handle->stars_renderer.release();
    delete handle;
}

extern "C" void pavo_gles2_abandon(PavoGles2Handle* handle) {
    if (!handle) return;
    handle->renderer.abandon_context();
    handle->entity_outline_renderer.abandon_context();
    handle->hud_renderer.abandon_context();
    handle->line_renderer.abandon_context();
    handle->weather_renderer.abandon_context();
    handle->border_renderer.abandon_context();
    handle->cloud_renderer.abandon_context();
    handle->sky_background.abandon_context();
    handle->stars_renderer.abandon_context();
    handle->initialized = false;
    // Keep the opaque handle alive. Rust still owns it and will call
    // pavo_gles2_destroy() from Backend::drop(), which can now free the
    // allocation without issuing GL deletes against the lost context.
}

extern "C" int pavo_gles2_atlas_preflight(
    PavoGles2Handle* handle, std::size_t sprite_pixel_bytes,
    std::size_t sprite_layer_count, int sprite_size, std::size_t* packed_bytes) {
    if (!valid_handle(handle) || !packed_bytes) {
        set_error(handle, "Invalid GLES2 atlas preflight arguments");
        return 0;
    }
    if (handle->initialized || !handle->atlas.pixels.empty()) {
        set_error(handle, "GLES2 atlas replacement is unsupported; refusing overlapping atlas generations");
        return 0;
    }
    GLint max_texture_size = 0;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture_size);
    if (max_texture_size <= 0) {
        set_error(handle, "Could not query GL_MAX_TEXTURE_SIZE for atlas preflight");
        return 0;
    }
    pavo::Gles2TerrainAtlasLayout layout{};
    if (!pavo::calculate_gles2_terrain_atlas_layout(
            sprite_pixel_bytes, sprite_layer_count, sprite_size,
            max_texture_size, &layout, &handle->error)) return 0;
    *packed_bytes = layout.packed_bytes;
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_initialize(
    PavoGles2Handle* handle,
    const std::uint8_t* sprite_layers_rgba,
    std::size_t sprite_pixel_bytes,
    std::size_t sprite_layer_count,
    int sprite_size,
    const std::uint8_t* lightmap_rgba,
    int lightmap_width,
    int lightmap_height,
    float uv_steps) {
    if (!valid_handle(handle) || !sprite_layers_rgba || !lightmap_rgba ||
        lightmap_width != 16 || lightmap_height != 16 ||
        !std::isfinite(uv_steps) || uv_steps <= 0.0f) {
        set_error(handle, "GLES2 initialization requires valid pixels and an exact 16x16 lightmap");
        return 0;
    }
    if (handle->initialized) {
        set_error(handle, "GLES2 bridge is already initialized; release and recreate after context loss");
        return 0;
    }
    std::size_t packed_bytes = 0;
    if (!pavo_gles2_atlas_preflight(
            handle, sprite_pixel_bytes, sprite_layer_count, sprite_size, &packed_bytes)) return 0;
    GLint max_texture_size = 0;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture_size);
    if (max_texture_size <= 0) {
        set_error(handle, "Could not query GL_MAX_TEXTURE_SIZE from the current GLES2 context");
        return 0;
    }
    if (!pavo::build_gles2_terrain_atlas(
            sprite_layers_rgba, sprite_pixel_bytes, sprite_layer_count, sprite_size,
            max_texture_size, &handle->atlas, &handle->error)) {
        return 0;
    }
    if (handle->atlas.pixels.size() != packed_bytes) {
        set_error(handle, "GLES2 atlas layout changed after preflight; refusing texture upload");
        handle->atlas = {};
        return 0;
    }
    if (!handle->renderer.initialize(
            handle->atlas.pixels.data(), handle->atlas.width, handle->atlas.height,
            lightmap_rgba, lightmap_width, lightmap_height, sprite_size)) {
        set_error(handle, handle->renderer.last_error());
        handle->renderer.release();
        handle->atlas = {};
        return 0;
    }
    if (!handle->entity_outline_renderer.initialize()) {
        set_error(handle, handle->entity_outline_renderer.last_error());
        handle->entity_outline_renderer.release();
        handle->renderer.release();
        handle->atlas = {};
        return 0;
    }
    handle->uv_steps = uv_steps;
    handle->initialized = true;
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_initialize_border(
    PavoGles2Handle* handle, const std::uint8_t* forcefield_mips,
    std::size_t mip_bytes, std::uint32_t width, std::uint32_t height,
    std::uint32_t levels) {
    if (!handle || !handle->initialized || !forcefield_mips) {
        set_error(handle, "Border initialization requires an initialized world and forcefield mip chain");
        return 0;
    }
    if (!handle->border_renderer.initialize(forcefield_mips, mip_bytes, width, height, levels)) {
        set_error(handle, handle->border_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_border(
    PavoGles2Handle* handle, const float* vertices, int rebuilt) {
    if (!handle || !handle->initialized || !vertices) {
        set_error(handle, "Border preparation requires an initialized world and 16 vertices");
        return 0;
    }
    if (!handle->border_renderer.prepare(vertices, rebuilt != 0)) {
        set_error(handle, handle->border_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_border(
    PavoGles2Handle* handle, const float* mvp,
    const pavo::Gles2BorderTransforms* transforms,
    const std::uint32_t* sides, std::size_t side_count) {
    if (!handle || !handle->initialized || !mvp || !transforms || (side_count && !sides)) {
        set_error(handle, "Border draw received invalid frame transforms or side data");
        return 0;
    }
    if (!handle->border_renderer.draw(mvp, *transforms, sides, side_count)) {
        set_error(handle, handle->border_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_upload_section(
    PavoGles2Handle* handle,
    const std::int32_t key[3],
    const PavoHorizonTerrainVertex* solid,
    std::size_t solid_count,
    const PavoHorizonTerrainVertex* translucent,
    std::size_t translucent_count,
    const std::uint32_t* solid_first_count_pairs,
    std::size_t solid_range_count) {
    if (!valid_handle(handle) || !handle->initialized || !key ||
        (solid_count && !solid) || (translucent_count && !translucent) ||
        (solid_range_count && !solid_first_count_pairs)) {
        set_error(handle, "Invalid or uninitialized GLES2 section upload");
        return 0;
    }
    const bool ok = pavo::upload_horizon_section_with_ranges(
        &handle->renderer, key, solid, solid_count, translucent, translucent_count,
        solid_first_count_pairs, solid_range_count, handle->atlas, handle->uv_steps,
        &handle->error);
    return ok ? 1 : 0;
}


extern "C" int pavo_gles2_upload_lod(
    PavoGles2Handle* handle,
    const std::int32_t key[3],
    const PavoHorizonTerrainVertex* solid,
    std::size_t solid_count,
    const PavoHorizonTerrainVertex* translucent,
    std::size_t translucent_count) {
    if (!valid_handle(handle) || !handle->initialized || !key ||
        key[2] < 0 || key[2] > 22 ||
        (solid_count && !solid) || (translucent_count && !translucent)) {
        set_error(handle, "Invalid or uninitialized GLES2 LOD upload");
        return 0;
    }
    const bool ok = pavo::upload_horizon_lod(
        &handle->renderer, key, solid, solid_count, translucent, translucent_count,
        handle->atlas, &handle->error);
    return ok ? 1 : 0;
}

extern "C" void pavo_gles2_remove_lod(PavoGles2Handle* handle, const std::int32_t key[3]) {
    if (!handle || !handle->initialized || !key) return;
    handle->renderer.remove_lod(key);
}

extern "C" void pavo_gles2_clear_lods(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) return;
    handle->renderer.clear_lods();
}

extern "C" int pavo_gles2_set_lod_cutout(PavoGles2Handle* handle, const std::int32_t* columns, std::size_t count) {
    if (!handle || !handle->initialized || (count && !columns)) {
        set_error(handle, "Invalid GLES2 LOD cutout update");
        return 0;
    }
    if (!handle->renderer.set_lod_cutout(columns, count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring) {
    if (!handle || !handle->initialized || !key) {
        set_error(handle, "Invalid GLES2 retiring section update");
        return 0;
    }
    if (!handle->renderer.set_section_lod_retiring(key, retiring != 0)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]) {
    if (!handle || !handle->initialized || !key) return;
    handle->renderer.remove_section(key);
}

extern "C" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {
    if (!handle || !handle->initialized) return;
    handle->renderer.remove_column(x, z);
}

extern "C" void pavo_gles2_clear_sections(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) return;
    handle->renderer.clear_sections();
}

extern "C" int pavo_gles2_initialize_lines(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) {
        set_error(handle, "GLES2 lines require an initialized backend");
        return 0;
    }
    if (!handle->line_renderer.initialize()) {
        set_error(handle, handle->line_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_reserve_lines(PavoGles2Handle* handle, std::size_t line_count) {
    if (!handle || !handle->initialized || !handle->line_renderer.reserve(line_count)) {
        set_error(handle, handle ? handle->line_renderer.last_error() : "Invalid GLES2 line handle");
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_lines(
    PavoGles2Handle* handle, const float* line_records, std::size_t line_count,
    const float mvp[16], const float fog_color[4], const float fog_range[4],
    float framebuffer_width, float framebuffer_height, float layer_scale,
    int outline, int depth_test, int depth_write, int fog_enabled) {
    if (!handle || !handle->initialized || (line_count && !line_records) ||
        !mvp || !fog_color || !fog_range) {
        set_error(handle, "Invalid or uninitialized GLES2 line batch");
        return 0;
    }
    if (!handle->line_renderer.draw(line_records, line_count, mvp, fog_color, fog_range,
            framebuffer_width, framebuffer_height, layer_scale, outline != 0,
            depth_test != 0, depth_write != 0, fog_enabled != 0)) {
        set_error(handle, handle->line_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_initialize_sky_background(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) { set_error(handle, "GLES2 sky requires initialized backend"); return 0; }
    if (!handle->sky_background.initialize()) { set_error(handle, handle->sky_background.last_error()); return 0; }
    handle->error.clear();
    return 1;
}
extern "C" int pavo_gles2_draw_sky_background(
    PavoGles2Handle* handle, const float inverse_view[16], float aspect,
    float tan_half_fov, const float fog_color[4], const float sky_color[3],
    const float sunrise[4], const float sunrise_fan[128], float sky_fog_end,
    float cloud_fog_end, int dark_disc) {
    if (!handle || !handle->initialized || !inverse_view || !fog_color || !sky_color || !sunrise || !sunrise_fan) {
        set_error(handle, "Invalid GLES2 sky frame"); return 0;
    }
    const auto* fan = reinterpret_cast<const float (*)[4]>(sunrise_fan);
    if (!handle->sky_background.draw(inverse_view, aspect, tan_half_fov, fog_color,
            sky_color, sunrise, fan, sky_fog_end, cloud_fog_end, dark_disc != 0)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_initialize_title_panorama(PavoGles2Handle* handle) {
    if (!handle) { set_error(handle, "Invalid GLES2 title panorama handle"); return 0; }
    if (!handle->sky_background.initialize_title_panorama()) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_title_panorama(
    PavoGles2Handle* handle, std::uint32_t size, const std::uint8_t* rgba, std::size_t length) {
    if (!handle || !rgba || size == 0) {
        set_error(handle, "Invalid GLES2 title panorama upload input"); return 0;
    }
    if (!handle->sky_background.set_title_panorama(size, rgba, length)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_title_panorama(PavoGles2Handle* handle, const float view_proj[16]) {
    if (!handle || !view_proj) {
        set_error(handle, "Invalid GLES2 title panorama draw input"); return 0;
    }
    if (!handle->sky_background.draw_title_panorama(view_proj)) {
        set_error(handle, handle->sky_background.last_error()); return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_sections(
    PavoGles2Handle* handle,
    const float mvp[16],
    const double camera_position[3],
    const float fog_color[4],
    const float fog_range[4],
    float max_section_distance, std::uint64_t chunk_fade_ms,
    std::int32_t world_min_y,
    const std::int32_t (*visible_keys)[3], std::size_t visible_key_count,
    int apply_visibility,
    int draw_solid, int draw_translucent) {
    if (!handle || !handle->initialized || !mvp || !camera_position ||
        !fog_color || !fog_range || !std::isfinite(max_section_distance) ||
        (visible_key_count && !visible_keys) || (apply_visibility != 0 && apply_visibility != 1)) {
        set_error(handle, "Invalid or uninitialized GLES2 terrain draw");
        return 0;
    }
    handle->renderer.draw_sections(mvp, camera_position, fog_color, fog_range,
                                   max_section_distance, chunk_fade_ms,
                                   world_min_y,
                                   visible_keys, visible_key_count, apply_visibility != 0,
                                   draw_solid != 0, draw_translucent != 0);
    const char* error = handle->renderer.last_error();
    if (error && error[0]) {
        set_error(handle, error);
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_colored_lights(
    PavoGles2Handle* handle, const float* records, std::size_t count) {
    if (!handle || !handle->initialized || (count != 0 && !records)) {
        set_error(handle, "Invalid or uninitialized GLES2 colored-light frame");
        return 0;
    }
    if (!handle->renderer.set_colored_lights(records, count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_dynamic_lights(
    PavoGles2Handle* handle, const float* records, std::size_t count) {
    if (!handle || !handle->initialized || (count != 0 && !records)) {
        set_error(handle, "Invalid or uninitialized GLES2 dynamic-light frame");
        return 0;
    }
    if (!handle->renderer.set_dynamic_lights(records, count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_set_frame_shader_state(
    PavoGles2Handle* handle, float game_clock, float shader_game_time,
    const float end_portal_sprites[8]) {
    if (!handle || !handle->initialized || !end_portal_sprites) {
        set_error(handle, "Invalid or uninitialized GLES2 frame shader state");
        return 0;
    }
    if (!handle->renderer.set_frame_shader_state(game_clock, shader_game_time, end_portal_sprites)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_supports_energy_swirl(
    PavoGles2Handle* handle, int atlas_width, int atlas_height) {
    if (!handle || !handle->initialized) return 0;
    return handle->renderer.supports_energy_swirl(atlas_width, atlas_height) ? 1 : 0;
}

extern "C" int pavo_gles2_set_emissive_layers(
    PavoGles2Handle* handle, const std::uint32_t* records, std::size_t count) {
    if (!handle || !handle->initialized || (count != 0 && !records)) {
        set_error(handle, "Invalid or uninitialized GLES2 emissive-layer frame");
        return 0;
    }
    if (!handle->renderer.set_emissive_layers(records, count, handle->atlas.layer_count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_entity_batch(
    PavoGles2Handle* handle,
    const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3],
    const float fog_color[4], const float fog_range[4], float glint_alpha, float glint_ticks, int additive,
    int see_through, int polygon_offset, int water_mask, int entity_shadow, int translucent_item, int nether_lighting) {
    if (!handle || !handle->initialized || (vertex_count && !vertices) ||
        !mvp || !camera_position || !fog_color || !fog_range ||
        (vertex_count && (!handle->hud_renderer.shared_entity_atlas_texture() ||
                          handle->hud_renderer.shared_entity_atlas_width() <= 0 ||
                          handle->hud_renderer.shared_entity_atlas_height() <= 0))) {
        set_error(handle, "Invalid or uninitialized GLES2 entity batch");
        return 0;
    }
    if (!handle->renderer.draw_entity_batch(
            vertices, vertex_count, mvp, camera_position, fog_color, fog_range,
            handle->hud_renderer.shared_entity_atlas_texture(),
            handle->hud_renderer.shared_entity_atlas_width(), handle->hud_renderer.shared_entity_atlas_height(),
            handle->hud_renderer.glint_texture(), handle->hud_renderer.glint_armor_texture(),
            glint_alpha, glint_ticks,
            additive != 0, see_through != 0, polygon_offset != 0, water_mask != 0,
            entity_shadow != 0, translucent_item != 0, nether_lighting != 0)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_entity_outline(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices,
    std::size_t vertex_count, int drawable_width, int drawable_height,
    const float* entity_mvp) {
    if (!handle || !handle->initialized || (vertex_count && !vertices) ||
        drawable_width <= 0 || drawable_height <= 0 || !entity_mvp ||
        (vertex_count && (!handle->hud_renderer.shared_entity_atlas_texture() ||
                          handle->hud_renderer.shared_entity_atlas_width() <= 0 ||
                          handle->hud_renderer.shared_entity_atlas_height() <= 0))) {
        set_error(handle, "Invalid or uninitialized GLES2 entity-outline preparation");
        return 0;
    }
    if (!handle->entity_outline_renderer.prepare(
            vertices, vertex_count,
            handle->hud_renderer.shared_entity_atlas_texture(),
            handle->hud_renderer.shared_entity_atlas_width(),
            handle->hud_renderer.shared_entity_atlas_height(),
            drawable_width, drawable_height, entity_mvp)) {
        set_error(handle, handle->entity_outline_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_entity_outline(PavoGles2Handle* handle, const float mvp[16]) {
    if (!handle || !handle->initialized || !mvp) {
        set_error(handle, "Invalid or uninitialized GLES2 entity-outline draw");
        return 0;
    }
    if (!handle->entity_outline_renderer.draw(mvp)) {
        set_error(handle, handle->entity_outline_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_celestial_batch(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3], int nether_lighting) {
    if (!handle || !handle->initialized || (vertex_count && !vertices) || !mvp || !camera_position ||
        (vertex_count && (!handle->hud_renderer.shared_entity_atlas_texture() ||
                          handle->hud_renderer.shared_entity_atlas_width() <= 0 ||
                          handle->hud_renderer.shared_entity_atlas_height() <= 0))) {
        set_error(handle, "Invalid or uninitialized GLES2 celestial batch");
        return 0;
    }
    const float no_fog_color[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    const float no_fog_range[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    if (!handle->renderer.draw_entity_batch(
            vertices, vertex_count, mvp, camera_position, no_fog_color, no_fog_range,
            handle->hud_renderer.shared_entity_atlas_texture(),
            handle->hud_renderer.shared_entity_atlas_width(), handle->hud_renderer.shared_entity_atlas_height(),
            handle->hud_renderer.glint_texture(), handle->hud_renderer.glint_armor_texture(),
            0.0f, 0.0f, false, false, false, false, false, false,
            nether_lighting != 0, true)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_crumbling_batch(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float mvp[16], const float camera_position[3], const float fog_color[4],
    const float fog_range[4], const float sprite_size[2], int translucent) {
    if (!handle || !handle->initialized || (vertex_count && !vertices) || !mvp ||
        !camera_position || !fog_color || !fog_range || !sprite_size ||
        (vertex_count && (!handle->hud_renderer.shared_entity_atlas_texture() ||
                          handle->hud_renderer.shared_entity_atlas_width() <= 0 ||
                          handle->hud_renderer.shared_entity_atlas_height() <= 0))) {
        set_error(handle, "Invalid or uninitialized GLES2 crumbling batch");
        return 0;
    }
    if (!handle->renderer.draw_entity_batch(
            vertices, vertex_count, mvp, camera_position, fog_color, fog_range,
            handle->hud_renderer.shared_entity_atlas_texture(),
            handle->hud_renderer.shared_entity_atlas_width(), handle->hud_renderer.shared_entity_atlas_height(),
            handle->hud_renderer.glint_texture(), handle->hud_renderer.glint_armor_texture(),
            0.0f, 0.0f, false, false, false, false, false, false, false, false,
            true, translucent != 0, sprite_size)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_crumbling_atlas(
    PavoGles2Handle* handle, const PavoGles2EntityVertex* vertices, std::size_t vertex_count,
    const float sprite_size[2]) {
    if (!handle || !handle->initialized || !vertices || vertex_count == 0 || !sprite_size ||
        !handle->hud_renderer.shared_entity_atlas_texture() ||
        handle->hud_renderer.shared_entity_atlas_width() <= 0 ||
        handle->hud_renderer.shared_entity_atlas_height() <= 0 ||
        !std::isfinite(sprite_size[0]) || !std::isfinite(sprite_size[1]) ||
        sprite_size[0] <= 0.0f || sprite_size[1] <= 0.0f ||
        sprite_size[0] > 1.0f || sprite_size[1] > 1.0f) {
        set_error(handle, "Invalid shared atlas or destroy-stage sprite size");
        return 0;
    }
    const int width = static_cast<int>(std::floor(
        sprite_size[0] * handle->hud_renderer.shared_entity_atlas_width() + 0.5f));
    const int height = static_cast<int>(std::floor(
        sprite_size[1] * handle->hud_renderer.shared_entity_atlas_height() + 0.5f));
    if (width <= 0 || height <= 0 || width > 64 || height > 64) {
        set_error(handle, "Destroy-stage textures larger than 64x64 are unsupported on GLES2 mediump devices");
        return 0;
    }
    if (!handle->renderer.prepare_crumbling_atlas(
            handle->hud_renderer.shared_entity_atlas_texture(),
            handle->hud_renderer.shared_entity_atlas_width(),
            handle->hud_renderer.shared_entity_atlas_height(), width, height, vertices, vertex_count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_clear_depth_for_hand(PavoGles2Handle* handle) {
    if (!handle || !handle->initialized) {
        set_error(handle, "First-person hand depth clear requires an initialized GLES2 renderer");
        return 0;
    }
    if (!handle->renderer.clear_depth_for_hand()) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_update_lightmap(
    PavoGles2Handle* handle, const std::uint8_t* rgba, std::size_t byte_count) {
    if (!handle || !handle->initialized || !rgba) {
        set_error(handle, "Invalid or uninitialized GLES2 lightmap update");
        return 0;
    }
    if (!handle->renderer.update_lightmap(rgba, byte_count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_update_atlas_layer(
    PavoGles2Handle* handle,
    std::uint32_t layer,
    const std::uint8_t* rgba,
    std::size_t byte_count) {
    if (!handle || !handle->initialized || !rgba) {
        set_error(handle, "Invalid or uninitialized GLES2 atlas update");
        return 0;
    }
    if (!handle->renderer.update_atlas_layer(layer, rgba, byte_count)) {
        set_error(handle, handle->renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_weather(
    PavoGles2Handle* handle, const PavoGles2WeatherVertex* vertices, std::size_t vertex_count) {
    if (!handle || !handle->initialized || (vertex_count && !vertices) ||
        (vertex_count && (!handle->hud_renderer.shared_entity_atlas_texture() || !handle->renderer.lightmap_texture()))) {
        set_error(handle, "Weather preparation requires initialized GLES2 world, shared entity atlas and lightmap resources");
        return 0;
    }
    if (!handle->weather_renderer.prepare(vertices, vertex_count)) {
        set_error(handle, handle->weather_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_weather(
    PavoGles2Handle* handle, const float mvp[16],
    const float fog_color[4], const float fog_range[4]) {
    if (!handle || !handle->initialized || !handle->hud_renderer.shared_entity_atlas_texture() ||
        !handle->renderer.lightmap_texture()) {
        set_error(handle, "Weather draw requires the live shared entity atlas and terrain lightmap");
        return 0;
    }
    if (!handle->weather_renderer.draw(
            handle->hud_renderer.shared_entity_atlas_texture(), handle->hud_renderer.shared_entity_atlas_width(),
            handle->hud_renderer.shared_entity_atlas_height(), handle->renderer.lightmap_texture(),
            mvp, fog_color, fog_range)) {
        set_error(handle, handle->weather_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_clouds(
    PavoGles2Handle* handle, const PavoGles2CloudVertex* vertices, std::size_t vertex_count) {
    if (!handle || !handle->initialized || (vertex_count && !vertices)) {
        set_error(handle, "Cloud preparation requires an initialized GLES2 world and valid vertices");
        return 0;
    }
    if (!handle->cloud_renderer.prepare(vertices, vertex_count)) {
        set_error(handle, handle->cloud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_clouds(
    PavoGles2Handle* handle, const float mvp[16], const float offset[3],
    const float colors[16], const float white_uv[2], float cloud_fog_end) {
    if (!handle || !handle->initialized || !handle->hud_renderer.shared_entity_atlas_texture()) {
        set_error(handle, "Cloud draw requires the live shared HudAtlas");
        return 0;
    }
    if (!handle->cloud_renderer.draw(handle->hud_renderer.shared_entity_atlas_texture(),
                                     mvp, offset, colors, white_uv, cloud_fog_end)) {
        set_error(handle, handle->cloud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_prepare_stars(
    PavoGles2Handle* handle, const float* xyz, std::size_t vertex_count) {
    if (!handle || !handle->initialized) { set_error(handle, "GLES2 stars require initialized backend"); return 0; }
    if (!handle->stars_renderer.prepare(xyz, vertex_count)) {
        set_error(handle, handle->stars_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_stars(
    PavoGles2Handle* handle, const float clip_from_sky[16], float brightness) {
    if (!handle || !handle->initialized || !clip_from_sky) {
        set_error(handle, "Invalid GLES2 stars frame");
        return 0;
    }
    if (!handle->stars_renderer.draw(clip_from_sky, brightness)) {
        set_error(handle, handle->stars_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_hud_initialize(
    PavoGles2Handle* handle,
    const std::uint8_t* atlas_rgba, int atlas_width, int atlas_height,
    const std::uint8_t* glint_rgba, int glint_width, int glint_height,
    const std::uint8_t* glint_armor_rgba, int glint_armor_width, int glint_armor_height) {
    if (!handle || !atlas_rgba || !glint_rgba) {
        set_error(handle, "Invalid GLES2 HUD initialization arguments");
        return 0;
    }
    if (!handle->hud_renderer.initialize(atlas_rgba, atlas_width, atlas_height,
                                         glint_rgba, glint_width, glint_height,
                                         glint_armor_rgba, glint_armor_width, glint_armor_height)) {
        set_error(handle, handle->hud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_upload_hud_patches(
    PavoGles2Handle* handle, const PavoGles2HudPatch* patches, std::size_t patch_count) {
    if (!handle || (patch_count && !patches)) {
        set_error(handle, "Invalid GLES2 HUD atlas patch arguments");
        return 0;
    }
    if (!handle->hud_renderer.upload_patches(patches, patch_count)) {
        set_error(handle, handle->hud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_hud(
    PavoGles2Handle* handle,
    float gui_width, float gui_height, float scale, float glint_alpha,
    const float end_portal[12],
    const PavoGles2HudVertex* vertices, std::size_t vertex_count,
    const PavoGles2HudRun* runs, std::size_t run_count,
    const PavoGles2HudPatch* patches, std::size_t patch_count,
    int framebuffer_width, int framebuffer_height) {
    if (!handle || !end_portal || (vertex_count && !vertices) ||
        (run_count && !runs) || (patch_count && !patches)) {
        set_error(handle, "Invalid GLES2 HUD frame arguments");
        return 0;
    }
    pavo::Gles2HudFrame frame{};
    frame.gui_width = gui_width;
    frame.gui_height = gui_height;
    frame.scale = scale;
    frame.glint_alpha = glint_alpha;
    std::copy(end_portal, end_portal + 12, frame.end_portal);
    frame.vertices = vertices;
    frame.vertex_count = vertex_count;
    frame.runs = runs;
    frame.run_count = run_count;
    frame.patches = patches;
    frame.patch_count = patch_count;
    if (!handle->hud_renderer.draw(frame, framebuffer_width, framebuffer_height)) {
        set_error(handle, handle->hud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" int pavo_gles2_draw_screen_quads(
    PavoGles2Handle* handle,
    const PavoGles2ScreenQuad* quads, std::size_t quad_count,
    int framebuffer_width, int framebuffer_height) {
    if (!handle || (quad_count && !quads)) {
        set_error(handle, "Invalid GLES2 screen-effects frame arguments");
        return 0;
    }
    if (!handle->hud_renderer.draw_screen_quads(
            quads, quad_count, framebuffer_width, framebuffer_height)) {
        set_error(handle, handle->hud_renderer.last_error());
        return 0;
    }
    handle->error.clear();
    return 1;
}

extern "C" void pavo_gles2_hud_release(PavoGles2Handle* handle) {
    if (!handle) return;
    handle->hud_renderer.release();
}

extern "C" const char* pavo_gles2_last_error(const PavoGles2Handle* handle) {
    if (!handle) return "GLES2 bridge handle is null";
    if (!handle->error.empty()) return handle->error.c_str();
    const char* outline_error = handle->entity_outline_renderer.last_error();
    if (outline_error && outline_error[0] != '\0') return outline_error;
    return handle->renderer.last_error();
}
