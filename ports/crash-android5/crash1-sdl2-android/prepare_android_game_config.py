#!/usr/bin/env python3
"""Rewrite only the disc paths in a generated PS1Recomp Crash 1 TOML."""

from __future__ import annotations

import argparse
import re
import tomllib
from pathlib import Path


ANDROID_EXE_PATH = "disc/Crash Bandicoot (USA).bin.boot.exe"
ANDROID_CUE_PATH = "disc/Crash Bandicoot (USA).cue"


def prepare_config(source: Path, destination: Path) -> None:
    text = source.read_text(encoding="utf-8")
    # Fail closed on invalid analyzer output before editing it.
    parsed = tomllib.loads(text)
    if not isinstance(parsed.get("disc"), dict):
        raise ValueError("generated config has no [disc] table")
    if "exe_path" not in parsed["disc"] or "cue_path" not in parsed["disc"]:
        raise ValueError("generated [disc] table must contain exe_path and cue_path")

    section = None
    replaced: set[str] = set()
    output: list[str] = []
    for line in text.splitlines(keepends=True):
        header = re.match(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$", line)
        if header:
            section = header.group(1).strip()
        if section == "disc":
            key = re.match(r"^(\s*)(exe_path|cue_path)(\s*=).*$", line)
            if key:
                name = key.group(2)
                if name in replaced:
                    raise ValueError(f"duplicate [disc].{name} key")
                value = ANDROID_EXE_PATH if name == "exe_path" else ANDROID_CUE_PATH
                line = f'{key.group(1)}{name}{key.group(3)} "{value}"\n'
                replaced.add(name)
        output.append(line)

    if replaced != {"exe_path", "cue_path"}:
        raise ValueError("could not rewrite both [disc] paths")

    rewritten = "".join(output)
    checked = tomllib.loads(rewritten)
    disc = checked["disc"]
    if disc["exe_path"] != ANDROID_EXE_PATH or disc["cue_path"] != ANDROID_CUE_PATH:
        raise ValueError("rewritten [disc] paths failed validation")

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rewritten, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generated_toml", type=Path)
    parser.add_argument("android_game_toml", type=Path)
    args = parser.parse_args()
    prepare_config(args.generated_toml, args.android_game_toml)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
