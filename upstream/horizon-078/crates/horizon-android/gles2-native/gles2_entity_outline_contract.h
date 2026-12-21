#pragma once

// Host-testable limits and input checks for the GLES2 entity-outline pass.
// This header deliberately has no GLES or Android dependency.
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace pavo {

constexpr std::size_t kEntityOutlineMaxVertices = 65536u; // 16,384 complete quads.
constexpr std::uint32_t kEntityOutlineMaxDimension = 4096u;
constexpr std::uint64_t kEntityOutlineMaxTargetPixels = 4ull * 1024ull * 1024ull;
constexpr std::uint64_t kEntityOutlineMaxTargetBytes =
    kEntityOutlineMaxTargetPixels * 4ull;

struct Gles2EntityOutlineSize {
    int width = 0;
    int height = 0;
    std::uint64_t pixels = 0;
    std::uint64_t bytes_per_target = 0;
};

inline bool gles2_entity_outline_size(int width, int height,
                                      Gles2EntityOutlineSize* output) noexcept {
    if (!output || width <= 0 || height <= 0 ||
        static_cast<std::uint32_t>(width) > kEntityOutlineMaxDimension ||
        static_cast<std::uint32_t>(height) > kEntityOutlineMaxDimension) {
        return false;
    }
    const std::uint64_t pixels = static_cast<std::uint64_t>(width) *
                                 static_cast<std::uint64_t>(height);
    if (pixels == 0 || pixels > kEntityOutlineMaxTargetPixels) return false;
    output->width = width;
    output->height = height;
    output->pixels = pixels;
    output->bytes_per_target = pixels * 4ull;
    return true;
}

template <typename Vertex>
inline bool gles2_entity_outline_vertices_valid(const Vertex* vertices,
                                                 std::size_t count) noexcept {
    if ((count != 0 && !vertices) || count % 4u != 0u ||
        count > kEntityOutlineMaxVertices) {
        return false;
    }
    for (std::size_t index = 0; index < count; ++index) {
        for (float value : vertices[index].position) {
            if (!std::isfinite(value)) return false;
        }
        for (float value : vertices[index].uv) {
            if (!std::isfinite(value)) return false;
        }
    }
    return true;
}

inline bool gles2_entity_outline_matrix_valid(const float* matrix) noexcept {
    if (!matrix) return false;
    for (std::size_t index = 0; index < 16u; ++index) {
        if (!std::isfinite(matrix[index])) return false;
    }
    return true;
}

}  // namespace pavo
