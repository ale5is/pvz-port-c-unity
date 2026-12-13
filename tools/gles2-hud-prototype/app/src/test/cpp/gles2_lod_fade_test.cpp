#include "gles2_lod_fade.h"
#include "gles2_mesh_bounds.h"
#include "gles2_hud_runs.h"

#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <limits>

int main() {
    using Fade = pavo::Gles2LodFade;
    const auto start = Fade::TimePoint{};
    const auto at = [start](std::chrono::milliseconds ms) { return start + ms; };

    assert(Fade::fade_in(start, 3, at(std::chrono::milliseconds(0))) == 1u + 3u * 129u + 1u);
    assert(Fade::level(Fade::fade_in(start, 10, at(std::chrono::milliseconds(300)))) == 10u);
    assert(Fade::step(Fade::fade_in(start, 10, at(std::chrono::milliseconds(300)))) == 33u);
    assert(Fade::fade_in(start, 10, at(std::chrono::milliseconds(599))) == 0u);
    assert(Fade::fade_in(start, 10, at(std::chrono::milliseconds(600))) == 0u);
    assert(Fade::fade_in(at(std::chrono::milliseconds(100)), 2, start) ==
           1u + 2u * 129u + 1u);
    assert(Fade::fade_in(start, 23, at(std::chrono::milliseconds(100))) == 0u);

    assert(Fade::fade_out(start, 3, at(std::chrono::milliseconds(0))) ==
           1u + 3u * 129u + 65u);
    const auto middle_out = Fade::fade_out(start, 3, at(std::chrono::milliseconds(300)));
    assert(Fade::level(middle_out) == 3u);
    assert(Fade::step(middle_out) == 97u);
    assert(Fade::is_fade_out(middle_out));
    assert(Fade::step(Fade::fade_out(start, 3, at(std::chrono::milliseconds(700)))) == 128u);
    assert(Fade::kHeld == 65u);
    assert(Fade::kDurationMicroseconds == 600000u);
    assert(Fade::progress(start, at(std::chrono::milliseconds(599))) == 63u);

    // The ordered matrix must contain every threshold exactly once and wrap
    // cleanly for negative/large screen-cell coordinates.
    bool seen_bayer[16] = {};
    for (std::uint32_t y = 0; y < 4; ++y) {
        for (std::uint32_t x = 0; x < 4; ++x) {
            const auto value = Fade::bayer_value(x, y);
            assert(value < 16u);
            assert(!seen_bayer[value]);
            seen_bayer[value] = true;
            assert(Fade::bayer_value(x + 4u, y + 4u) == value);
            assert(Fade::bayer_threshold(x, y) > 0.0f);
            assert(Fade::bayer_threshold(x, y) < 1.0f);
        }
    }
    assert(Fade::column_hash(0, 0) == 0u);
    assert(Fade::column_start(0, 0) == 0.0f);
    assert(Fade::column_hash(12, -7) == Fade::column_hash(12, -7));
    assert(Fade::column_hash(12, -7) != Fade::column_hash(13, -7));
    assert(Fade::column_hash(-1, 0) == 3974045178u);
    assert(Fade::column_hash(0, -1) == 4242659764u);
    assert(Fade::column_hash(12, -7) == 1450305759u);
    assert(Fade::column_start(12, -7) == 0.10888671875f);
    assert(Fade::column_start(13, -7) == 0.4638671875f);
    assert(Fade::level(1u + 22u * 129u + 64u) == 22u);
    assert(Fade::step(1u + 22u * 129u + 64u) == 64u);
    assert(Fade::step(1u + 22u * 129u + 65u) == 65u);
    assert(Fade::is_fade_out(1u + 22u * 129u + 128u));
    assert(!Fade::is_fade_out(1u + 22u * 129u + 64u));
    std::uint32_t previous_progress = 0u;
    for (std::int32_t elapsed = 0; elapsed <= 600; elapsed += 10) {
        const auto current = Fade::progress(start, at(std::chrono::milliseconds(elapsed)));
        assert(current >= previous_progress);
        assert(current <= Fade::kSteps);
        previous_progress = current;
    }
    assert(previous_progress == Fade::kSteps);
    for (std::uint32_t level = 0; level <= Fade::kMaximumLevel; ++level) {
        const auto code = Fade::fade_out(start, static_cast<std::uint8_t>(level),
                                         at(std::chrono::milliseconds(600)));
        assert(Fade::level(code) == level);
        assert(Fade::step(code) == 128u);
    }
    assert(Fade::progress(start, at(std::chrono::milliseconds(600))) == 64u);
    assert(Fade::progress(at(std::chrono::milliseconds(100)), start) == 0u);
    assert(Fade::fade_in(start, 0, at(std::chrono::milliseconds(0))) == 2u);
    assert(Fade::fade_in(start, 22, at(std::chrono::milliseconds(300))) ==
           1u + 22u * 129u + 33u);
    assert(Fade::fade_in(start, 22, at(std::chrono::milliseconds(600))) == 0u);
    assert(Fade::fade_in(start, 23, at(std::chrono::milliseconds(0))) == 0u);
    assert(Fade::fade_out(start, 22, at(std::chrono::milliseconds(600))) ==
           1u + 22u * 129u + 128u);
    assert(Fade::is_fade_out(Fade::fade_out(start, 0, at(std::chrono::milliseconds(0)))));
    assert(!Fade::is_fade_out(Fade::fade_in(start, 0, at(std::chrono::milliseconds(0)))));

    struct TestVertex { float position[3]; };

    const float identity[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };
    const float zero_origin[3] = {0.0f, 0.0f, 0.0f};
    const float outside_origin[3] = {4.0f, 0.0f, 0.0f};
    TestVertex solid[2]{};
    TestVertex translucent[1]{};
    solid[0].position[1] = -64.0f;
    solid[1].position[1] = 100.0f;
    translucent[0].position[1] = 120.0f;
    assert(std::abs(pavo::gles2_terrain_mesh_center_y(
        solid, 2, translucent, 1, 8.0f) - 28.0f) < 0.001f);

    const auto bounds = pavo::gles2_terrain_mesh_bounds(solid, 2, translucent, 1);
    assert(bounds.valid);
    assert(bounds.minimum[1] == -64.0f);
    assert(bounds.maximum[1] == 120.0f);
    assert(pavo::gles2_aabb_intersects_clip(identity, zero_origin, bounds));
    assert(!pavo::gles2_aabb_intersects_clip(identity, outside_origin, bounds));

    TestVertex clip_cube[8]{};
    const float corners[8][3] = {
        {-0.25f, -0.25f, -0.25f}, {0.25f, -0.25f, -0.25f},
        {-0.25f, 0.25f, -0.25f}, {0.25f, 0.25f, -0.25f},
        {-0.25f, -0.25f, 0.25f}, {0.25f, -0.25f, 0.25f},
        {-0.25f, 0.25f, 0.25f}, {0.25f, 0.25f, 0.25f}
    };
    for (int i = 0; i < 8; ++i) {
        for (int axis = 0; axis < 3; ++axis) clip_cube[i].position[axis] = corners[i][axis];
    }
    const auto cube_bounds = pavo::gles2_terrain_mesh_bounds(
        clip_cube, 8, static_cast<const TestVertex*>(nullptr), 0);
    const float outside[6][3] = {
        {-2.0f, 0.0f, 0.0f}, {2.0f, 0.0f, 0.0f},
        {0.0f, -2.0f, 0.0f}, {0.0f, 2.0f, 0.0f},
        {0.0f, 0.0f, -2.0f}, {0.0f, 0.0f, 2.0f}
    };
    for (const auto& position : outside) {
        assert(!pavo::gles2_aabb_intersects_clip(identity, position, cube_bounds));
    }
    const float touching_origin[3] = {0.8f, 0.0f, 0.0f};
    assert(pavo::gles2_aabb_intersects_clip(identity, touching_origin, cube_bounds));
    const float translated_identity[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        -3.0f, 0.0f, 0.0f, 1.0f
    };
    assert(!pavo::gles2_aabb_intersects_clip(translated_identity, zero_origin, cube_bounds));
    const auto empty_bounds = pavo::gles2_terrain_mesh_bounds(
        static_cast<const TestVertex*>(nullptr), 0,
        static_cast<const TestVertex*>(nullptr), 0);
    assert(!empty_bounds.valid);
    assert(pavo::gles2_aabb_intersects_clip(identity, outside_origin, empty_bounds));
    assert(pavo::gles2_terrain_mesh_center_y(static_cast<const TestVertex*>(nullptr), 0,
           static_cast<const TestVertex*>(nullptr), 0, 8.0f) == 8.0f);

    const double large_world_origin[3] = {1600000000.0, 64.0, 1600000000.0};
    const double large_camera_position[3] = {1599999984.0, 64.0, 1600000000.0};
    float relative_origin[3] = {};
    assert(pavo::gles2_camera_relative_origin(
        large_world_origin, large_camera_position, relative_origin));
    assert(relative_origin[0] == 16.0f);
    assert(relative_origin[1] == 0.0f);
    assert(relative_origin[2] == 0.0f);

    const double beyond_float_range[3] = {
        static_cast<double>(std::numeric_limits<float>::max()) * 2.0, 0.0, 0.0
    };
    const double zero_camera[3] = {0.0, 0.0, 0.0};
    assert(!pavo::gles2_camera_relative_origin(
        beyond_float_range, zero_camera, relative_origin));

    const double overflowing_origin[3] = {
        std::numeric_limits<double>::max(), 0.0, 0.0
    };
    const double overflowing_camera[3] = {
        -std::numeric_limits<double>::max(), 0.0, 0.0
    };
    assert(!pavo::gles2_camera_relative_origin(
        overflowing_origin, overflowing_camera, relative_origin));

    const double non_finite_origin[3] = {
        std::numeric_limits<double>::quiet_NaN(), 0.0, 0.0
    };
    assert(!pavo::gles2_camera_relative_origin(
        non_finite_origin, zero_camera, relative_origin));

    struct TestHudRun {
        std::uint32_t first_vertex;
        std::uint32_t vertex_count;
    };
    const TestHudRun complete_hud_runs[] = {{0, 6}, {6, 6}};
    assert(pavo::gles2_hud_runs_cover_vertices(complete_hud_runs, 2, 12));
    const TestHudRun gapped_hud_runs[] = {{0, 3}, {6, 6}};
    assert(!pavo::gles2_hud_runs_cover_vertices(gapped_hud_runs, 2, 12));
    const TestHudRun overlapping_hud_runs[] = {{0, 6}, {3, 6}};
    assert(!pavo::gles2_hud_runs_cover_vertices(overlapping_hud_runs, 2, 9));
    const TestHudRun incomplete_hud_runs[] = {{0, 6}};
    assert(!pavo::gles2_hud_runs_cover_vertices(incomplete_hud_runs, 1, 9));
    const TestHudRun empty_hud_run[] = {{0, 0}};
    assert(!pavo::gles2_hud_runs_cover_vertices(empty_hud_run, 1, 0));
    const TestHudRun partial_triangle_hud_run[] = {{0, 4}};
    assert(!pavo::gles2_hud_runs_cover_vertices(partial_triangle_hud_run, 1, 4));
    assert(!pavo::gles2_hud_runs_cover_vertices(
        static_cast<const TestHudRun*>(nullptr), 1, 3));
    return 0;
}
