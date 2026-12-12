#!/usr/bin/env python3
"""Verify core WGSL uniform and vertex-interface structs against pinned source."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "patches/horizon-078/android5-wgsl-core-interface.json"


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def parse_structs(source: str) -> dict[str, dict]:
    lines = source.splitlines()
    found: dict[str, dict] = {}
    decl = re.compile(r"^\\s*struct\\s+([A-Za-z_]\\w*)\\s*\\{")
    field = re.compile(r"^(?:@[A-Za-z_]\\w*(?:\\([^)]*\\))?\\s+)*([A-Za-z_]\\w*)\\s*:\\s*(.+)$")

    def parse_field(text: str, line_no: int) -> dict | None:
        text = text.strip()
        if not text:
            return None
        match = field.match(text.rstrip(",").strip())
        if not match:
            return None
        attrs = [
            {"name": item.group(1), "args": item.group(2)}
            for item in re.finditer(r"@([A-Za-z_]\\w*)(?:\\(([^)]*)\\))?", text)
        ]
        return {"name": match.group(1), "type": match.group(2).strip(),
                "line": line_no, "attributes": attrs}

    for index, line in enumerate(lines):
        match = decl.match(line)
        if not match:
            continue
        name = match.group(1)
        depth = 0
        fields = []
        for line_no in range(index, len(lines)):
            raw = lines[line_no]
            code = raw.split("//", 1)[0]
            if line_no == index:
                inline = code.split("{", 1)[1]
                if "}" in inline:
                    inline = inline.split("}", 1)[0]
                    parsed = parse_field(inline, line_no + 1)
                    if parsed:
                        fields.append(parsed)
                    depth = 0
                    break
                depth += code.count("{") - code.count("}")
                continue
            if depth == 1:
                parsed = parse_field(code, line_no + 1)
                if parsed:
                    fields.append(parsed)
            depth += code.count("{") - code.count("}")
            if depth == 0:
                break
        found[name] = {"line": index + 1, "fields": fields}
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream-root", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    pin = manifest["upstream_commit"]
    actual_pin = subprocess.check_output(
        ["git", "-C", str(args.upstream_root), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_pin != pin:
        fail(f"upstream HEAD {actual_pin} != pinned {pin}")
    checked = 0
    for module in manifest["modules"]:
        path = module["path"]
        source_path = args.upstream_root / path
        source = source_path.read_text(encoding="utf-8")
        actual = parse_structs(source)
        for expected in module["structs"]:
            name = expected["name"]
            if name not in actual:
                fail(f"{path}: missing struct {name}")
            got = actual[name]
            expected_fields = expected["fields"]
            if len(got["fields"]) != len(expected_fields):
                fail(f"{path}:{name}: field count {len(got['fields'])} != {len(expected_fields)}")
            for actual_field, expected_field in zip(got["fields"], expected_fields):
                for key in ("name", "type", "line", "attributes"):
                    if actual_field[key] != expected_field[key]:
                        fail(f"{path}:{name}: {key} mismatch: {actual_field[key]!r} != {expected_field[key]!r}")
            checked += 1
    print(f"PASS: {checked} core WGSL struct interfaces match pinned upstream {pin}")


if __name__ == "__main__":
    main()
