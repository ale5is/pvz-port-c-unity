#!/usr/bin/env python3
"""Run the isolated API 22 OpenSL ES integration and ownership checks."""
from pathlib import Path
import subprocess
import sys

checker = Path(__file__).resolve().with_name("check_android5_opensl_audio.py")
result = subprocess.run([sys.executable, str(checker)], text=True, capture_output=True)
if result.returncode:
    raise SystemExit(result.stdout + result.stderr)
print(result.stdout, end="")
