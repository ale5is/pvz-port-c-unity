#!/usr/bin/env python3
"""Regression test for the GLES2 Frame v1 outline/debug-line consumer."""
import subprocess
import sys
from pathlib import Path
import unittest


class Gles2OutlineDebugTests(unittest.TestCase):
    def test_outline_debug_contract_and_runtime_routes(self):
        checker = Path(__file__).with_name("gles2-outline-debug-check.py")
        result = subprocess.run(
            [sys.executable, str(checker)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("outline/debug, first-person hand, End sky/flash source", result.stdout)


if __name__ == "__main__":
    unittest.main()
