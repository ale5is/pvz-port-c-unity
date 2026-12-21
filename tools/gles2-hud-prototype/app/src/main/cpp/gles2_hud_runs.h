#pragma once

#include <cstddef>
#include <cstdint>

namespace pavo {

// Horizon's HUD batch is one ordered triangle stream. The Rust adapter expands
// implicit Alpha gaps, so native submission must cover every vertex exactly once.
template <typename Run>
inline bool gles2_hud_runs_cover_vertices(
    const Run* runs, std::size_t run_count, std::size_t vertex_count) noexcept {
    if (run_count && !runs) return false;
    std::size_t next_vertex = 0;
    for (std::size_t index = 0; index < run_count; ++index) {
        const std::size_t first = runs[index].first_vertex;
        const std::size_t count = runs[index].vertex_count;
        if (count == 0 || first != next_vertex || first > vertex_count ||
            count > vertex_count - first || first % 3 != 0 || count % 3 != 0) {
            return false;
        }
        next_vertex = first + count;
    }
    return next_vertex == vertex_count;
}

}  // namespace pavo
