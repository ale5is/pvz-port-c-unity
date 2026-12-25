#!/usr/bin/env python3
"""Static invariants for the consolidated Crash 1 Android PS1Recomp patch."""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else "build/ps1-recomp")

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"missing required patched file: {path}")
    return path.read_text(encoding="utf-8")

def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")
    print(f"PASS: {message}")

def x86_linux_guarded(source: str, token: str, label: str) -> None:
    lines = source.splitlines()
    refs = [i for i, line in enumerate(lines) if token in line]
    require(bool(refs), f"{label}: expected token {token}")
    for index in refs:
        stack = []
        for line in lines[: index + 1]:
            directive = line.strip()
            if directive.startswith(("#if ", "#ifdef ", "#ifndef ")):
                stack.append(directive)
            elif directive == "#endif" and stack:
                stack.pop()
        require(
            any("__x86_64__" in item and "__linux__" in item for item in stack),
            f"{label}: {token} remains x86-64 Linux-only (line {index + 1})",
        )

cmake = read("CMakeLists.txt")
runtime_cmake = read("ps1Runtime/CMakeLists.txt")
main = read("ps1Runtime/src/main_host.cpp")
bios = read("ps1Runtime/src/bios/bios.cpp")
gpu = read("ps1Runtime/src/gpu/gpu.cpp")
renderer = read("ps1Runtime/src/gpu/renderer_android.cpp")
module = read("ps1Runtime/src/recomp_game_module.cpp")
api = read("ps1Runtime/include/runtime/pavo_recomp_api.h")
api_impl = read("ps1Runtime/src/pavo_recomp_api.cpp")
allowlist = read("ps1Analyzer/src/psyq_hle_allowlist.cpp")
signatures = read("ps1Analyzer/data/psyq_signatures.toml")
metrics_test = read("ps1Test/runtime/test_metrics.cpp")
dispatch_test = read("ps1Test/recompiler/test_dispatch_emitter.cpp")

require("enable_language(C)" in cmake, "SDL C sources are enabled")
require("SDL_VULKAN OFF" in cmake, "Vulkan is explicitly disabled for API 22")
require("set(PS1_RENDERER_SOURCE src/gpu/renderer_android.cpp)" in runtime_cmake,
        "Android selects the dedicated renderer source")
require('OUTPUT_NAME main' in runtime_cmake, "Android runtime exports libmain.so")
require('SDL_HINT_RENDER_DRIVER, "opengles2"' in renderer,
        "Android renderer explicitly selects GLES2")
require("SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC" in renderer and
        "SDL_RenderPresent(renderer_)" in renderer,
        "Android renderer uses accelerated GLES2 presentation")
require("SDL_GetRendererInfo(renderer_, &info)" in renderer,
        "Android renderer validates the selected SDL backend")

for name, source in (("main_host.cpp", main), ("bios.cpp", bios), ("gpu.cpp", gpu)):
    for token in ("backtrace(", "backtrace_symbols", "REG_RIP", "REG_EFL", "mprotect("):
        if token in source:
            x86_linux_guarded(source, token, name)
    for header in ("execinfo.h", "sys/mman.h", "ucontext.h"):
        for index, line in enumerate(source.splitlines()):
            if f"#include <{header}>" in line:
                x86_linux_guarded(source, f"#include <{header}>", name)

lines = main.splitlines()
nsw = main.index("static uint32_t nsw(")
entry = main.index("int main(int argc, char *argv[])", nsw)
pref = main.index('SDL_GetPrefPath("Pavo", "Crash1")')
require(nsw < entry < pref and "SDL_GetPrefPath" not in main[nsw:entry],
        "private storage setup is inside main, not nsw")
config_decl = main.index("std::string config_path;", entry)
config_default = main.index('config_path = "game.toml";', config_decl)
arg_loop = main.index("for (int i = 1; i < argc; i++)", config_default)
require(config_decl < config_default < arg_loop, "default config is assigned after declaration")
for token in ("std::make_unique<ps1::Memory>()", "std::make_unique<ps1::spu::SPU>()",
              "std::make_unique<ps1::input::InputController>()"):
    require(token in main, f"large Android subsystem uses heap storage: {token}")
require("Crash1-runtime.log" in main and "RUNTIME-IN-PROGRESS.txt" in main,
        "runtime crash log and interrupted-session marker are enabled")
for match in re.finditer(r"SDL_GL_GetCurrentWindow\(\)", main):
    guard = main.rfind("#if !defined(__ANDROID__)", 0, match.start())
    end = main.find("#endif", match.start())
    require(guard >= 0 and end >= match.end(), "desktop SDL_GL call is Android-guarded")

require("pavo_recomp_load_module" in main and "pavo_game_get_api" in module,
        "runtime dynamically loads the versioned game module")
require("static_assert(sizeof(void *) == 4" in api_impl,
        "game module ABI is restricted to 32-bit pointers")
for field in ("r", "pc", "hi", "lo", "cop0", "cop2d", "cop2c", "mem", "bios",
              "exception_pending", "exception_cause", "exception_pc"):
    require(f"offsetof(pavo_recomp_context_v1, {field})" in api,
            f"module ABI validates context offset {field}")
require("static_assert(sizeof(pavo_recomp_context_v1) == 480" in api and
        "if (!opaque || opaque->exception_pending) return;" in module and
        "pavo_raise_v1" in module,
        "module ABI checks the fixed context layout and fails closed on invalid dispatch")
require("PAVO_RECOMP_ABI_VERSION_V1" in api, "versioned module ABI is declared")

require('"libapi_DMACallback"' in allowlist and "98437abac53d9e33" in signatures,
        "exact-hash PSY-Q libapi DMACallback import is registered")
require("temp_directory_path" in metrics_test,
        "metrics tests use a platform-neutral temporary directory")
require("host stack diagnostics must be x86-64 Linux-only" in dispatch_test,
        "generated dispatch diagnostics retain a regression test")

print("All consolidated Crash 1 PS1Recomp patch invariants passed.")
