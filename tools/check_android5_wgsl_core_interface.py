#!/usr/bin/env python3
"""Verify core WGSL uniform and vertex-interface structs against pinned source."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_vendor import verify_upstream_source

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "patches/horizon-078/android5-wgsl-core-interface.json"


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def parse_structs(source: str) -> dict[str, dict]:
    lines = source.splitlines()
    found: dict[str, dict] = {}
    decl = re.compile(r"^\s*struct\s+([A-Za-z_]\w*)\s*\{")
    field = re.compile(r"^(?:@[A-Za-z_]\w*(?:\([^)]*\))?\s+)*([A-Za-z_]\w*)\s*:\s*(.+)$")

    def parse_field(text: str, line_no: int) -> dict | None:
        text = text.strip()
        if not text:
            return None
        match = field.match(text.rstrip(",").strip())
        if not match:
            return None
        attrs = [
            {"name": item.group(1), "args": item.group(2)}
            for item in re.finditer(r"@([A-Za-z_]\w*)(?:\(([^)]*)\))?", text)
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
    try:
        source_identity = verify_upstream_source(args.upstream_root, pin)
    except (OSError, RuntimeError) as exc:
        fail(str(exc))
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
    def round_up(alignment: int, value: int) -> int:
        return (value + alignment - 1) // alignment * alignment

    def split_type_args(text: str) -> list[str]:
        parts, depth, start = [], 0, 0
        for index, char in enumerate(text):
            if char == "<":
                depth += 1
            elif char == ">":
                depth -= 1
            elif char == "," and depth == 0:
                parts.append(text[start:index].strip())
                start = index + 1
        parts.append(text[start:].strip())
        return parts

    def type_layout(type_name: str) -> tuple[int, int]:
        scalar = {"f32": (4, 4), "u32": (4, 4), "i32": (4, 4)}
        if type_name in scalar:
            return scalar[type_name]
        vector = re.fullmatch(r"vec([234])<([^>]+)>", type_name)
        if vector:
            count = int(vector.group(1))
            component_align, component_size = type_layout(vector.group(2))
            alignment = 2 * component_align if count == 2 else 4 * component_align
            return alignment, count * component_size
        if type_name == "mat4x4<f32>":
            return 16, 64
        if type_name.startswith("array<") and type_name.endswith(">"):
            args = split_type_args(type_name[6:-1])
            if len(args) != 2 or not args[1].isdigit():
                fail(f"unsupported WGSL uniform array type: {type_name}")
            element_align, element_size = type_layout(args[0])
            alignment = max(16, element_align)
            stride = round_up(alignment, element_size)
            return alignment, stride * int(args[1])
        fail(f"unsupported WGSL uniform type: {type_name}")

    for layout in manifest.get("uniform_layouts", []):
        source_path = layout["source_path"]
        module = next((item for item in manifest["modules"] if item["path"] == source_path), None)
        if module is None:
            fail(f"uniform layout references untracked WGSL module {source_path}")
        source = (args.upstream_root / source_path).read_text(encoding="utf-8")
        structs = parse_structs(source)
        name = layout["name"]
        if name not in structs:
            fail(f"{source_path}: missing uniform struct {name}")
        offset = 0
        actual_fields = []
        for field in structs[name]["fields"]:
            alignment, size = type_layout(field["type"])
            offset = round_up(alignment, offset)
            actual_fields.append({"name": field["name"], "offset": offset, "size": size})
            offset += size
        expected_size = round_up(layout["expected_align"], offset)
        if actual_fields != layout["fields"]:
            fail(f"{source_path}:{name} uniform offsets mismatch: {actual_fields!r}")
        if expected_size != layout["expected_size"]:
            fail(f"{source_path}:{name} uniform size mismatch: {expected_size} != {layout['expected_size']}")
        if layout["expected_align"] != 16:
            fail(f"{source_path}:{name} expected uniform alignment must be 16")
    print(f"PASS: {checked} core WGSL struct interfaces and uniform offsets match pinned upstream {pin} ({source_identity})")


if __name__ == "__main__":
    main()
