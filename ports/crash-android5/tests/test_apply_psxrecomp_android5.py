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
                """  if (!g_gl_active && !g_vk_active) {
#ifdef _WIN32
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif
  }
    if (!sdl_renderer) {
#ifdef _WIN32
        SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif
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


if __name__ == "__main__":
    unittest.main()
