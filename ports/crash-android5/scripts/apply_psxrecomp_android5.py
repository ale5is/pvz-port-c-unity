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
old_android_log_includes = """#include <cstdio>
"""
new_android_log_includes = """#include <cstdio>
#if defined(__ANDROID__)
#include <fcntl.h>
#include <unistd.h>
#endif
"""
if main_source.count(old_android_log_includes) != 1:
    raise SystemExit(
        f"expected one cstdio include for Android log redirection, found {main_source.count(old_android_log_includes)}"
    )
main_source = main_source.replace(old_android_log_includes, new_android_log_includes, 1)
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

# SDLActivity loads libmain.so from Android's read-only nativeLibraryDir. The
# framework normally anchors every writable sidecar (settings, BIOS/disc cache,
# memory cards, saves) beside argv[0], which is not writable on Android. Use
# SDL's per-app writable preference directory instead, and fail closed rather
# than silently falling back to the APK's native library directory.
old_exe_dir = """static std::filesystem::path exe_dir_from_argv(const char* argv0) {
    namespace fs = std::filesystem;
    std::error_code ec;
    fs::path exe_dir;"""
new_exe_dir = """static std::filesystem::path exe_dir_from_argv(const char* argv0) {
    namespace fs = std::filesystem;
    std::error_code ec;
#ifdef __ANDROID__
    char* android_pref_path = SDL_GetPrefPath("Pavo", "Crash3");
    if (!android_pref_path || !android_pref_path[0]) {
        if (android_pref_path) SDL_free(android_pref_path);
        throw std::runtime_error("SDL_GetPrefPath failed; refusing to use read-only APK library directory");
    }
    fs::path android_writable_dir(android_pref_path);
    SDL_free(android_pref_path);
    return android_writable_dir;
#endif
    fs::path exe_dir;"""
if main_source.count(old_exe_dir) != 1:
    raise SystemExit(
        f"expected one executable-directory resolver, found {main_source.count(old_exe_dir)}"
    )
main_source = main_source.replace(old_exe_dir, new_exe_dir, 1)

# Preserve native diagnostics across Android process crashes. BootstrapActivity
# writes RUNTIME-IN-PROGRESS.txt before launching SDLActivity; this redirects
# the runtime's existing stdout/stderr diagnostics into the same writable
# preference directory so the next bootstrap can export the failure report.
old_main_entry = """int main(int argc, char** argv) {
    psx_disc_warning_set("");
"""
new_main_entry = """int main(int argc, char** argv) {
    psx_disc_warning_set("");
#ifdef __ANDROID__
    struct AndroidRuntimeMarkerCleanup {
        std::filesystem::path marker;
        bool clean = false;
        ~AndroidRuntimeMarkerCleanup() {
            if (clean) {
                std::error_code error;
                std::filesystem::remove(marker, error);
            }
        }
    } android_marker_cleanup;
    try {
        const auto android_log_dir = exe_dir_from_argv(argv[0]);
        android_marker_cleanup.marker = android_log_dir / "RUNTIME-IN-PROGRESS.txt";
        const std::string android_log_path =
            (android_log_dir / "Crash3-runtime.log").string();
        const int log_fd = open(android_log_path.c_str(),
            O_CREAT | O_WRONLY | O_TRUNC | O_CLOEXEC, 0600);
        if (log_fd >= 0) {
            (void)dup2(log_fd, STDOUT_FILENO);
            (void)dup2(log_fd, STDERR_FILENO);
            close(log_fd);
        }
    } catch (const std::exception& error) {
        std::fprintf(stderr, "Crash3 runtime log setup failed: %s\\n", error.what());
    }
#endif
"""
if main_source.count(old_main_entry) != 1:
    raise SystemExit(
        f"expected one runtime main entry for Android log redirection, found {main_source.count(old_main_entry)}"
    )
main_source = main_source.replace(old_main_entry, new_main_entry, 1)

old_clean_exit = """    psx_lobby_disconnect();
    SDL_Quit();
    return 0;
}"""
new_clean_exit = """    psx_lobby_disconnect();
    SDL_Quit();
#ifdef __ANDROID__
    android_marker_cleanup.clean = true;
#endif
    return 0;
}"""
if main_source.count(old_clean_exit) != 1:
    raise SystemExit(
        f"expected one successful native main exit for marker cleanup, found {main_source.count(old_clean_exit)}"
    )
main_source = main_source.replace(old_clean_exit, new_clean_exit, 1)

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
    "presentation, API-21-compatible monotonic DMA timing, writable SDL "
    "per-app storage, and post-helper libmain.so output naming."
)
