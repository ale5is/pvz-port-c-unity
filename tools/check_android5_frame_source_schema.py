#!/usr/bin/env python3
"""Verify the Frame schema manifest against the pinned upstream Rust source."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "patches/horizon-078/android5-frame-v1-source-schema.json"


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream-root", type=Path, required=True)
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    expected_commit = manifest["upstream_commit"]
    try:
        actual_commit = subprocess.check_output(
            ["git", "-C", str(args.upstream_root), "rev-parse", "HEAD"],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        fail(f"cannot resolve upstream checkout HEAD: {exc}")
    if actual_commit != expected_commit:
        fail(f"upstream HEAD {actual_commit} != pinned {expected_commit}")

    source = args.upstream_root / manifest["source_path"]
    text = source.read_text(encoding="utf-8")
    lines = text.splitlines()
    declaration = manifest["source_declaration"]
    start = next((i for i, line in enumerate(lines) if line.strip() == declaration + " {"), None)
    if start is None:
        fail(f"missing declaration {declaration} in {source}")

    actual: list[tuple[str, str]] = []
    depth = 0
    for line_no in range(start, len(lines)):
        line = lines[line_no]
        depth += line.count("{") - line.count("}")
        if line_no > start and depth == 1:
            match = re.match(r"^\s*pub\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.+),\s*$", line)
            if match:
                actual.append((match.group(1), match.group(2).strip()))
        if line_no > start and depth == 0:
            break

    expected = [(item["name"], item["rust_type"]) for item in manifest["fields"]]
    if len(expected) != manifest["field_count"]:
        fail(f"manifest declares {manifest['field_count']} fields but contains {len(expected)}")
    if len(actual) != len(expected):
        fail(f"upstream Frame has {len(actual)} public fields; manifest has {len(expected)}")
    for index, (got, want) in enumerate(zip(actual, expected), 1):
        if got != want:
            fail(f"field {index} mismatch: upstream={got!r}, manifest={want!r}")
    names = [name for name, _ in actual]
    if len(set(names)) != len(names):
        fail("duplicate Frame field names")

    # Verify every nested source record used by the Frame wire contract. Names
    # are scoped by source_path because several modules define Vertex/Input/Blend.
    for item in manifest.get("nested_types", []):
        nested_source = args.upstream_root / item["source_path"]
        nested_lines = nested_source.read_text(encoding="utf-8").splitlines()
        name = item["name"]
        kind = item["kind"]
        if kind == "struct":
            pattern = re.compile(r"^\\s*pub\\s+struct\\s+" + re.escape(name) + r"(?:<[^>]*>)?\\s*\\{")
            start = next((i for i, line in enumerate(nested_lines) if pattern.match(line)), None)
            if start is None:
                fail(f"missing nested struct {name} in {item['source_path']}")
            actual_fields: list[tuple[str, str]] = []
            depth = 0
            for line_no in range(start, len(nested_lines)):
                line = nested_lines[line_no]
                depth += line.count("{") - line.count("}")
                if line_no > start and depth == 1:
                    match = re.match(r"^\\s*pub(?:\\([^)]*\\))?\\s+([A-Za-z_][A-Za-z0-9_]*)\\s*:\\s*(.+),\\s*$", line)
                    if match:
                        actual_fields.append((match.group(1), match.group(2).strip()))
                if line_no > start and depth == 0:
                    break
            expected_fields = [(field["name"], field["type"]) for field in item["fields"]]
            if actual_fields != expected_fields:
                fail(f"nested {name} fields mismatch in {item['source_path']}: actual={actual_fields!r}, expected={expected_fields!r}")
        elif kind == "enum":
            pattern = re.compile(r"^\\s*pub\\s+enum\\s+" + re.escape(name) + r"(?:<[^>]*>)?\\s*\\{")
            start = next((i for i, line in enumerate(nested_lines) if pattern.match(line)), None)
            if start is None:
                fail(f"missing nested enum {name} in {item['source_path']}")
            actual_variants: list[str] = []
            depth = 0
            for line_no in range(start, len(nested_lines)):
                line = nested_lines[line_no]
                depth += line.count("{") - line.count("}")
                if line_no > start and depth == 1:
                    match = re.match(r"^\\s*([A-Z][A-Za-z0-9_]*(?:\\([^)]*\\))?)\\s*,?\\s*$", line)
                    if match:
                        actual_variants.append(match.group(1))
                if line_no > start and depth == 0:
                    break
            if actual_variants != item["variants"]:
                fail(f"nested {name} variants mismatch in {item['source_path']}: actual={actual_variants!r}, expected={item['variants']!r}")
        elif kind == "type":
            pattern = re.compile(r"^\\s*pub\\s+type\\s+" + re.escape(name) + r"\\s*=\\s*(.+);\\s*$")
            match = next((pattern.match(line) for line in nested_lines if pattern.match(line)), None)
            if not match or match.group(1).strip() != item["type"]:
                fail(f"nested type alias {name} mismatch in {item['source_path']}")
        else:
            fail(f"unknown nested schema kind {kind!r} for {name}")

    print(f"PASS: {len(actual)} Frame fields, nested payload records and exact Rust types match pinned upstream {expected_commit}")


if __name__ == "__main__":
    main()
