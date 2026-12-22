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
cmake.write_text(source, encoding="utf-8")
print("Applied Android shared libmain.so target and NDK system links.")
