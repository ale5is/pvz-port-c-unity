#include "gles2_lightning_batch_contract.h"

#include <array>
#include <cassert>
#include <cstdint>

struct TestVertex {
    float position[3]{};
    float uv[2]{};
    float atlas_origin[2]{};
    float atlas_scale[2]{};
    std::uint8_t color[4]{};
    std::uint8_t emission = 0;
    std::uint8_t material_flags = 0;
    std::uint8_t light[2]{};
    float opaque_layer = 0.0f;
    float entity_tier = 0.0f;
    float glint_uv[2]{};
};

static std::array<TestVertex, 6> valid_lightning() {
    std::array<TestVertex, 6> vertices{};
    for (auto& vertex : vertices) {
        vertex.color[0] = 0x72;
        vertex.color[1] = 0x72;
        vertex.color[2] = 0x7f;
        vertex.color[3] = 0x4c;
        vertex.material_flags = 2;
        vertex.light[0] = 240;
        vertex.light[1] = 240;
        vertex.opaque_layer = 2.0f;
        vertex.entity_tier = 4.0f;
    }
    return vertices;
}

template <typename Mutate>
static void rejects_single_vertex_mutation(Mutate mutate) {
    auto vertices = valid_lightning();
    mutate(vertices[3]);
    assert(gles2_has_vanilla_lightning_tag(vertices.data(), vertices.size()));
    assert(!gles2_is_vanilla_lightning_batch(vertices.data(), vertices.size()));
}

int main() {
    const auto valid = valid_lightning();
    assert(gles2_has_vanilla_lightning_tag(valid.data(), valid.size()));
    assert(gles2_is_vanilla_lightning_batch(valid.data(), valid.size()));

    rejects_single_vertex_mutation([](TestVertex& v) { v.opaque_layer = 0.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.entity_tier = 0.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.material_flags = 0; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.emission = 1; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.color[0] ^= 1; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.color[1] ^= 1; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.color[2] ^= 1; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.color[3] ^= 1; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.light[0] = 239; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.light[1] = 239; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.atlas_origin[0] = 1.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.atlas_origin[1] = 1.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.atlas_scale[0] = 1.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.atlas_scale[1] = 1.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.glint_uv[0] = 1.0f; });
    rejects_single_vertex_mutation([](TestVertex& v) { v.glint_uv[1] = 1.0f; });

    auto mixed = valid_lightning();
    mixed[5].opaque_layer = 0.0f;
    assert(gles2_has_vanilla_lightning_tag(mixed.data(), mixed.size()));
    assert(!gles2_is_vanilla_lightning_batch(mixed.data(), mixed.size()));
    assert(!gles2_is_vanilla_lightning_batch(valid.data(), valid.size() - 1));

    auto ordinary_additive = valid_lightning();
    for (auto& vertex : ordinary_additive) vertex.opaque_layer = 0.0f;
    assert(!gles2_has_vanilla_lightning_tag(ordinary_additive.data(), ordinary_additive.size()));
    assert(!gles2_is_vanilla_lightning_batch(ordinary_additive.data(), ordinary_additive.size()));
    return 0;
}
