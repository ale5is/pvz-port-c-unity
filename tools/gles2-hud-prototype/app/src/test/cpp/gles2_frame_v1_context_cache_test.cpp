#include "horizon_gles2_bridge.h"

#include <array>
#include <cassert>
#include <cstdint>

using namespace pavo::gles2::abi_v1;

namespace {

struct Fixture {
    std::array<std::uint8_t, 16> light_bytes{};
    std::array<PavoFrameFieldV1, kFieldCount> source_fields{};
    PavoGles2FrameV1 descriptor{};
    std::array<PavoGles2FrameFieldViewV1, kFieldCount> views{};
    FrameEntityDecodeContextV1 prepared{};

    Fixture() {
        source_fields[43] = PavoFrameFieldV1{
            44u, kExpectedValueTypes[44u],
            PavoSliceV1{light_bytes.data(), 1u, 16u, 0u, 16u},
        };
        descriptor = PavoGles2FrameV1{
            sizeof(PavoGles2FrameV1), kAbiVersion, 7u, 1234u,
            640u, 480u, kFieldCount, 0u, source_fields.data(),
        };
        views[43] = PavoGles2FrameFieldViewV1{
            44u, kExpectedValueTypes[44u], 1u, 16u, 0u, 16u, light_bytes.data(),
        };
        prepared.dynamic_light_count = 1u;
        prepared.dynamic_lights[0] = {{1.0f, 2.0f, 3.0f, 12.0f}};
        prepared.validated_entity_field_mask = std::uint64_t{1} << 39u;
        prepared.atlas_width = 512u;
        prepared.atlas_height = 256u;
        prepared.has_end_portal = true;
        prepared.has_crumbling = true;
        prepared.has_energy_swirl = true;
        // Simulate the full preflight result. The cache must retain only the
        // decoded light values and the three scalar identity components.
        prepared.descriptor = &descriptor;
        prepared.frame_id = descriptor.frame_id;
        prepared.window_generation = descriptor.window_generation;
        prepared.bound_to_frame = true;
        prepared.dispatch_validated = true;
    }
};

void test_successful_preflight_context_is_reused_without_borrowed_pointers() {
    Fixture fixture;
    FrameEntityDecodeContextCacheV1 cache;
    assert(cache.store(&fixture.descriptor, fixture.descriptor.frame_id,
        fixture.descriptor.window_generation, fixture.views.data(), kFieldCount,
        fixture.prepared));

    const auto* first = cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount);
    const auto* second = cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount);
    assert(first && second == first);
    auto relocated_views = fixture.views;
    assert(relocated_views.data() != fixture.views.data());
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        relocated_views.data(), kFieldCount) == first);
    assert(first->dynamic_light_count == 1u);
    assert(first->dynamic_lights[0][0] == 1.0f);
    assert(first->dynamic_lights[0][3] == 12.0f);
    assert(first->validated_entity_field_mask == (std::uint64_t{1} << 39u));
    assert(first->atlas_width == 512u && first->atlas_height == 256u);
    assert(first->has_end_portal && first->has_crumbling && first->has_energy_swirl);
    assert(first->dispatch_validated);
    assert(first->descriptor == nullptr);
    assert(first->frame_id == 0u);
    assert(first->window_generation == 0u);
    assert(!first->bound_to_frame);
}

void test_cache_rejects_descriptor_frame_and_generation_mismatches() {
    Fixture fixture;
    FrameEntityDecodeContextCacheV1 cache;
    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));

    auto other_descriptor = fixture.descriptor;
    assert(cache.get(&other_descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);

    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));
    assert(cache.get(&fixture.descriptor, 1235u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);

    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));
    assert(cache.get(&fixture.descriptor, 1234u, 8u,
        fixture.views.data(), kFieldCount) == nullptr);

    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));
    fixture.descriptor.frame_id = 1235u;
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);
    fixture.descriptor.frame_id = 1234u;
    fixture.descriptor.window_generation = 8u;
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);
}

void test_cache_rejects_field44_table_mismatch_and_can_be_invalidated() {
    Fixture fixture;
    FrameEntityDecodeContextCacheV1 cache;
    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));

    auto mismatched_views = fixture.views;
    std::array<std::uint8_t, 16> other_light_bytes{};
    mismatched_views[43].data = other_light_bytes.data();
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        mismatched_views.data(), kFieldCount) == nullptr);
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);

    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));
    mismatched_views = fixture.views;
    ++mismatched_views[43].element_count;
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        mismatched_views.data(), kFieldCount) == nullptr);

    cache.invalidate();
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);
}

void test_failed_replacement_preflight_cannot_leave_previous_context_valid() {
    Fixture fixture;
    FrameEntityDecodeContextCacheV1 cache;
    assert(cache.store(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));

    // store() invalidates before validating a replacement, so a malformed
    // descriptor cannot leave the prior frame's context available to draws.
    assert(!cache.store(nullptr, 1235u, 7u,
        fixture.views.data(), kFieldCount, fixture.prepared));
    assert(cache.get(&fixture.descriptor, 1234u, 7u,
        fixture.views.data(), kFieldCount) == nullptr);
}

} // namespace

int main() {
    test_successful_preflight_context_is_reused_without_borrowed_pointers();
    test_cache_rejects_descriptor_frame_and_generation_mismatches();
    test_cache_rejects_field44_table_mismatch_and_can_be_invalidated();
    test_failed_replacement_preflight_cannot_leave_previous_context_valid();
    return 0;
}
