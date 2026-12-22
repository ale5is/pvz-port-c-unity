#!/usr/bin/env python3
"""Apply Crash 3's Android 5.1 product settings to a pinned checkout."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: apply_crash3_android5_config.py PATH_TO_CRASH3_PROJECT")

root = Path(sys.argv[1])
cmake = root / "CMakeLists.txt"
config = root / "game.toml"
cmake_text = cmake.read_text(encoding="utf-8")
config_text = config.read_text(encoding="utf-8")

old = """set(PSX_RECOMP_UI ON CACHE BOOL "Shared launcher" FORCE)
set(PSX_DEBUG_TOOLS OFF CACHE BOOL "Production build")
set(PSX_STATIC_RUNTIME ON CACHE BOOL "Portable runtime" FORCE)
set(PSX_ENABLE_VULKAN ON CACHE BOOL "Vulkan renderer" FORCE)
set(PSX_NETPLAY OFF CACHE BOOL "Accepted offline release" FORCE)
set(PSX_SETUP_WIZARD ON CACHE BOOL "First-run setup" FORCE)"""
new = """if(ANDROID)
    # Android 5.1 / Mali-450 uses the CPU PS1 rasterizer and SDL GLES2 presenter.
    set(PSX_RECOMP_UI OFF CACHE BOOL "Android native activity UI" FORCE)
    set(PSX_DEBUG_TOOLS OFF CACHE BOOL "Android production build" FORCE)
    set(PSX_STATIC_RUNTIME ON CACHE BOOL "Android static C++ runtime" FORCE)
    set(PSX_ENABLE_VULKAN OFF CACHE BOOL "No Vulkan on GLES2 target" FORCE)
    set(PSX_NETPLAY OFF CACHE BOOL "Android offline build" FORCE)
    set(PSX_SETUP_WIZARD OFF CACHE BOOL "Android native setup" FORCE)
else()
    set(PSX_RECOMP_UI ON CACHE BOOL "Shared launcher" FORCE)
    set(PSX_DEBUG_TOOLS OFF CACHE BOOL "Production build")
    set(PSX_STATIC_RUNTIME ON CACHE BOOL "Portable runtime" FORCE)
    set(PSX_ENABLE_VULKAN ON CACHE BOOL "Vulkan renderer" FORCE)
    set(PSX_NETPLAY OFF CACHE BOOL "Accepted offline release" FORCE)
    set(PSX_SETUP_WIZARD ON CACHE BOOL "First-run setup" FORCE)
endif()"""
if cmake_text.count(old) != 1:
    raise SystemExit(f"expected one six-option product block, found {cmake_text.count(old)}")
old_video = '[video]\nrenderer = "opengl"\naspect_ratio = "4:3"'
new_video = '[video]\nrenderer = "software"\naspect_ratio = "4:3"'
if config_text.count(old_video) != 1:
    raise SystemExit(f"expected one default video renderer block, found {config_text.count(old_video)}")
cmake.write_text(cmake_text.replace(old, new, 1), encoding="utf-8")
config.write_text(config_text.replace(old_video, new_video, 1), encoding="utf-8")
print("Applied Android-only product options and CPU software renderer selection.")
