#pragma once

#include <cmath>

namespace pavo {

// Horizon's armour-glint scroll clock has two independent repeating phases.
// Keep the large millisecond periods out of GLES2 fragment mediump arithmetic.
inline float normalized_glint_phase(float ticks, float period) noexcept {
    float phase = std::fmod(ticks, period);
    if (phase < 0.0f) phase += period;
    return phase / period;
}

}  // namespace pavo
