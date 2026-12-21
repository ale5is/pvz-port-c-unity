#include <atomic>
#include <cstdint>
#include <filesystem>
#include <string_view>
#include <thread>

static_assert(__cplusplus >= 202002L, "the Android target must compile C++20");

int crash5_armv7_cxx20_smoke()
{
  std::atomic<std::uint64_t> frame_count{0};
  const std::filesystem::path save_path{"memcards/card0.mcd"};
  constexpr std::string_view game_name{"Crash Bandicoot"};
  frame_count.fetch_add(game_name.size(), std::memory_order_relaxed);
  return save_path.empty() ? 1 : static_cast<int>(frame_count.load());
}
