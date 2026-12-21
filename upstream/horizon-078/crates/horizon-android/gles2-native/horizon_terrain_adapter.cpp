#include "horizon_terrain_adapter.h"
#include "gles2_terrain_partition.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>

namespace pavo {
namespace {

void set_error(std::string* error, const char* message) {
    if (error) *error = message;
}

bool checked_product(std::size_t a, std::size_t b, std::size_t* result) {
    if (a != 0 && b > std::numeric_limits<std::size_t>::max() / a) return false;
    *result = a * b;
    return true;
}

bool convert_horizon_solid_batches(
    const HorizonTerrainVertex* source, std::size_t count,
    const Gles2TerrainAtlas& atlas, float uv_steps,
    bool allow_partition,
    std::vector<Gles2TerrainVertex>* opaque,
    std::vector<Gles2TerrainVertex>* cutout,
    bool* partitioned, std::string* error) {
    if (!opaque || !cutout || !partitioned) {
        set_error(error, "Horizon solid terrain partition requires output batches");
        return false;
    }
    if ((count != 0 && !source) || count % 4 != 0) {
        set_error(error, "Horizon solid terrain must contain complete four-vertex quads");
        return false;
    }
    constexpr std::uint16_t kOpaqueLayerBit = 0x8000u;
    std::size_t opaque_vertices = 0;
    bool grouped = false;
    if (!inspect_terrain_partition(source, count, 4,
            [kOpaqueLayerBit](const HorizonTerrainVertex& vertex) {
                return (vertex.layer & kOpaqueLayerBit) != 0;
            },
            [](const HorizonTerrainVertex&) { return true; },
            &opaque_vertices, &grouped)) {
        set_error(error, "Horizon solid terrain contains inconsistent per-quad opaque-layer markers");
        return false;
    }
    if (allow_partition && !grouped) {
        set_error(error, "Pinned mesher marked solid terrain partitionable but its opaque/cutout quads are not grouped");
        return false;
    }
    if (!allow_partition) {
        if (!convert_horizon_terrain_vertices(source, count, atlas, uv_steps, opaque, error)) {
            return false;
        }
        cutout->clear();
        *partitioned = false;
        return true;
    }
    if (!convert_horizon_terrain_vertices(source, opaque_vertices, atlas, uv_steps, opaque, error) ||
        !convert_horizon_terrain_vertices(source ? source + opaque_vertices : nullptr,
                                          count - opaque_vertices, atlas, uv_steps, cutout, error)) {
        return false;
    }
    *partitioned = true;
    return true;
}

bool pack_partitioned_ranges(
    const std::uint32_t* first_count_pairs, std::size_t range_count,
    std::size_t solid_count, std::size_t opaque_count, bool partitioned,
    std::vector<std::uint32_t>* opaque_ranges,
    std::vector<std::uint32_t>* cutout_ranges, std::string* error) {
    if (!opaque_ranges || !cutout_ranges) {
        set_error(error, "Horizon solid range partition requires output arrays");
        return false;
    }
    std::vector<std::pair<std::uint32_t, std::uint32_t>> opaque_pairs;
    std::vector<std::pair<std::uint32_t, std::uint32_t>> cutout_pairs;
    if (!partition_terrain_ranges(first_count_pairs, range_count, solid_count, opaque_count,
                                  partitioned, &opaque_pairs, &cutout_pairs)) {
        set_error(error, "Horizon solid side ranges cross or exceed the opaque/cutout partition");
        return false;
    }
    try {
        opaque_ranges->clear();
        cutout_ranges->clear();
        opaque_ranges->reserve(opaque_pairs.size() * 2);
        cutout_ranges->reserve(cutout_pairs.size() * 2);
        for (const auto& range : opaque_pairs) {
            opaque_ranges->push_back(range.first);
            opaque_ranges->push_back(range.second);
        }
        for (const auto& range : cutout_pairs) {
            cutout_ranges->push_back(range.first);
            cutout_ranges->push_back(range.second);
        }
    } catch (const std::bad_alloc&) {
        set_error(error, "Not enough memory to pack partitioned Horizon solid side ranges");
        return false;
    } catch (const std::length_error&) {
        set_error(error, "Partitioned Horizon solid side ranges exceed the vector allocation limit");
        return false;
    }
    return true;
}

}  // namespace

bool calculate_gles2_terrain_atlas_layout(std::size_t pixel_bytes,
                                          std::size_t layer_count, int sprite_size,
                                          int max_texture_size,
                                          Gles2TerrainAtlasLayout* layout,
                                          std::string* error) {
    if (!layout || layer_count == 0 || sprite_size <= 0 || max_texture_size <= 0) {
        set_error(error, "Invalid sprite atlas dimensions or layout output");
        return false;
    }
    if (layer_count > 32768) {
        set_error(error, "Sprite layer count exceeds TerrainVertex's 15-bit layer index");
        return false;
    }

    const std::size_t side = static_cast<std::size_t>(sprite_size);
    std::size_t layer_bytes = 0;
    std::size_t source_bytes = 0;
    if (!checked_product(side, side, &layer_bytes) ||
        !checked_product(layer_bytes, 4, &layer_bytes) ||
        !checked_product(layer_bytes, layer_count, &source_bytes) ||
        source_bytes > static_cast<std::size_t>(std::numeric_limits<std::ptrdiff_t>::max())) {
        set_error(error, "Sprite atlas source size overflows size_t");
        return false;
    }
    if (pixel_bytes < source_bytes) {
        set_error(error, "Sprite pixel buffer is shorter than the declared layer count");
        return false;
    }

    constexpr std::size_t gutter = 1;
    const std::size_t cell = side + gutter * 2;
    if (cell > static_cast<std::size_t>(max_texture_size)) {
        set_error(error, "Sprite plus filtering gutter exceeds GL_MAX_TEXTURE_SIZE");
        return false;
    }
    const std::size_t max_columns = static_cast<std::size_t>(max_texture_size) / cell;
    const std::size_t ideal_columns =
        static_cast<std::size_t>(std::ceil(std::sqrt(static_cast<double>(layer_count))));
    const std::size_t columns = std::min(max_columns, std::max<std::size_t>(1, ideal_columns));
    const std::size_t rows = (layer_count + columns - 1) / columns;
    std::size_t width = 0;
    std::size_t height = 0;
    std::size_t packed_bytes = 0;
    if (!checked_product(columns, cell, &width) ||
        !checked_product(rows, cell, &height) ||
        width > static_cast<std::size_t>(max_texture_size) ||
        height > static_cast<std::size_t>(max_texture_size) ||
        width > static_cast<std::size_t>(std::numeric_limits<int>::max()) ||
        height > static_cast<std::size_t>(std::numeric_limits<int>::max()) ||
        !checked_product(width, height, &packed_bytes) ||
        !checked_product(packed_bytes, 4, &packed_bytes)) {
        set_error(error, "All sprite layers do not fit in one GLES2 atlas texture");
        return false;
    }
    if (!packed_terrain_atlas_bytes_within_budget(packed_bytes)) {
        set_error(error, "Packed GLES2 terrain atlas exceeds the 2 MiB memory budget");
        return false;
    }

    *layout = Gles2TerrainAtlasLayout{source_bytes, width, height, columns, rows, packed_bytes};
    if (error) error->clear();
    return true;
}

bool build_gles2_terrain_atlas(const std::uint8_t* layer_major_rgba,
                               std::size_t pixel_bytes, std::size_t layer_count, int sprite_size,
                               int max_texture_size, Gles2TerrainAtlas* atlas,
                               std::string* error) {
    if (!atlas || !layer_major_rgba || !atlas->pixels.empty()) {
        set_error(error, "Invalid sprite atlas input or packed atlas replacement is not supported");
        return false;
    }

    const std::size_t side = static_cast<std::size_t>(sprite_size);
    std::size_t layer_bytes = 0;
    if (!checked_product(side, side, &layer_bytes) || !checked_product(layer_bytes, 4, &layer_bytes)) {
        set_error(error, "Sprite atlas source size overflows size_t");
        return false;
    }
    Gles2TerrainAtlasLayout layout{};
    if (!calculate_gles2_terrain_atlas_layout(
            pixel_bytes, layer_count, sprite_size, max_texture_size, &layout, error)) return false;
    constexpr std::size_t gutter = 1;
    const std::size_t cell = side + gutter * 2;

    Gles2TerrainAtlas built;
    try {
        // The exact guttered byte count and 2 MiB cap were checked above,
        // before this first packed CPU allocation or any source copy.
        built.pixels.assign(layout.packed_bytes, 0);
    } catch (const std::bad_alloc&) {
        set_error(error, "Not enough memory to allocate the GLES2 terrain atlas");
        return false;
    } catch (const std::length_error&) {
        set_error(error, "GLES2 terrain atlas exceeds the vector allocation limit");
        return false;
    }
    built.width = static_cast<int>(layout.width);
    built.height = static_cast<int>(layout.height);
    built.columns = static_cast<int>(layout.columns);
    built.sprite_size = sprite_size;
    built.cell_size = static_cast<int>(cell);
    built.layer_count = layer_count;

    for (std::size_t layer = 0; layer < layer_count; ++layer) {
        const std::size_t cell_x = (layer % layout.columns) * cell;
        const std::size_t cell_y = (layer / layout.columns) * cell;
        for (std::size_t row = 0; row < side; ++row) {
            const std::size_t source_offset = layer * layer_bytes + row * side * 4;
            const std::size_t target_offset = ((cell_y + gutter + row) * layout.width + cell_x + gutter) * 4;
            std::memcpy(built.pixels.data() + target_offset - 4,
                        layer_major_rgba + source_offset, 4);
            std::memcpy(built.pixels.data() + target_offset,
                        layer_major_rgba + source_offset, side * 4);
            std::memcpy(built.pixels.data() + target_offset + side * 4,
                        layer_major_rgba + source_offset + (side - 1) * 4, 4);
        }
        const std::size_t row_bytes = cell * 4;
        const std::size_t first_inner = ((cell_y + gutter) * layout.width + cell_x) * 4;
        const std::size_t top = (cell_y * layout.width + cell_x) * 4;
        const std::size_t last_inner = ((cell_y + gutter + side - 1) * layout.width + cell_x) * 4;
        const std::size_t bottom = ((cell_y + cell - 1) * layout.width + cell_x) * 4;
        std::memcpy(built.pixels.data() + top, built.pixels.data() + first_inner, row_bytes);
        std::memcpy(built.pixels.data() + bottom, built.pixels.data() + last_inner, row_bytes);
    }

    *atlas = std::move(built);
    if (error) error->clear();
    return true;
}

bool convert_horizon_terrain_vertices(const HorizonTerrainVertex* source,
                                      std::size_t vertex_count,
                                      const Gles2TerrainAtlas& atlas,
                                      float uv_steps,
                                      std::vector<Gles2TerrainVertex>* output,
                                      std::string* error) {
    if (!output || (vertex_count != 0 && !source) || (vertex_count % 4) != 0 ||
        atlas.width <= 0 || atlas.height <= 0 || atlas.columns <= 0 ||
        atlas.sprite_size <= 0 ||
        atlas.sprite_size > std::numeric_limits<int>::max() - 2 ||
        atlas.cell_size != atlas.sprite_size + 2 ||
        atlas.layer_count == 0 ||
        atlas.width % atlas.cell_size != 0 || atlas.height % atlas.cell_size != 0 ||
        atlas.columns > atlas.width / atlas.cell_size ||
        !std::isfinite(uv_steps) || uv_steps <= 0.0f) {
        set_error(error, "Invalid Horizon quad mesh, atlas, or UV scale");
        return false;
    }

    const std::size_t atlas_columns = static_cast<std::size_t>(atlas.columns);
    const std::size_t atlas_rows = static_cast<std::size_t>(atlas.height / atlas.cell_size);
    if (atlas_rows == 0 ||
        atlas_columns > std::numeric_limits<std::size_t>::max() / atlas_rows ||
        atlas.layer_count > atlas_columns * atlas_rows) {
        set_error(error, "Terrain atlas layer capacity is invalid");
        return false;
    }

    const std::size_t quad_count = vertex_count / 4;
    std::vector<Gles2TerrainVertex> converted;
    if (quad_count > converted.max_size() / 6 ||
        quad_count > output->max_size() / 6) {
        set_error(error, "Expanded Horizon terrain mesh exceeds vector capacity");
        return false;
    }
    try {
        converted.reserve(quad_count * 6);
    } catch (const std::bad_alloc&) {
        set_error(error, "Not enough memory to expand the Horizon terrain mesh");
        return false;
    } catch (const std::length_error&) {
        set_error(error, "Expanded Horizon terrain mesh exceeds the vector allocation limit");
        return false;
    }

    const float atlas_width = static_cast<float>(atlas.width);
    const float atlas_height = static_cast<float>(atlas.height);
    const float sprite_size = static_cast<float>(atlas.sprite_size);

    for (std::size_t quad_index = 0; quad_index < quad_count; ++quad_index) {
        Gles2TerrainVertex quad[4]{};
        for (std::size_t corner = 0; corner < 4; ++corner) {
            const HorizonTerrainVertex& input = source[quad_index * 4 + corner];
            const std::uint16_t sprite_layer = input.layer & 0x7fffu;
            if (static_cast<std::size_t>(sprite_layer) >= atlas.layer_count) {
                set_error(error, "Terrain vertex references a sprite layer absent from the atlas");
                return false;
            }

            Gles2TerrainVertex& vertex = quad[corner];
            if (!std::all_of(input.position, input.position + 3,
                             [](float value) { return std::isfinite(value); })) {
                set_error(error, "Horizon terrain position must contain only finite values");
                return false;
            }
            std::copy(input.position, input.position + 3, vertex.position);
            vertex.uv[0] = static_cast<float>(input.uv[0]) / uv_steps;
            vertex.uv[1] = static_cast<float>(input.uv[1]) / uv_steps;
            if (!std::isfinite(vertex.uv[0]) || !std::isfinite(vertex.uv[1])) {
                set_error(error, "Converted Horizon terrain UV must contain only finite values");
                return false;
            }

            const std::size_t layer = sprite_layer;
            const std::size_t x = (layer % atlas_columns) *
                                  static_cast<std::size_t>(atlas.cell_size) + 1;
            const std::size_t y = (layer / atlas_columns) *
                                  static_cast<std::size_t>(atlas.cell_size) + 1;
            vertex.atlas_origin[0] = static_cast<float>(x) / atlas_width;
            vertex.atlas_origin[1] = static_cast<float>(y) / atlas_height;
            vertex.atlas_scale[0] = sprite_size / atlas_width;
            vertex.atlas_scale[1] = sprite_size / atlas_height;

            const std::uint32_t color = input.color;
            const std::uint8_t alpha_flags = static_cast<std::uint8_t>(color >> 24);
            vertex.color[0] = static_cast<std::uint8_t>(color);
            vertex.color[1] = static_cast<std::uint8_t>(color >> 8);
            vertex.color[2] = static_cast<std::uint8_t>(color >> 16);
            vertex.color[3] = alpha_flags;

            vertex.emission = static_cast<std::uint8_t>(15 - (alpha_flags & 0x0f));
            vertex.material_flags = alpha_flags >> 4;
            vertex.light[0] = static_cast<std::uint8_t>(input.light);
            vertex.light[1] = static_cast<std::uint8_t>(input.light >> 8);
            vertex.opaque_layer = (input.layer & 0x8000u) != 0 ? 1.0f : 0.0f;
        }

        converted.push_back(quad[0]);
        converted.push_back(quad[1]);
        converted.push_back(quad[2]);
        converted.push_back(quad[2]);
        converted.push_back(quad[3]);
        converted.push_back(quad[0]);
    }

    output->swap(converted);
    if (error) error->clear();
    return true;
}

bool upload_horizon_section(Gles2TerrainRenderer* renderer,
                            const std::int32_t key[3],
                            const HorizonTerrainVertex* solid, std::size_t solid_count,
                            const HorizonTerrainVertex* translucent,
                            std::size_t translucent_count,
                            const Gles2TerrainAtlas& atlas, float uv_steps,
                            std::string* error) {
    if (!renderer || !key) {
        set_error(error, "Horizon section upload requires a renderer and section key");
        return false;
    }

    std::vector<Gles2TerrainVertex> converted_opaque;
    std::vector<Gles2TerrainVertex> converted_cutout;
    std::vector<Gles2TerrainVertex> converted_translucent;
    bool partitioned = false;
    if (!convert_horizon_solid_batches(solid, solid_count, atlas, uv_steps, false,
                                       &converted_opaque, &converted_cutout, &partitioned, error)) {
        return false;
    }
    if (!convert_horizon_terrain_vertices(translucent, translucent_count, atlas, uv_steps,
                                          &converted_translucent, error)) {
        return false;
    }

    if (!renderer->upload_section(key,
                                  converted_opaque.data(), converted_opaque.size(),
                                  converted_cutout.data(), converted_cutout.size(),
                                  converted_translucent.data(), converted_translucent.size(),
                                  nullptr, 0, nullptr, 0, partitioned, false)) {
        set_error(error, renderer->last_error());
        return false;
    }
    if (error) error->clear();
    return true;
}


bool upload_horizon_lod(Gles2TerrainRenderer* renderer,
                        const std::int32_t key[3],
                        const HorizonTerrainVertex* solid, std::size_t solid_count,
                        const HorizonTerrainVertex* translucent,
                        std::size_t translucent_count,
                        const Gles2TerrainAtlas& atlas,
                        std::string* error) {
    if (!renderer || !key || key[2] < 0 || key[2] > 22) {
        set_error(error, "Horizon LOD upload requires a renderer and a valid x/z/level key");
        return false;
    }
    // TerrainVertex::tiled packs one UV step per 1/32 block. Sections use
    // UV_STEPS (1/32768), but distant tiles must retain their block-scale
    // repetition or their textures collapse to a tiny fraction of one sprite.
    constexpr float HORIZON_TILED_UV_STEPS = 32.0f;
    std::vector<Gles2TerrainVertex> converted_opaque;
    std::vector<Gles2TerrainVertex> converted_cutout;
    std::vector<Gles2TerrainVertex> converted_translucent;
    bool partitioned = false;
    if (!convert_horizon_solid_batches(solid, solid_count, atlas, HORIZON_TILED_UV_STEPS, false,
                                       &converted_opaque, &converted_cutout, &partitioned, error) ||
        !convert_horizon_terrain_vertices(translucent, translucent_count, atlas, HORIZON_TILED_UV_STEPS,
                                          &converted_translucent, error)) {
        return false;
    }
    if (!renderer->upload_lod(key,
                              converted_opaque.data(), converted_opaque.size(),
                              converted_cutout.data(), converted_cutout.size(),
                              converted_translucent.data(), converted_translucent.size())) {
        set_error(error, renderer->last_error());
        return false;
    }
    if (error) error->clear();
    return true;
}

bool upload_horizon_section_with_ranges(
    Gles2TerrainRenderer* renderer, const std::int32_t key[3],
    const HorizonTerrainVertex* solid, std::size_t solid_count,
    const HorizonTerrainVertex* translucent, std::size_t translucent_count,
    const std::uint32_t* first_count_pairs, std::size_t range_count,
    const Gles2TerrainAtlas& atlas, float uv_steps,
    std::string* error) {
    if (!first_count_pairs || range_count == 0 || first_count_pairs[0] != UINT32_MAX ||
        first_count_pairs[1] > 1u) {
        set_error(error, "Horizon solid side ranges require the pinned mesher partition header");
        return false;
    }
    if (!renderer || !key) {
        set_error(error, "Horizon section upload requires a renderer and section key");
        return false;
    }
    std::vector<Gles2TerrainVertex> converted_opaque;
    std::vector<Gles2TerrainVertex> converted_cutout;
    std::vector<Gles2TerrainVertex> converted_translucent;
    bool partitioned = false;
    const bool allow_partition = first_count_pairs[1] == 1u;
    const std::uint32_t* source_ranges = first_count_pairs + 2;
    const std::size_t source_range_count = range_count - 1;
    if (!convert_horizon_solid_batches(solid, solid_count, atlas, uv_steps, allow_partition,
                                       &converted_opaque, &converted_cutout, &partitioned, error) ||
        !convert_horizon_terrain_vertices(translucent, translucent_count, atlas, uv_steps,
                                          &converted_translucent, error)) {
        return false;
    }
    std::vector<std::uint32_t> opaque_ranges;
    std::vector<std::uint32_t> cutout_ranges;
    if (!pack_partitioned_ranges(source_ranges, source_range_count,
                                 converted_opaque.size() + converted_cutout.size(),
                                 converted_opaque.size(), partitioned,
                                 &opaque_ranges, &cutout_ranges, error)) {
        return false;
    }
    if (!renderer->upload_section(key,
                                  converted_opaque.data(), converted_opaque.size(),
                                  converted_cutout.data(), converted_cutout.size(),
                                  converted_translucent.data(), converted_translucent.size(),
                                  opaque_ranges.data(), opaque_ranges.size() / 2,
                                  cutout_ranges.data(), cutout_ranges.size() / 2,
                                  partitioned, true)) {
        set_error(error, renderer->last_error());
        return false;
    }
    if (error) error->clear();
    return true;
}

}  // namespace pavo
