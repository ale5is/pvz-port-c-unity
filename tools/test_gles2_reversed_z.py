#!/usr/bin/env python3
"""Regression test for the GLES2 world/HUD depth convention split."""
import subprocess
import sys
from pathlib import Path
import unittest


class ReversedZTests(unittest.TestCase):
    def test_world_reversed_z_and_hud_forward_z_are_separated(self):
        checker = Path(__file__).with_name("check_gles2_reversed_z.py")
        result = subprocess.run([sys.executable, str(checker)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("share reversed-Z", result.stdout)


if __name__ == "__main__":
    unittest.main()
