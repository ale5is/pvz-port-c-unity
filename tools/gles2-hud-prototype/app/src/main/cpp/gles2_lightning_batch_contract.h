#pragma once

#include <algorithm>
#include <cstddef>

// Pure, host-testable contract for the one Frame v1 lightning material that
// shares the native additive entity draw. Vertex is intentionally templated so
// this header does not require EGL/GLES headers in its unit test.
template <typename Vertex>
inline bool gles2_has_vanilla_lightning_tag(const Vertex* vertices,
                                            std::size_t count) noexcept {
    if (!vertices || count == 0) return false;
    return std::any_of(vertices, vertices + count, [](const Vertex& vertex) {
        return vertex.opaque_layer == 2.0f && vertex.entity_tier == 4.0f &&
               vertex.color[3] == 0x4c;
    });
}

template <typename Vertex>
inline bool gles2_is_vanilla_lightning_batch(const Vertex* vertices,
                                             std::size_t count) noexcept {
    if (!vertices || count == 0 || count % 6 != 0) return false;
    return std::all_of(vertices, vertices + count, [](const Vertex& vertex) {
        return vertex.opaque_layer == 2.0f && vertex.entity_tier == 4.0f &&
               vertex.material_flags == 2 && vertex.emission == 0 &&
               vertex.color[0] == 0x72 && vertex.color[1] == 0x72 &&
               vertex.color[2] == 0x7f && vertex.color[3] == 0x4c &&
               vertex.light[0] == 240 && vertex.light[1] == 240 &&
               vertex.atlas_origin[0] == 0.0f && vertex.atlas_origin[1] == 0.0f &&
               vertex.atlas_scale[0] == 0.0f && vertex.atlas_scale[1] == 0.0f &&
               vertex.glint_uv[0] == 0.0f && vertex.glint_uv[1] == 0.0f;
    });
}
