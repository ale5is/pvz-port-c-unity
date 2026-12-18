#include "gles2_terrain_partition.h"

#include <cassert>
#include <cstdint>
#include <vector>

struct TestVertex {
    float opaque_layer = 0.0f;
    int source = 0;
};

struct HorizonVertex {
    std::uint16_t layer = 0;
    int source = 0;
};

int main() {
    using namespace pavo;
    assert(terrain_section_draw_mode(false, 0, false) == TerrainSectionDrawMode::LegacyAll);
    assert(terrain_section_draw_mode(true, 0, false) == TerrainSectionDrawMode::SplitOpaqueCutout);
    assert(terrain_section_draw_mode(true, 1, false) == TerrainSectionDrawMode::CombinedOpaqueCutout);
    assert(terrain_section_draw_mode(true, 130, false) == TerrainSectionDrawMode::CombinedOpaqueCutout);
    assert(terrain_section_draw_mode(true, 0, true) == TerrainSectionDrawMode::CombinedOpaqueCutout);

    const TestVertex grouped[] = {
        {1.0f, 0}, {1.0f, 1}, {1.0f, 2}, {1.0f, 3}, {1.0f, 4}, {1.0f, 5},
        {0.0f, 6}, {0.0f, 7}, {0.0f, 8}, {0.0f, 9}, {0.0f, 10}, {0.0f, 11},
    };
    std::vector<TestVertex> opaque;
    std::vector<TestVertex> cutout;
    bool partitioned = false;
    assert(partition_terrain_solid(grouped, 12, &opaque, &cutout, &partitioned));
    assert(partitioned);
    assert(opaque.size() == 6 && cutout.size() == 6);
    assert(opaque.front().source == 0 && cutout.front().source == 6);

    const HorizonVertex horizon_grouped[] = {
        {0x8000u, 0}, {0x8000u, 1}, {0x8000u, 2}, {0x8000u, 3},
        {0x0000u, 4}, {0x0000u, 5}, {0x0000u, 6}, {0x0000u, 7},
    };
    std::size_t opaque_prefix = 0;
    bool horizon_grouped_ok = false;
    assert(inspect_terrain_partition(horizon_grouped, 8, 4,
        [](const HorizonVertex& vertex) { return (vertex.layer & 0x8000u) != 0; },
        [](const HorizonVertex&) { return true; }, &opaque_prefix, &horizon_grouped_ok));
    assert(horizon_grouped_ok && opaque_prefix == 4);

    const std::uint32_t ranges[] = {0, 6, 6, 6};
    std::vector<std::pair<std::uint32_t, std::uint32_t>> opaque_ranges;
    std::vector<std::pair<std::uint32_t, std::uint32_t>> cutout_ranges;
    assert(partition_terrain_ranges(ranges, 2, 12, 6, true,
                                   &opaque_ranges, &cutout_ranges));
    assert(opaque_ranges.size() == 1 && opaque_ranges[0] == std::make_pair(0u, 6u));
    assert(cutout_ranges.size() == 1 && cutout_ranges[0] == std::make_pair(0u, 6u));

    assert(partition_terrain_ranges(ranges, 2, 12, 12, false,
                                   &opaque_ranges, &cutout_ranges));
    assert(opaque_ranges.size() == 2 && opaque_ranges[0] == std::make_pair(0u, 6u));
    assert(opaque_ranges[1] == std::make_pair(6u, 6u) && cutout_ranges.empty());

    const std::uint32_t crossing[] = {3, 6};
    assert(!partition_terrain_ranges(crossing, 1, 12, 6, true,
                                    &opaque_ranges, &cutout_ranges));
    const std::uint32_t partial_quad[] = {0, 3};
    assert(!partition_terrain_ranges(partial_quad, 1, 12, 6, true,
                                    &opaque_ranges, &cutout_ranges));

    const TestVertex interleaved[] = {
        {1.0f, 0}, {1.0f, 1}, {1.0f, 2}, {1.0f, 3}, {1.0f, 4}, {1.0f, 5},
        {0.0f, 6}, {0.0f, 7}, {0.0f, 8}, {0.0f, 9}, {0.0f, 10}, {0.0f, 11},
        {1.0f, 12}, {1.0f, 13}, {1.0f, 14}, {1.0f, 15}, {1.0f, 16}, {1.0f, 17},
    };
    assert(partition_terrain_solid(interleaved, 18, &opaque, &cutout, &partitioned));
    assert(!partitioned);
    assert(opaque.size() == 18 && cutout.empty());
    assert(opaque[12].source == 12);

    const HorizonVertex horizon_interleaved[] = {
        {0x8000u, 0}, {0x8000u, 1}, {0x8000u, 2}, {0x8000u, 3},
        {0x0000u, 4}, {0x0000u, 5}, {0x0000u, 6}, {0x0000u, 7},
        {0x8000u, 8}, {0x8000u, 9}, {0x8000u, 10}, {0x8000u, 11},
    };
    assert(inspect_terrain_partition(horizon_interleaved, 12, 4,
        [](const HorizonVertex& vertex) { return (vertex.layer & 0x8000u) != 0; },
        [](const HorizonVertex&) { return true; }, &opaque_prefix, &horizon_grouped_ok));
    assert(!horizon_grouped_ok && opaque_prefix == 4);

    const TestVertex mixed_quad[] = {
        {1.0f, 0}, {1.0f, 1}, {0.0f, 2}, {0.0f, 3}, {1.0f, 4}, {1.0f, 5},
    };
    assert(!partition_terrain_solid(mixed_quad, 6, &opaque, &cutout, &partitioned));

    const TestVertex cutout_only[] = {
        {0.0f, 0}, {0.0f, 1}, {0.0f, 2}, {0.0f, 3}, {0.0f, 4}, {0.0f, 5},
    };
    assert(partition_terrain_solid(cutout_only, 6, &opaque, &cutout, &partitioned));
    assert(partitioned && opaque.empty() && cutout.size() == 6);
}
