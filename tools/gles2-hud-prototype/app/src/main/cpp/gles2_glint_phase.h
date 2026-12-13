#pragma once

#include <cmath>

namespace pavo {

// Horizon's armour-glint scroll clock has two independent repeating phases.
// Keep the large millisecond periods out of GLES2 fragment mediump arithmetic.
inline float normalized_glint_phase(float ticks, float period) noexcept {
    double phase = std::fmod(static_cast<double>(ticks), static_cast<double>(period));
    if (phase < 0.0) phase += static_cast<double>(period);
    const float normalized = static_cast<float>(phase / static_cast<double>(period));
    // A tiny negative clock can round to exactly 1.0f when converted back
    // to float. Keep the repeating texture coordinate strictly below one.
    return normalized >= 1.0f ? std::nextafter(1.0f, 0.0f) : normalized;
}

}  // namespace pavo
