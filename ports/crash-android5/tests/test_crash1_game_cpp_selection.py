#!/usr/bin/env python3
"""Exercise Crash 1's patched CMake selection of real game C++ vs stub."""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path


def run_configure(
    cmake: Path, source: Path, build: Path, *options: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(cmake), "-S", str(source), "-B", str(build), *options],
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cmake", type=Path, required=True)
    parser.add_argument("--runtime-cmake", type=Path, required=True)
    args = parser.parse_args()

    runtime_text = args.runtime_cmake.read_text(encoding="utf-8")
    marker = "# Runtime executable\n"
    start = runtime_text.find(marker)
    if start < 0:
        raise SystemExit("patched PS1Recomp CMakeLists.txt lacks runtime source selection block")
    end_marker = "\nif(ANDROID)\n    add_library(ps1Runtime SHARED"
    end = runtime_text.find(end_marker, start)
    if end < 0:
        raise SystemExit("could not locate end of runtime source selection block")
    selection = runtime_text[start:end]
    for token in ("src/recomp_module_android.cpp", "src/pavo_recomp_api.cpp", "src/recomp_game_module_stub.cpp", "pavo_game_module"):
        if token not in runtime_text:
            raise SystemExit(f"Android dynamic-module runtime is missing {token!r}")
    required_tokens = (
        'option(PS1RECOMP_REQUIRE_GAME_C "Fail if generated game C++ is unavailable" OFF)',
        "PS1RECOMP_REQUIRE_GAME_C=ON conflicts with PS1RECOMP_USE_STUB=ON",
        "PS1RECOMP_REQUIRE_GAME_C=ON but src/recompiled_out.cpp is missing",
        'message(STATUS "PS1Recomp runtime source: ${RECOMP_SRC}")',
    )
    for token in required_tokens:
        if token not in selection:
            raise SystemExit(f"patched runtime selection block is missing: {token}")

    with tempfile.TemporaryDirectory(prefix="crash1-cmake-selection-") as temporary:
        root = Path(temporary)
        source = root / "source"
        source.mkdir()
        (source / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.20)\n"
            "project(Crash1GameSourceSelection NONE)\n"
            f"{selection}\n"
            'file(WRITE "${CMAKE_BINARY_DIR}/selected.txt" "${RECOMP_SRC}")\n',
            encoding="utf-8",
        )

        missing = run_configure(
            args.cmake,
            source,
            root / "missing-build",
            "-DPS1RECOMP_USE_STUB=OFF",
            "-DPS1RECOMP_REQUIRE_GAME_C=ON",
        )
        if missing.returncode == 0 or "src/recompiled_out.cpp is missing" not in missing.stdout + missing.stderr:
            raise SystemExit("required private game build did not fail closed when generated C++ was absent")

        conflict = run_configure(
            args.cmake,
            source,
            root / "conflict-build",
            "-DPS1RECOMP_USE_STUB=ON",
            "-DPS1RECOMP_REQUIRE_GAME_C=ON",
        )
        if conflict.returncode == 0 or "conflicts with PS1RECOMP_USE_STUB=ON" not in conflict.stdout + conflict.stderr:
            raise SystemExit("CMake accepted conflicting required-game and forced-stub options")

        generated = source / "src" / "recompiled_out.cpp"
        generated.parent.mkdir()
        generated.write_text("// test fixture only\n", encoding="utf-8")
        real = run_configure(
            args.cmake,
            source,
            root / "real-build",
            "-DPS1RECOMP_USE_STUB=OFF",
            "-DPS1RECOMP_REQUIRE_GAME_C=ON",
        )
        if real.returncode != 0:
            raise SystemExit(f"required private game build rejected a present source:\n{real.stdout}\n{real.stderr}")
        selected = (root / "real-build" / "selected.txt").read_text(encoding="utf-8")
        if selected != "src/recompiled_out.cpp":
            raise SystemExit(f"real game build selected the wrong source: {selected!r}")

        android = run_configure(
            args.cmake,
            source,
            root / "android-dynamic-build",
            "-DANDROID=ON",
            "-DPS1RECOMP_USE_STUB=ON",
            "-DPS1RECOMP_REQUIRE_GAME_C=OFF",
        )
        if android.returncode != 0:
            raise SystemExit(f"Android dynamic-module source selection failed:\n{android.stdout}\n{android.stderr}")
        selected_android = (root / "android-dynamic-build" / "selected.txt").read_text(encoding="utf-8")
        if selected_android != "src/recompiled_out_stub.cpp":
            raise SystemExit(f"Android runtime must use the stub placeholder while the private module is compiled on-device: {selected_android!r}")
        stub = run_configure(
            args.cmake,
            source,
            root / "stub-build",
            "-DPS1RECOMP_USE_STUB=ON",
            "-DPS1RECOMP_REQUIRE_GAME_C=OFF",
        )
        if stub.returncode != 0:
            raise SystemExit(f"public stub build failed its selection check:\n{stub.stdout}\n{stub.stderr}")
        selected_stub = (root / "stub-build" / "selected.txt").read_text(encoding="utf-8")
        if selected_stub != "src/recompiled_out_stub.cpp":
            raise SystemExit(f"explicit stub build selected the wrong source: {selected_stub!r}")

    print("Crash 1 CMake game-source selection: PASS (desktop real/stub fail-closed; Android runtime uses a stub placeholder; private module is compiled on-device)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
