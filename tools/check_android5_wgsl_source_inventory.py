#!/usr/bin/env python3
"""Verify all 24 runtime WGSL source inventories against pinned upstream."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_vendor import verify_upstream_source

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "patches/horizon-078/android5-wgsl-source-inventory.json"
FEATURES = (
    "textureSampleGrad", "textureLoad", "textureStore", "atomic",
    "workgroupBarrier", "var<workgroup>", "@workgroup_size", "discard",
    "texture_depth", "texture_storage",
)


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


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
    modules = manifest.get("modules", [])
    if len(modules) != 24:
        fail(f"expected 24 runtime WGSL modules, found {len(modules)}")
    seen: set[str] = set()
    entry_re = re.compile(r"@(vertex|fragment|compute)\b[\s\S]{0,180}?\bfn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
    binding_re = re.compile(r"@group\((\d+)\).*?@binding\((\d+)\)")
    variable_re = re.compile(r"var(?:<[^>]+>)?\s+([A-Za-z_]\w*)\s*:\s*([^;]+);")
    for module in modules:
        path = module["path"]
        if path in seen:
            fail(f"duplicate module path {path}")
        seen.add(path)
        source_path = args.upstream_root / path
        if not source_path.is_file():
            fail(f"missing WGSL module {path}")
        source = source_path.read_text(encoding="utf-8")
        lines = source.splitlines()
        entries = [
            {"stage": m.group(1), "name": m.group(2)}
            for m in entry_re.finditer(source)
        ]
        signatures = []
        for stage_match in re.finditer(r"@(vertex|fragment|compute)\b", source):
            start = stage_match.start()
            tail = source[start:start + 1200]
            function_match = re.search(r"\bfn\s+([A-Za-z_]\w*)\s*\(", tail)
            if not function_match:
                continue
            function_start = start + function_match.start()
            name = function_match.group(1)
            open_paren = source.find("(", function_start + function_match.group(0).index("("))
            depth = 0
            close_paren = -1
            for position in range(open_paren, len(source)):
                if source[position] == "(":
                    depth += 1
                elif source[position] == ")":
                    depth -= 1
                    if depth == 0:
                        close_paren = position
                        break
            if close_paren < 0:
                fail(f"{path}: unterminated entrypoint signature for {name}")
            brace = source.find("{", close_paren)
            if brace < 0 or brace - start > 1500:
                fail(f"{path}: missing entrypoint body for {name}")
            signature = " ".join(source[start:brace].split())
            line = source[:start].count("\n") + 1
            signatures.append({
                "stage": stage_match.group(1), "name": name,
                "line": line, "signature": signature,
            })
        bindings = []
        for index, line in enumerate(lines):
            if "@group(" not in line:
                continue
            joined = " ".join(lines[index:index + 5])
            group_binding = binding_re.search(joined)
            variable = variable_re.search(joined)
            if group_binding:
                bindings.append({
                    "group": int(group_binding.group(1)),
                    "binding": int(group_binding.group(2)),
                    "name": variable.group(1) if variable else None,
                    "type": variable.group(2).strip() if variable else None,
                    "line": index + 1,
                })
        features = [feature for feature in FEATURES if feature in source]
        source_line_count = len(lines)
        # The raw-content API and Git checkout may differ only in whether the
        # final newline is represented as an empty split element.
        if source_line_count not in (module["line_count"], module["line_count"] - 1):
            fail(f"{path}: line count changed ({source_line_count} vs {module['line_count']}, allowing final-newline normalization)")
        if entries != module["entry_points"]:
            fail(f"{path}: entry-point inventory mismatch: {entries!r}")
        if signatures != module.get("entrypoint_signatures", []):
            fail(f"{path}: exact entrypoint signatures mismatch")
        if bindings != module["bindings"]:
            fail(f"{path}: binding inventory mismatch: {bindings!r}")
        if features != module["features"]:
            fail(f"{path}: GLES2 feature marker mismatch: {features!r}")
    print(f"PASS: {len(modules)} runtime WGSL modules, exact entrypoint signatures, bindings and GLES2 feature markers match pinned upstream {pin} ({source_identity})")


if __name__ == "__main__":
    main()
