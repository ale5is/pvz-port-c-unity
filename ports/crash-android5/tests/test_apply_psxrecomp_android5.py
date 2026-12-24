#!/usr/bin/env python3
"""Contract tests for the pinned Crash 3 Android framework integration."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "apply_psxrecomp_android5.py"


class ApplyPsxRecompAndroid5Tests(unittest.TestCase):
    def test_android_output_name_override_follows_game_runtime_helper(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            framework = root / "framework"
            game = root / "game"
            (framework / "runtime" / "src").mkdir(parents=True)
            game.mkdir()
            (framework / "runtime" / "runtime.cmake").write_text(
                """        set(SDL_SHARED OFF CACHE BOOL "Build SDL3 shared library" FORCE)
        set(SDL_STATIC ON CACHE BOOL "Build SDL3 static library" FORCE)
    add_executable(${target}
        ${PSXRECOMP_RUNTIME_SOURCES}
        ${mode_source}
        ${generated_sources}
        ${PSXRT_EXTRAS_SOURCES}
    )
    if(WIN32 OR MINGW)
""",
                encoding="utf-8",
            )
            (framework / "runtime" / "src" / "main.cpp").write_text(
                """#include <cstdio>
#include <filesystem>
#include <stdexcept>
#include <string>
  if (!g_gl_active && !g_vk_active) {
#ifdef _WIN32
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif
  }
    if (!sdl_renderer) {
#ifdef _WIN32
        SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif
    }

static std::filesystem::path exe_dir_from_argv(const char* argv0) {
    namespace fs = std::filesystem;
    std::error_code ec;
    fs::path exe_dir;
    if (exe_dir.empty() && argv0 && argv0[0]) {
        exe_dir = PSXRecompV4::host_absolute(argv0, ec).parent_path();
        if (ec) exe_dir.clear();
    }
    return exe_dir;
}

int main(int argc, char** argv) {
    psx_disc_warning_set("");
    psx_lobby_disconnect();
    SDL_Quit();
    return 0;
}
""",
                encoding="utf-8",
            )
            (framework / "runtime" / "src" / "dma.c").write_text(
                """#else
    struct timespec ts; timespec_get(&ts, TIME_UTC);   /* C11; diagnostics only */
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
#endif
""",
                encoding="utf-8",
            )
            game_cmake = game / "CMakeLists.txt"
            game_cmake.write_text(
                """psxrecomp_add_game_runtime(psx-runtime
    EXE_NAME "Crash_Bandicoot_3__Warped_Recompiled"
    WINDOW_TITLE "Crash Bandicoot 3: Warped Recompiled"
)

# Stage runtime configs next to the exe for direct build/ launches.
""",
                encoding="utf-8",
            )

            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(framework), str(game)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            updated = game_cmake.read_text(encoding="utf-8")
            helper_end = updated.index(")\n\nif(ANDROID)")
            android_override = updated.index(
                'set_target_properties(psx-runtime PROPERTIES OUTPUT_NAME main)'
            )
            self.assertGreater(android_override, helper_end)
            self.assertIn("if(ANDROID)", updated[helper_end:android_override])
            self.assertIn(
                'EXE_NAME "Crash_Bandicoot_3__Warped_Recompiled"', updated
            )
            self.assertEqual(
                updated.count(
                    'set_target_properties(psx-runtime PROPERTIES OUTPUT_NAME main)'
                ),
                1,
            )
            runtime_cmake = (framework / "runtime" / "runtime.cmake").read_text(
                encoding="utf-8"
            )
            self.assertIn(
                'set(SDL_SHARED ON CACHE BOOL "Build SDL3 shared library for SDLActivity" FORCE)',
                runtime_cmake,
            )
            self.assertIn(
                'set(SDL_STATIC OFF CACHE BOOL "Do not build duplicate static SDL3 on Android" FORCE)',
                runtime_cmake,
            )
            self.assertIn(
                'else()\n'
                '            set(SDL_SHARED OFF CACHE BOOL "Build SDL3 shared library" FORCE)\n'
                '            set(SDL_STATIC ON CACHE BOOL "Build SDL3 static library" FORCE)\n'
                '        endif()',
                runtime_cmake,
            )
            main_source = (
                framework / "runtime" / "src" / "main.cpp"
            ).read_text(encoding="utf-8")
            self.assertIn(
                'SDL_GetPrefPath("Pavo", "Crash3")', main_source
            )
            self.assertIn("SDL_free(android_pref_path);", main_source)
            self.assertIn(
                "throw std::runtime_error(\"SDL_GetPrefPath failed; refusing to use read-only APK library directory\")",
                main_source,
            )
            android_path = main_source.index("#ifdef __ANDROID__", main_source.index("exe_dir_from_argv"))
            desktop_fallback = main_source.index("if (exe_dir.empty() && argv0", android_path)
            self.assertLess(android_path, desktop_fallback)
            self.assertIn("#include <fcntl.h>", main_source)
            self.assertIn("#include <unistd.h>", main_source)
            self.assertIn('Crash3-runtime.log', main_source)
            self.assertIn("O_TRUNC | O_CLOEXEC", main_source)
            self.assertIn("dup2(log_fd, STDOUT_FILENO)", main_source)
            self.assertIn("dup2(log_fd, STDERR_FILENO)", main_source)
            self.assertIn('RUNTIME-IN-PROGRESS.txt', main_source)
            self.assertIn("std::filesystem::remove(marker, error)", main_source)
            self.assertIn("AndroidRuntimeMarkerCleanup", main_source)
            self.assertIn("bool clean = false", main_source)
            self.assertIn("android_marker_cleanup.clean = true", main_source)


if __name__ == "__main__":
    unittest.main()
