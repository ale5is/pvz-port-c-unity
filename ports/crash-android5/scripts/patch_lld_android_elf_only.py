#!/usr/bin/env python3
"""Restrict the pinned LLVM 20.1.8 LLD driver to ELF for Android builds."""

from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"expected one source match in {path}, found {count}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_lld_android_elf_only.py LLVM_PROJECT_ROOT")

    root = Path(sys.argv[1])
    cmake = root / "lld/CMakeLists.txt"
    tool_cmake = root / "lld/tools/lld/CMakeLists.txt"
    driver = root / "lld/tools/lld/lld.cpp"
    if not all(path.is_file() for path in (cmake, tool_cmake, driver)):
        raise SystemExit("LLVM source tree is incomplete; expected LLVM 20.1.8 LLD files")

    replace_once(
        cmake,
        'option(LLD_BUILD_TOOLS\n'
        '  "Build the lld tools. If OFF, just generate build targets." ON)\n\n'
        'option(LLD_DEFAULT_LD_LLD_IS_MINGW',
        'option(LLD_BUILD_TOOLS\n'
        '  "Build the lld tools. If OFF, just generate build targets." ON)\n\n'
        'option(LLD_ANDROID_ELF_ONLY "Build only the ELF linker backend for Android" OFF)\n\n'
        'option(LLD_DEFAULT_LD_LLD_IS_MINGW',
    )
    replace_once(
        cmake,
        'add_subdirectory(docs)\n'
        'add_subdirectory(COFF)\n'
        'add_subdirectory(ELF)\n'
        'add_subdirectory(MachO)\n'
        'add_subdirectory(MinGW)\n'
        'add_subdirectory(wasm)\n',
        'add_subdirectory(docs)\n'
        'add_subdirectory(ELF)\n'
        'if(NOT LLD_ANDROID_ELF_ONLY)\n'
        '  add_subdirectory(COFF)\n'
        '  add_subdirectory(MachO)\n'
        '  add_subdirectory(MinGW)\n'
        '  add_subdirectory(wasm)\n'
        'endif()\n',
    )
    replace_once(
        tool_cmake,
        'export_executable_symbols_for_plugins(lld)\n',
        'export_executable_symbols_for_plugins(lld)\n'
        'if(LLD_ANDROID_ELF_ONLY)\n'
        '  target_compile_definitions(lld PRIVATE LLD_ANDROID_ELF_ONLY)\n'
        'endif()\n',
    )
    replace_once(
        tool_cmake,
        'lld_target_link_libraries(lld\n'
        '  PRIVATE\n'
        '  lldCommon\n'
        '  lldCOFF\n'
        '  lldELF\n'
        '  lldMachO\n'
        '  lldMinGW\n'
        '  lldWasm\n'
        '  )\n',
        'if(LLD_ANDROID_ELF_ONLY)\n'
        '  lld_target_link_libraries(lld PRIVATE lldCommon lldELF)\n'
        'else()\n'
        '  lld_target_link_libraries(lld\n'
        '    PRIVATE\n'
        '    lldCommon\n'
        '    lldCOFF\n'
        '    lldELF\n'
        '    lldMachO\n'
        '    lldMinGW\n'
        '    lldWasm\n'
        '    )\n'
        'endif()\n',
    )
    replace_once(
        tool_cmake,
        'if(NOT LLD_SYMLINKS_TO_CREATE)\n'
        '  set(LLD_SYMLINKS_TO_CREATE\n'
        '      lld-link ld.lld ld64.lld wasm-ld)\n'
        'endif()\n',
        'if(NOT LLD_SYMLINKS_TO_CREATE)\n'
        '  if(LLD_ANDROID_ELF_ONLY)\n'
        '    set(LLD_SYMLINKS_TO_CREATE ld.lld)\n'
        '  else()\n'
        '    set(LLD_SYMLINKS_TO_CREATE lld-link ld.lld ld64.lld wasm-ld)\n'
        '  endif()\n'
        'endif()\n',
    )
    replace_once(
        driver,
        'LLD_HAS_DRIVER(coff)\n'
        'LLD_HAS_DRIVER(elf)\n'
        'LLD_HAS_DRIVER(mingw)\n'
        'LLD_HAS_DRIVER(macho)\n'
        'LLD_HAS_DRIVER(wasm)\n',
        '#ifdef LLD_ANDROID_ELF_ONLY\n'
        'LLD_HAS_DRIVER(elf)\n'
        '#else\n'
        'LLD_HAS_DRIVER(coff)\n'
        'LLD_HAS_DRIVER(elf)\n'
        'LLD_HAS_DRIVER(mingw)\n'
        'LLD_HAS_DRIVER(macho)\n'
        'LLD_HAS_DRIVER(wasm)\n'
        '#endif\n',
    )
    replace_once(
        driver,
        '    int r =\n'
        '        lld::unsafeLldMain(args, llvm::outs(), llvm::errs(), LLD_ALL_DRIVERS,\n'
        '                           /*exitEarly=*/true);',
        '    int r =\n'
        '#ifdef LLD_ANDROID_ELF_ONLY\n'
        '        lld::unsafeLldMain(args, llvm::outs(), llvm::errs(),\n'
        '                           {{lld::Gnu, &lld::elf::link}}, /*exitEarly=*/true);\n'
        '#else\n'
        '        lld::unsafeLldMain(args, llvm::outs(), llvm::errs(), LLD_ALL_DRIVERS,\n'
        '                           /*exitEarly=*/true);\n'
        '#endif',
    )
    replace_once(
        driver,
        '    auto r = lldMain(args, llvm::outs(), llvm::errs(), LLD_ALL_DRIVERS);',
        '#ifdef LLD_ANDROID_ELF_ONLY\n'
        '    auto r = lld::lldMain(args, llvm::outs(), llvm::errs(),\n'
        '                          {{lld::Gnu, &lld::elf::link}});\n'
        '#else\n'
        '    auto r = lldMain(args, llvm::outs(), llvm::errs(), LLD_ALL_DRIVERS);\n'
        '#endif',
    )

    cmake_text = cmake.read_text(encoding="utf-8")
    tool_cmake_text = tool_cmake.read_text(encoding="utf-8")
    driver_text = driver.read_text(encoding="utf-8")
    if "add_subdirectory(ELF)" not in cmake_text or (
        "if(NOT LLD_ANDROID_ELF_ONLY)\n"
        "  add_subdirectory(COFF)\n"
        "  add_subdirectory(MachO)\n"
        "  add_subdirectory(MinGW)\n"
        "  add_subdirectory(wasm)\n"
        "endif()"
    ) not in cmake_text:
        raise SystemExit("LLD non-ELF backends are not correctly guarded")
    if "if(LLD_ANDROID_ELF_ONLY)\n  lld_target_link_libraries(lld PRIVATE lldCommon lldELF)" not in tool_cmake_text:
        raise SystemExit("LLD driver is not restricted to lldCommon + lldELF")
    if "#ifdef LLD_ANDROID_ELF_ONLY\nLLD_HAS_DRIVER(elf)" not in driver_text:
        raise SystemExit("LLD driver dispatch is not restricted to ELF")
    print("Patched pinned LLD to build only the ELF driver/backend for Android.")


if __name__ == "__main__":
    main()
