#pragma once

#include "gles2_terrain_renderer.h"

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace pavo {

struct Gles2TerrainAtlasLayout {
    std::size_t source_bytes = 0;
    std::size_t width = 0;
    std::size_t height = 0;
    std::size_t columns = 0;
    std::size_t rows = 0;
    std::size_t packed_bytes = 0;
};

bool calculate_gles2_terrain_atlas_layout(std::size_t pixel_bytes,
                                          std::size_t layer_count, int sprite_size,
                                          int max_texture_size,
                                          Gles2TerrainAtlasLayout* layout,
                                          std::string* error = nullptr);

struct HorizonTerrainVertex {
    float position[3];
    std::uint16_t uv[2];
    std::uint16_t layer;
    std::uint16_t light;
    std::uint32_t color;
};

static_assert(offsetof(HorizonTerrainVertex, position) == 0);
static_assert(offsetof(HorizonTerrainVertex, uv) == 12);
static_assert(offsetof(HorizonTerrainVertex, layer) == 16);
static_assert(offsetof(HorizonTerrainVertex, light) == 18);
static_assert(offsetof(HorizonTerrainVertex, color) == 20);
static_assert(sizeof(HorizonTerrainVertex) == 24);

struct Gles2TerrainAtlas {
    std::vector<std::uint8_t> pixels;
    int width = 0;
    int height = 0;
    int columns = 0;
    int sprite_size = 0;
    int cell_size = 0;
    std::size_t layer_count = 0;
};

bool build_gles2_terrain_atlas(const std::uint8_t* layer_major_rgba,
                               std::size_t pixel_bytes, std::size_t layer_count, int sprite_size,
                               int max_texture_size, Gles2TerrainAtlas* atlas,
                               std::string* error = nullptr);

bool convert_horizon_terrain_vertices(const HorizonTerrainVertex* source,
                                      std::size_t vertex_count,
                                      const Gles2TerrainAtlas& atlas,
                                      float uv_steps,
                                      std::vector<Gles2TerrainVertex>* output,
                                      std::string* error = nullptr);

bool upload_horizon_section(Gles2TerrainRenderer* renderer,
                            const std::int32_t key[3],
                            const HorizonTerrainVertex* solid, std::size_t solid_count,
                            const HorizonTerrainVertex* translucent,
                            std::size_t translucent_count,
                            const Gles2TerrainAtlas& atlas, float uv_steps,
                            std::string* error = nullptr);

bool upload_horizon_lod(Gles2TerrainRenderer* renderer,
                        const std::int32_t key[3],
                        const HorizonTerrainVertex* solid, std::size_t solid_count,
                        const HorizonTerrainVertex* translucent,
                        std::size_t translucent_count,
                        const Gles2TerrainAtlas& atlas,
                        std::string* error = nullptr);

bool upload_horizon_section_with_ranges(
    Gles2TerrainRenderer* renderer, const std::int32_t key[3],
    const HorizonTerrainVertex* solid, std::size_t solid_count,
    const HorizonTerrainVertex* translucent, std::size_t translucent_count,
    const std::uint32_t* first_count_pairs, std::size_t range_count,
    const Gles2TerrainAtlas& atlas, float uv_steps,
    std::string* error = nullptr);

}  // namespace pavo
