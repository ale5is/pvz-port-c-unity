#!/usr/bin/env python3
"""Create an external provisional copy of the registered Crash profile.

This makes DroidPlay Core treat the profile as provisional, allowing the first
Android build to capture the two GLSLC shaders on the phone instead of requiring
the Mac capture before the first APK.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

TITLE_ID = "0100D1B006744000"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream-root", required=True, type=Path)
    parser.add_argument("--profile-root", required=True, type=Path)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()

    upstream = args.upstream_root.expanduser().resolve()
    profile_root = args.profile_root.expanduser().resolve()
    source = upstream / "dm" / "games" / TITLE_ID
    destination = profile_root / TITLE_ID

    if not (source / "game.tsv").is_file():
        raise SystemExit(f"Crash profile not found: {source}")
    if not (source / "shader_map.tsv").is_file():
        raise SystemExit(f"Crash shader map not found: {source / 'shader_map.tsv'}")
    if profile_root == upstream or profile_root.is_relative_to(upstream):
        raise SystemExit("profile-root must be outside the upstream checkout; do not modify upstream source")
    if destination.exists() and not args.replace:
        raise SystemExit(f"Destination already exists: {destination} (use --replace to recreate it)")

    profile_root.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
    )

    game_tsv = (destination / "game.tsv").read_text(encoding="utf-8", errors="replace")
    if f"title_id\t{TITLE_ID}" not in game_tsv:
        raise SystemExit("Copied profile has an unexpected title_id")

    print(json.dumps({
        "title_id": TITLE_ID,
        "source": str(source),
        "provisional_profile": str(destination),
        "profile_root": str(profile_root),
        "environment": {
            "DM_GAMES_DIR": str(profile_root),
            "DM_GAMES_FIRST": "1",
        },
        "note": "The profile is external to dm/games; the Android build treats it as provisional.",
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
