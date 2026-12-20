#!/usr/bin/env python3
"""Verify every native GLES2 header included by the Android C++ build is vendored."""
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
PATCHER = ROOT / "patches/horizon-078/gles2-native-build.py"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_android5_gles2_native_build.py UPSTREAM_ROOT")
    upstream = Path(sys.argv[1]).resolve()
    native = upstream / "crates/horizon-android/gles2-native"
    build_rs = upstream / "crates/horizon-android/build.rs"
    patcher = PATCHER.read_text(encoding="utf-8")
    build = build_rs.read_text(encoding="utf-8")

    required_headers = (
        "gles2_lightning_batch_contract.h",
        "gles2_end_portal_contract.h",
        "gles2_energy_swirl_contract.h",
        "gles2_terrain_partition.h",
    )
    for header in required_headers:
        source = SOURCE / header
        copied = native / header
        require(source.is_file(), f"native source header is missing: {source}")
        require(copied.is_file(), f"native build patcher did not copy {header} into {native}")
        require(copied.read_bytes() == source.read_bytes(), f"copied native header differs from source: {header}")
        require(f'"{header}"' in patcher, f"native build patcher copy list omits {header}")
        require(f'"{header}"' in build, f"generated build.rs rerun-if-changed list omits {header}")
        require("native.join(file).display()" in build, "build.rs must track every copied native header with rerun-if-changed")

    require('.include(&native)' in build, "cc-rs must search the vendored native directory for included headers")
    print("PASS: lightning, End portal, energy-swirl and terrain-partition headers are copied byte-identically and tracked by build.rs")


if __name__ == "__main__":
    main()
