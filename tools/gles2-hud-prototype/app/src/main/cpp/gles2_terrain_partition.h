#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>
#include <vector>

namespace pavo {

enum class TerrainSectionDrawMode : std::uint8_t {
    LegacyAll,
    SplitOpaqueCutout,
    CombinedOpaqueCutout,
};

// Horizon only separates stable, resident opaque/cutout sections when no far
// LOD is visible. A section in either LOD fade direction is submitted as one
// Part::All batch during the cutout phase; visible LODs disable the split for
// every section. Keep that policy pure so host tests can exercise every case.
inline constexpr TerrainSectionDrawMode terrain_section_draw_mode(
    bool partitioned, std::uint32_t fade_code, bool has_visible_lods) noexcept {
    if (!partitioned) return TerrainSectionDrawMode::LegacyAll;
    if (fade_code != 0 || has_visible_lods) {
        return TerrainSectionDrawMode::CombinedOpaqueCutout;
    }
    return TerrainSectionDrawMode::SplitOpaqueCutout;
}

// Inspect the CPU mesh without allocating another full-size vertex array.
// `opaque_prefix_vertices` is measured in source vertices, not quads.
template <typename Vertex, typename IsOpaque, typename IsValid>
bool inspect_terrain_partition(const Vertex* source, std::size_t count,
                               std::size_t vertices_per_quad,
                               IsOpaque is_opaque, IsValid is_valid,
                               std::size_t* opaque_prefix_vertices,
                               bool* grouped) {
    if (!opaque_prefix_vertices || !grouped || vertices_per_quad == 0 ||
        (count != 0 && !source) || count % vertices_per_quad != 0) return false;
    *opaque_prefix_vertices = 0;
    *grouped = true;
    bool seen_cutout = false;
    for (std::size_t first = 0; first < count; first += vertices_per_quad) {
        const bool opaque = is_opaque(source[first]);
        if (!is_valid(source[first])) return false;
        for (std::size_t i = 1; i < vertices_per_quad; ++i) {
            if (!is_valid(source[first + i]) || is_opaque(source[first + i]) != opaque) return false;
        }
        if (opaque) {
            if (seen_cutout) {
                *grouped = false;
            } else {
                *opaque_prefix_vertices += vertices_per_quad;
            }
        } else {
            seen_cutout = true;
        }
    }
    return true;
}

// The Horizon solid mesh is a triangle list (six vertices per source quad).
// Its opaque marker is constant over each quad. Keep the original order inside
// each part; if the source is interleaved, retain one ordered fallback batch.
template <typename Vertex>
bool partition_terrain_solid(const Vertex* source, std::size_t count,
                             std::vector<Vertex>* opaque,
                             std::vector<Vertex>* cutout,
                             bool* partitioned) {
    if (!opaque || !cutout || !partitioned || (count != 0 && !source) || count % 6 != 0) {
        return false;
    }
    opaque->clear();
    cutout->clear();
    *partitioned = false;
    std::size_t opaque_count = 0;
    bool grouped = false;
    if (!inspect_terrain_partition(source, count, 6,
            [](const Vertex& vertex) { return vertex.opaque_layer == 1.0f; },
            [](const Vertex& vertex) { return vertex.opaque_layer == 0.0f || vertex.opaque_layer == 1.0f; },
            &opaque_count, &grouped)) return false;
    if (!grouped) {
        try {
            if (count != 0) opaque->assign(source, source + count);
            cutout->clear();
            return true;
        } catch (const std::bad_alloc&) {
            return false;
        } catch (const std::length_error&) {
            return false;
        }
    }
    try {
        opaque->reserve(opaque_count);
        cutout->reserve(count - opaque_count);
        if (opaque_count != 0) opaque->insert(opaque->end(), source, source + opaque_count);
        if (count != opaque_count) {
            cutout->insert(cutout->end(), source + opaque_count, source + count);
        }
    } catch (const std::bad_alloc&) {
        opaque->clear();
        cutout->clear();
        return false;
    } catch (const std::length_error&) {
        opaque->clear();
        cutout->clear();
        return false;
    }
    *partitioned = true;
    return true;
}

// Input ranges use offsets in the original combined triangle list. The caller
// supplies opaque_count in triangle vertices; cutout offsets are rebased for
// the cutout VBO. A range may never straddle the partition boundary.
inline bool partition_terrain_ranges(const std::uint32_t* first_count_pairs,
                                     std::size_t range_count,
                                     std::size_t solid_count,
                                     std::size_t opaque_count,
                                     bool partitioned,
                                     std::vector<std::pair<std::uint32_t, std::uint32_t>>* opaque_ranges,
                                     std::vector<std::pair<std::uint32_t, std::uint32_t>>* cutout_ranges) {
    if (!opaque_ranges || !cutout_ranges || (range_count != 0 && !first_count_pairs) ||
        range_count > std::numeric_limits<std::size_t>::max() / 2 ||
        solid_count > std::numeric_limits<std::uint32_t>::max() ||
        solid_count % 3 != 0 || opaque_count > solid_count ||
        opaque_count > std::numeric_limits<std::uint32_t>::max() || opaque_count % 6 != 0) {
        return false;
    }
    opaque_ranges->clear();
    cutout_ranges->clear();
    std::uint64_t previous_end = 0;
    try {
        opaque_ranges->reserve(range_count);
        cutout_ranges->reserve(range_count);
        for (std::size_t i = 0; i < range_count; ++i) {
            const std::uint64_t first = first_count_pairs[i * 2];
            const std::uint64_t count = first_count_pairs[i * 2 + 1];
            const std::uint64_t end = first + count;
            if (count == 0 || first % 6 != 0 || count % 6 != 0 || end < first ||
                end > solid_count || end > std::numeric_limits<std::uint32_t>::max() ||
                (i != 0 && first < previous_end) ||
                first > std::numeric_limits<std::uint32_t>::max() ||
                count > std::numeric_limits<std::uint32_t>::max()) return false;
            previous_end = end;
            if (!partitioned || end <= opaque_count) {
                opaque_ranges->emplace_back(static_cast<std::uint32_t>(first),
                                            static_cast<std::uint32_t>(count));
            } else if (first >= opaque_count) {
                cutout_ranges->emplace_back(static_cast<std::uint32_t>(first - opaque_count),
                                            static_cast<std::uint32_t>(count));
            } else {
                return false;
            }
        }
    } catch (const std::bad_alloc&) {
        opaque_ranges->clear();
        cutout_ranges->clear();
        return false;
    } catch (const std::length_error&) {
        opaque_ranges->clear();
        cutout_ranges->clear();
        return false;
    }
    return true;
}

}  // namespace pavo
