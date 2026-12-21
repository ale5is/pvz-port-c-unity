#pragma once

#include <cstddef>
#include <cstdint>

namespace pavo {

// `visible_keys` is a lexicographically sorted Rust `Vec<[i32; 3]>` passed
// through the C ABI. Search without allocating on the EGL owner thread.
inline bool section_key_is_visible(const std::int32_t (*visible_keys)[3],
                                   std::size_t visible_key_count,
                                   const std::int32_t key[3]) noexcept {
    if (!key || (visible_key_count != 0 && !visible_keys)) return false;
    std::size_t low = 0;
    std::size_t high = visible_key_count;
    while (low < high) {
        const std::size_t middle = low + (high - low) / 2;
        const std::int32_t* candidate = visible_keys[middle];
        const bool less = candidate[0] < key[0] ||
            (candidate[0] == key[0] && candidate[1] < key[1]) ||
            (candidate[0] == key[0] && candidate[1] == key[1] && candidate[2] < key[2]);
        if (less) low = middle + 1;
        else high = middle;
    }
    if (low >= visible_key_count) return false;
    const std::int32_t* candidate = visible_keys[low];
    return candidate[0] == key[0] && candidate[1] == key[1] && candidate[2] == key[2];
}

} // namespace pavo
