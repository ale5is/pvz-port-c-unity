#!/usr/bin/env python3
"""Audit the pinned DroidPlay Core checkout without accessing game dumps or keys."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

EXPECTED_COMMIT = "f9c4792d9a86ba67381562739c069f40d037943f"
TITLE_ID = "0100D1B006744000"


def read(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise RuntimeError(f"Missing upstream file: {rel}")
    return path.read_text(encoding="utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream-root", required=True, type=Path)
    args = parser.parse_args()
    root = args.upstream_root.resolve()
    checks: list[dict[str, object]] = []

    def check(name: str, condition: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(condition), "detail": detail})

    profile = read(root, f"dm/games/{TITLE_ID}/game.tsv")
    game_readme = read(root, f"dm/games/{TITLE_ID}/README.md")
    android_readme = read(root, "dm/android/README.md")
    gfx = read(root, "dm/android/gfx_vk.c")
    vk_driver = read(root, "dm/android/vk_driver.c")
    cmake = read(root, "dm/android/CMakeLists.txt")

    check("Crash title ID", f"title_id\t{TITLE_ID}" in profile, TITLE_ID)
    check("Crash base version", "build\tv0\t1.0.0" in profile, "base 1.0.0")
    check("Crash profile memory pool", "app_pool\t0xCD500000" in profile, "app_pool 0xCD500000")
    check("Crash rewritten module memory", "mem_used\t0x5c00000" in profile, "mem_used 0x5c00000")
    check("Crash runtime shader group", "shader_groups\t/archives/=archives /glslc_capture/=runtime" in profile, "IGA and runtime GLSLC shader groups")
    check("Shader count documented", "1,635 shaders" in game_readme, "1,635")
    check("All Crash shaders translated for Vulkan", "all 1,635 translate for Vulkan" in game_readme, "upstream README claim")
    check("Android build API baseline", "-DANDROID_PLATFORM=android-29" in android_readme, "android-29")
    check("Android host targets documented", all(x in android_readme for x in ("dmhost_app", "nxloader", "dmhost_cli")), "native host targets")
    check("Host requests Vulkan 1.1", "VK_API_VERSION_1_1" in gfx, "Vulkan 1.1")
    check("Mali custom-driver gate is explicit", "neither an Adreno" in vk_driver and "Samsung Xclipse" in vk_driver, "DM_VK_DRIVER is currently limited to Adreno/Xclipse")
    check("Android links nativewindow", "nativewindow" in cmake, "Android NativeWindow dependency")

    commit = "unknown"
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    check("Pinned upstream commit", commit == EXPECTED_COMMIT, f"expected {EXPECTED_COMMIT}; got {commit}")

    report = {
        "upstream": "enjoyerofslop/droidplay-core",
        "expected_commit": EXPECTED_COMMIT,
        "observed_commit": commit,
        "title_id": TITLE_ID,
        "checks": checks,
        "passed": all(x["passed"] for x in checks),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
