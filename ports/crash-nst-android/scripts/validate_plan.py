#!/usr/bin/env python3
"""Repository hygiene checks for the Crash Android workstream."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    ROOT / "README.md",
    ROOT / "docs" / "PORTING_PLAN.md",
    ROOT / "docs" / "MOTO_G20_COMPATIBILITY.md",
    ROOT / "docs" / "GITHUB_ACTIONS.md",
    ROOT / "docs" / "DROIDPLAY_CORE_BASELINE.md",
    ROOT / "docs" / "SHADER_CAPTURE_WORKFLOW.md",
    ROOT / "docs" / "SAF_SHADER_EXPORT.md",
]
FORBIDDEN_SUFFIXES = {
    # Switch dumps, keys, firmware and extracted executable/archive content
    ".nsp", ".xci", ".nsz", ".xcz", ".nca", ".tik", ".keys", ".nup",
    ".rom", ".pak", ".igz", ".bk2", ".bik", ".bink", ".firmware",
    ".nso", ".nro", ".elf",
    # Runtime shader/pipeline caches and compiled game shaders
    ".glslc", ".spv", ".metallib", ".air", ".pso", ".pipeline", ".cache",
    # Game media, textures and extracted binary assets
    ".mp4", ".mov", ".usm", ".wem", ".bnk", ".wav", ".ogg", ".mp3", ".flac",
    ".dds", ".ktx", ".ktx2", ".astc", ".pvr", ".tga", ".png", ".jpg", ".jpeg", ".webp",
    ".sav", ".dat", ".bin",
    # Packaged binaries are artifacts, not source
    ".apk", ".aab", ".ipa", ".so", ".dll", ".dylib", ".exe",
    # Compressed containers could conceal proprietary files
    ".zip", ".7z", ".rar", ".tar", ".gz", ".xz", ".zst",
}
FORBIDDEN_DIRS = {
    "romfs", "exefs", "keys", "firmware", "glslc_capture",
    "shader_cache", "shader-cache", "pipeline_cache", "pipeline-cache",
    "saves", "savegames", "gamefiles", "game_files",
}
FORBIDDEN_NAMES = {"prod.keys", "title.keys", "console.keys", "private.keys"}


def main() -> int:
    errors = []
    for path in REQUIRED:
        if not path.is_file():
            errors.append(f"Missing required planning document: {path.relative_to(ROOT)}")

    for path in ROOT.rglob("*"):
        relative = path.relative_to(ROOT)
        if any(part.lower() in FORBIDDEN_DIRS for part in relative.parts[:-1]):
            errors.append("Proprietary game-data directory must not be committed: " + str(relative))
            continue
        if not path.is_file():
            continue
        if path.name.lower() in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES:
            errors.append(
                "Proprietary game dump/key/asset/cache/build output must not be committed: "
                + str(relative)
            )

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print("Crash Android planning structure: OK")
    print("No prohibited dumps, keys, firmware, game assets, shader captures, caches or binaries found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
