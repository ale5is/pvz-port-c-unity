#!/usr/bin/env python3
"""Apply the pinned PSXRecomp Android 5.1 host integration deterministically."""
from pathlib import Path
import sys

if len(sys.argv) != 3:
    raise SystemExit(
        "usage: apply_psxrecomp_android5.py PATH_TO_PSXRECOMP PATH_TO_CRASH3_GAME"
    )

root = Path(sys.argv[1])
game_root = Path(sys.argv[2])
cmake = root / "runtime" / "runtime.cmake"
source = cmake.read_text(encoding="utf-8")

old_target = """    add_executable(${target}
        ${PSXRECOMP_RUNTIME_SOURCES}
        ${mode_source}
        ${generated_sources}
        ${PSXRT_EXTRAS_SOURCES}
    )"""
new_target = """    if(ANDROID)
        add_library(${target} SHARED
            ${PSXRECOMP_RUNTIME_SOURCES}
            ${mode_source}
            ${generated_sources}
            ${PSXRT_EXTRAS_SOURCES}
        )
    else()
        add_executable(${target}
            ${PSXRECOMP_RUNTIME_SOURCES}
            ${mode_source}
            ${generated_sources}
            ${PSXRT_EXTRAS_SOURCES}
        )
    endif()"""

old_link = "    if(WIN32 OR MINGW)"
new_link = """    if(ANDROID)
        find_package(Threads REQUIRED)
        target_link_libraries(${target} PRIVATE android log EGL GLESv2 Threads::Threads ${CMAKE_DL_LIBS})
    elseif(WIN32 OR MINGW)"""

old_sdl_libraries = """        set(SDL_SHARED OFF CACHE BOOL "Build SDL3 shared library" FORCE)
        set(SDL_STATIC ON CACHE BOOL "Build SDL3 static library" FORCE)"""
new_sdl_libraries = """        if(ANDROID)
            # SDLActivity loads SDL3 before the app's libmain.so. Keep SDL3
            # as a separate shared object on Android instead of embedding
            # the static target into main and leaving JNI without SDL3.so.
            set(SDL_SHARED ON CACHE BOOL "Build SDL3 shared library for SDLActivity" FORCE)
            set(SDL_STATIC OFF CACHE BOOL "Do not build duplicate static SDL3 on Android" FORCE)
        else()
            set(SDL_SHARED OFF CACHE BOOL "Build SDL3 shared library" FORCE)
            set(SDL_STATIC ON CACHE BOOL "Build SDL3 static library" FORCE)
        endif()"""

if source.count(old_target) != 1:
    raise SystemExit(f"expected one runtime target block, found {source.count(old_target)}")
if source.count(old_link) != 1:
    raise SystemExit(f"expected one platform link block, found {source.count(old_link)}")
if source.count(old_sdl_libraries) != 1:
    raise SystemExit(
        f"expected one SDL3 shared/static selection block, found {source.count(old_sdl_libraries)}"
    )

source = source.replace(old_target, new_target, 1)
source = source.replace(old_link, new_link, 1)
source = source.replace(old_sdl_libraries, new_sdl_libraries, 1)
main_cpp = root / "runtime" / "src" / "main.cpp"
main_source = main_cpp.read_text(encoding="utf-8")
dma_cpp = root / "runtime" / "src" / "dma.c"
dma_source = dma_cpp.read_text(encoding="utf-8")

# Android 5.1's bionic predates C11 timespec_get(). clock_gettime() is
# available from API 21 and monotonic time is the correct source for elapsed
# host timing diagnostics.
old_dma_clock = """#else
    struct timespec ts; timespec_get(&ts, TIME_UTC);   /* C11; diagnostics only */
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
#endif"""
new_dma_clock = """#else
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
#endif"""
if dma_source.count(old_dma_clock) != 1:
    raise SystemExit(f"expected one C11 host clock call in dma.c, found {dma_source.count(old_dma_clock)}")
dma_source = dma_source.replace(old_dma_clock, new_dma_clock, 1)

old_present = """  if (!g_gl_active && !g_vk_active) {
#ifdef _WIN32
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif"""
new_present = """  if (!g_gl_active && !g_vk_active) {
#if defined(__ANDROID__)
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengles2");
#elif defined(_WIN32)
    SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif"""
old_netplay = """    if (!sdl_renderer) {
#ifdef _WIN32
        SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif"""
new_netplay = """    if (!sdl_renderer) {
#if defined(__ANDROID__)
        SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengles2");
#elif defined(_WIN32)
        SDL_SetHint(SDL_HINT_RENDER_DRIVER, "opengl");
#endif"""
if main_source.count(old_present) != 1:
    raise SystemExit(f"expected one main software-present renderer block, found {main_source.count(old_present)}")
if main_source.count(old_netplay) != 1:
    raise SystemExit(f"expected one netplay software-present renderer block, found {main_source.count(old_netplay)}")

main_source = main_source.replace(old_present, new_present, 1)
main_source = main_source.replace(old_netplay, new_netplay, 1)

# psxrecomp_add_runtime_target() assigns OUTPUT_NAME from EXE_NAME near the
# end of the framework helper, after the target block above. Setting OUTPUT_NAME
# beside add_library() is therefore overwritten by the game's EXE_NAME. SDL's
# Android activity loads libmain.so, so apply the product override after the
# game helper has returned; this is Android-only and leaves desktop names intact.
game_cmake = game_root / "CMakeLists.txt"
game_source = game_cmake.read_text(encoding="utf-8")
game_anchor = ")\n\n# Stage runtime configs next to the exe for direct build/ launches."
android_output_override = """if(ANDROID)
    set_target_properties(psx-runtime PROPERTIES OUTPUT_NAME main)
endif()"""
if game_source.count(android_output_override) == 0:
    if game_source.count(game_anchor) != 1:
        raise SystemExit(
            "expected one post-runtime-helper config staging anchor in game CMakeLists.txt"
        )
    game_source = game_source.replace(
        game_anchor,
        ")\n\n" + android_output_override + "\n\n# Stage runtime configs next to the exe for direct build/ launches.",
        1,
    )
elif game_source.count(android_output_override) != 1:
    raise SystemExit("expected at most one Android libmain.so output-name override")

cmake.write_text(source, encoding="utf-8")
main_cpp.write_text(main_source, encoding="utf-8")
dma_cpp.write_text(dma_source, encoding="utf-8")
game_cmake.write_text(game_source, encoding="utf-8")
print(
    "Applied Android shared runtime, NDK system links, explicit SDL GLES2 "
    "presentation, API-21-compatible monotonic DMA timing, and post-helper "
    "libmain.so output naming."
)
