#include "gles2_entity_outline_contract.h"

#include <cassert>
#include <cstddef>
#include <limits>

namespace {

struct HostVertex {
    float position[3];
    float uv[2];
};

void test_target_budget_and_overflow_boundaries() {
    pavo::Gles2EntityOutlineSize size;
    assert(pavo::gles2_entity_outline_size(1366, 768, &size));
    assert(size.width == 1366 && size.height == 768);
    assert(size.pixels == 1366ull * 768ull);
    assert(size.bytes_per_target == size.pixels * 4ull);
    assert(pavo::gles2_entity_outline_size(2048, 2048, &size));
    assert(size.bytes_per_target == pavo::kEntityOutlineMaxTargetBytes);
    assert(!pavo::gles2_entity_outline_size(2049, 2048, &size));
    assert(!pavo::gles2_entity_outline_size(4097, 1, &size));
    assert(!pavo::gles2_entity_outline_size(0, 1, &size));
    assert(!pavo::gles2_entity_outline_size(1, -1, &size));
    assert(!pavo::gles2_entity_outline_size(1, 1, nullptr));
}

void test_complete_quad_and_bounded_vertex_contract() {
    HostVertex quad[4] = {
        {{-1.0f, 0.0f, 2.0f}, {0.0f, 0.0f}},
        {{ 1.0f, 0.0f, 2.0f}, {1.0f, 0.0f}},
        {{ 1.0f, 2.0f, 2.0f}, {1.0f, 1.0f}},
        {{-1.0f, 2.0f, 2.0f}, {0.0f, 1.0f}},
    };
    assert(pavo::gles2_entity_outline_vertices_valid(quad, 4));
    assert(pavo::gles2_entity_outline_vertices_valid<HostVertex>(nullptr, 0));
    assert(!pavo::gles2_entity_outline_vertices_valid(quad, 3));
    assert(!pavo::gles2_entity_outline_vertices_valid<HostVertex>(nullptr, 4));
    assert(!pavo::gles2_entity_outline_vertices_valid(
        quad, pavo::kEntityOutlineMaxVertices + 4u));

    quad[2].position[1] = std::numeric_limits<float>::quiet_NaN();
    assert(!pavo::gles2_entity_outline_vertices_valid(quad, 4));
    quad[2].position[1] = 2.0f;
    quad[1].uv[0] = std::numeric_limits<float>::infinity();
    assert(!pavo::gles2_entity_outline_vertices_valid(quad, 4));
}

void test_matrix_requires_all_finite_elements() {
    float matrix[16] = {};
    assert(pavo::gles2_entity_outline_matrix_valid(matrix));
    assert(!pavo::gles2_entity_outline_matrix_valid(nullptr));
    matrix[15] = std::numeric_limits<float>::quiet_NaN();
    assert(!pavo::gles2_entity_outline_matrix_valid(matrix));
}

}  // namespace

int main() {
    test_target_budget_and_overflow_boundaries();
    test_complete_quad_and_bounded_vertex_contract();
    test_matrix_requires_all_finite_elements();
    return 0;
}
