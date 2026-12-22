#!/usr/bin/env python3
"""Prepare analyzer-generated PS1Recomp TOML for the Crash 1 Android app."""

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
    binary = parsed.get("binary")
    if not isinstance(binary, dict) or not isinstance(binary.get("path"), str):
        raise ValueError("generated config must contain [binary].path")
    disc = parsed.get("disc")
    if disc is not None:
        if not isinstance(disc, dict):
            raise ValueError("generated [disc] table is invalid")
        if "exe_path" not in disc or "cue_path" not in disc:
            raise ValueError("generated [disc] table must contain exe_path and cue_path")

    section = None
    replaced: set[str] = set()
    output: list[str] = []
    for line in text.splitlines(keepends=True):
        header = re.match(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$", line)
        if header:
            section = header.group(1).strip()
        key = None
        if section == "binary":
            key = re.match(r"^(\s*)(path)(\s*=).*$", line)
        elif section == "disc":
            key = re.match(r"^(\s*)(exe_path|cue_path)(\s*=).*$", line)
        if key:
            name = f"{section}.{key.group(2)}"
            if name in replaced:
                raise ValueError(f"duplicate [{section}].{key.group(2)} key")
            value = (
                ANDROID_CUE_PATH
                if section == "disc" and key.group(2) == "cue_path"
                else ANDROID_EXE_PATH
            )
            line = f'{key.group(1)}{key.group(2)}{key.group(3)} "{value}"\n'
            replaced.add(name)
        output.append(line)

    expected = {"binary.path"}
    if disc is None:
        output.extend(
            [
                "\n[disc]\n",
                f'exe_path = "{ANDROID_EXE_PATH}"\n',
                f'cue_path = "{ANDROID_CUE_PATH}"\n',
            ]
        )
    else:
        expected.update({"disc.exe_path", "disc.cue_path"})
    if replaced != expected:
        raise ValueError(f"could not rewrite expected path keys: {sorted(expected - replaced)}")

    rewritten = "".join(output)
    checked = tomllib.loads(rewritten)
    if checked["binary"]["path"] != ANDROID_EXE_PATH:
        raise ValueError("rewritten [binary].path failed validation")
    if (
        checked["disc"]["exe_path"] != ANDROID_EXE_PATH
        or checked["disc"]["cue_path"] != ANDROID_CUE_PATH
    ):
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
