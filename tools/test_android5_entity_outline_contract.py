#!/usr/bin/env python3
"""Compile and run the GLES2 field-40 outline contract test without an EGL device."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument(
    "--require-compiler",
    action="store_true",
    help="fail instead of skipping when no host C++ compiler is available",
)
args = parser.parse_args()

root = Path(__file__).resolve().parents[1]
cpp = root / "tools/gles2-hud-prototype/app/src/main/cpp"
test = root / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_entity_outline_contract_test.cpp"
compiler = shutil.which("c++") or shutil.which("clang++")
if compiler is None:
    message = "No host C++ compiler is available for the GLES2 entity-outline contract test"
    if args.require_compiler:
        raise SystemExit("FAIL: " + message)
    print("SKIP: " + message)
    raise SystemExit(0)

if not (cpp / "gles2_entity_outline_contract.h").is_file() or not test.is_file():
    raise SystemExit("FAIL: GLES2 entity-outline contract header or host test is missing")

with tempfile.TemporaryDirectory(prefix="pavo-android5-outline-") as temp:
    binary = Path(temp) / "gles2_entity_outline_contract_test"
    command = [
        compiler,
        "-std=c++17",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-pedantic",
        "-I",
        str(cpp),
        str(test),
        "-o",
        str(binary),
    ]
    subprocess.run(command, check=True)
    subprocess.run([str(binary)], check=True)

print("PASS: GLES2 entity-outline bounds, quad topology, finite-input and matrix contracts.")
