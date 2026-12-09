#include "gles2_glint_phase.h"

#include <cassert>
#include <cmath>
#include <limits>

int main() {
    using pavo::normalized_glint_phase;
    const auto near = [](float actual, float expected) {
        assert(std::isfinite(actual));
        assert(std::fabs(actual - expected) < 0.00001f);
    };

    // The two vanilla armour-glint transforms have different scroll periods.
    near(normalized_glint_phase(0.0f, 110000.0f), 0.0f);
    near(normalized_glint_phase(55000.0f, 110000.0f), 0.5f);
    near(normalized_glint_phase(275000.0f, 110000.0f), 0.5f);
    near(normalized_glint_phase(-55000.0f, 110000.0f), 0.5f);
    near(normalized_glint_phase(330000.0f, 110000.0f), 0.0f);
    near(normalized_glint_phase(-330000.0f, 110000.0f), 0.0f);

    near(normalized_glint_phase(0.0f, 30000.0f), 0.0f);
    near(normalized_glint_phase(7500.0f, 30000.0f), 0.25f);
    near(normalized_glint_phase(22500.0f, 30000.0f), 0.75f);
    near(normalized_glint_phase(-7500.0f, 30000.0f), 0.75f);
    near(normalized_glint_phase(330000.0f, 30000.0f), 0.0f);
    near(normalized_glint_phase(-330000.0f, 30000.0f), 0.0f);
    const float tiny_negative = std::numeric_limits<float>::denorm_min();
    const float near_one = normalized_glint_phase(-tiny_negative, 110000.0f);
    assert(near_one > 0.0f && near_one < 1.0f);

    // Both independent offsets repeat together at the upstream 330000ms cycle.
    for (float ticks = -660000.0f; ticks <= 660000.0f; ticks += 13750.0f) {
        const float u = normalized_glint_phase(ticks, 110000.0f);
        const float v = normalized_glint_phase(ticks, 30000.0f);
        assert(u >= 0.0f && u < 1.0f);
        assert(v >= 0.0f && v < 1.0f);
        near(u, normalized_glint_phase(ticks + 330000.0f, 110000.0f));
        near(v, normalized_glint_phase(ticks + 330000.0f, 30000.0f));
    }
    return 0;
}
