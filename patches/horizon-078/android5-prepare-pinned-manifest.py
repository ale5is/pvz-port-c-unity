#!/usr/bin/env python3
"""Make Android resource preparation download the exact Mojang manifest pinned by Horizon."""
import argparse
from pathlib import Path


OLD = '''    entry = next((v for v in fetch_json(MANIFEST)['versions'] if v['id'] == version), None)
    if entry is None:
        raise ValueError(f"Mojang does not list Minecraft {version}")
    # Mojang metadata may be republished: lab.download checks the catalog SHA-1,
    # and client/server jar hashes are checked against the engine pins below.
    versions = directory / 'versions' / version
    manifest_path = versions / f'{version}.json'
    lab.download(entry['url'], manifest_path, entry['sha1'])
'''

NEW = '''    # Use the exact manifest pinned by the engine. Mojang republishes version JSONs
    # with different library paths/asset indexes; mixing one with the pinned lock
    # makes the importer request files that the catalog download did not stage.
    versions = directory / 'versions' / version
    manifest_path = versions / f'{version}.json'
    manifest_url = f"https://piston-meta.mojang.com/v1/packages/{pins['manifest_sha1']}/{version}.json"
    lab.download(manifest_url, manifest_path, pins['manifest_sha1'])
'''


def patch(source_root: Path) -> bool:
    path = source_root / "tools/android_prepare.py"
    if not path.is_file():
        raise SystemExit(f"Missing Android preparation script: {path}")
    source = path.read_text(encoding="utf-8")
    new_count = source.count(NEW)
    if new_count == 1:
        return False
    if new_count:
        raise SystemExit(f"Pinned manifest block appears {new_count} times in {path}")
    old_count = source.count(OLD)
    if old_count != 1:
        raise SystemExit(f"Expected exactly one republished-manifest block in {path}, found {old_count}")
    path.write_text(source.replace(OLD, NEW), encoding="utf-8")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    root = parser.parse_args().source.resolve()
    changed = patch(root)
    print("Pinned Android resource preparation manifest" if changed else "Android resource preparation manifest already pinned")


if __name__ == "__main__":
    main()
