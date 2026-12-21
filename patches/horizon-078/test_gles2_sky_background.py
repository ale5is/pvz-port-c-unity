#!/usr/bin/env python3
"""Regression test for the exact GLES2 sky background patcher."""
from pathlib import Path
import subprocess
import sys
import unittest

CHECKER = Path(__file__).with_name("gles2-sky-background-check.py")
UPSTREAM = Path(__file__).resolve().parents[2] / "upstream/horizon-078"

class SkyBackgroundPatcherTest(unittest.TestCase):
    def test_pinned_sources_and_generated_fixture(self):
        result = subprocess.run(
            [sys.executable, str(CHECKER), "--upstream", str(UPSTREAM)],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("passed", result.stdout)

if __name__ == "__main__":
    unittest.main()
