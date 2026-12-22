#!/usr/bin/env python3
"""Apply the pinned PSXRecomp Android 5.1 host integration deterministically."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: apply_psxrecomp_android5.py PATH_TO_PSXRECOMP")

root = Path(sys.argv[1])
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
        set_target_properties(${target} PROPERTIES OUTPUT_NAME main)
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

if source.count(old_target) != 1:
    raise SystemExit(f"expected one runtime target block, found {source.count(old_target)}")
if source.count(old_link) != 1:
    raise SystemExit(f"expected one platform link block, found {source.count(old_link)}")

source = source.replace(old_target, new_target, 1)
source = source.replace(old_link, new_link, 1)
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
cmake.write_text(source, encoding="utf-8")
main_cpp.write_text(main_source, encoding="utf-8")
dma_cpp.write_text(dma_source, encoding="utf-8")
print("Applied Android shared libmain.so target, NDK system links, explicit SDL GLES2 presentation, and API-21-compatible monotonic DMA timing.")
