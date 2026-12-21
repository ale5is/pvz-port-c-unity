#include "gles2_end_portal_contract.h"

#include <array>
#include <cassert>
#include <cmath>
#include <limits>

int main() {
    using namespace pavo::gles2_end_portal;

    // Vanilla portal layers are integer indices 1..16. Reducing the
    // upstream angle modulo 360 before radians is exactly periodic and keeps
    // mediump GLES2 intermediates bounded.
    constexpr double pi_over_180 = 0.01745329251994329576923690768489;
    for (int layer = 1; layer <= 16; ++layer) {
        const double vanilla_degrees =
            (static_cast<double>(layer * layer * 4321 + layer * 9)) * 2.0;
        const double reduced_degrees = std::fmod(
            static_cast<double>(layer * layer * 2 + layer * 18), 360.0);
        assert(std::fabs(std::cos(vanilla_degrees * pi_over_180) -
                         std::cos(reduced_degrees * pi_over_180)) < 1e-9);
        assert(std::fabs(std::sin(vanilla_degrees * pi_over_180) -
                         std::sin(reduced_degrees * pi_over_180)) < 1e-9);
        assert(reduced_degrees >= 0.0 && reduced_degrees < 360.0);
    }

    const std::array<float, 8> sprites{{
        0.125f, 0.25f, 0.03125f, 0.03125f,
        0.5f, 0.75f, 0.0625f, 0.0625f,
    }};
    assert(valid_sprites(sprites.data()));
    assert(!valid_sprites(nullptr));
    auto invalid = sprites;
    invalid[2] = 0.0f;
    assert(!valid_sprites(invalid.data()));
    invalid = sprites;
    invalid[4] = std::numeric_limits<float>::quiet_NaN();
    assert(!valid_sprites(invalid.data()));
    invalid = sprites;
    invalid[5] = 0.99f;
    invalid[7] = 0.02f;
    assert(!valid_sprites(invalid.data()));

    assert(valid_time(0.0f));
    assert(valid_time(0.5f));
    assert(valid_time(1.0f));
    assert(!valid_time(-0.001f));
    assert(!valid_time(1.001f));
    assert(!valid_time(std::numeric_limits<float>::infinity()));

    assert(layer_count(9.0f) == 15);
    assert(layer_count(10.0f) == 16);
    assert(layer_count(8.0f) == 0);
    assert(layer_count(11.0f) == 0);

    const Vec4 projected{0.8f, 1.2f, 0.0f, 2.0f};
    const Vec2 uv = sample_uv(sprites.data(), projected);
    assert(std::fabs(uv.x - 0.1375f) < 0.000001f);
    assert(std::fabs(uv.y - 0.26875f) < 0.000001f);

    const Vec4 point{0.4f, 0.6f, 0.0f, 2.0f};
    const Vec4 layer1 = portal_layer(point, 1.0f, 0.5f);
    const Vec4 layer15 = portal_layer(point, 15.0f, 0.5f);
    const Vec4 layer16 = portal_layer(point, 16.0f, 0.5f);
    assert(std::isfinite(layer1.x) && std::isfinite(layer1.y));
    assert(std::isfinite(layer15.x) && std::isfinite(layer15.y));
    assert(std::isfinite(layer16.x) && std::isfinite(layer16.y));
    assert(std::fabs(layer16.x - 1.3017873f) < 0.0001f);
    assert(std::fabs(layer16.y - 10.2490560f) < 0.0001f);
    assert(std::fabs(layer15.x - layer16.x) > 0.0001f ||
           std::fabs(layer15.y - layer16.y) > 0.0001f);
    assert(layer16.z == point.z && layer16.w == point.w);
    return 0;
}
