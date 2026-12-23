#!/usr/bin/env python3
"""Regression tests for pinning the exact Mojang version JSON used by Android preparation."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/android5-prepare-pinned-manifest.py"
OLD = '''    entry = next((v for v in fetch_json(MANIFEST)['versions'] if v['id'] == version), None)
    if entry is None:
        raise ValueError(f"Mojang does not list Minecraft {version}")
    # Mojang metadata may be republished: lab.download checks the catalog SHA-1,
    # and client/server jar hashes are checked against the engine pins below.
    versions = directory / 'versions' / version
    manifest_path = versions / f'{version}.json'
    lab.download(entry['url'], manifest_path, entry['sha1'])
'''


class PinnedManifestPatcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "tools").mkdir()
        self.source = self.root / "tools/android_prepare.py"
        self.source.write_text("def download_game(version, directory):\n" + OLD + "    manifest = {}\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_patcher(self):
        return subprocess.run(
            [sys.executable, str(PATCHER), str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_uses_exact_pinned_manifest_url_and_checksum(self):
        result = self.run_patcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        patched = self.source.read_text(encoding="utf-8")
        self.assertNotIn("fetch_json(MANIFEST)['versions']", patched)
        self.assertIn("/v1/packages/{pins['manifest_sha1']}/{version}.json", patched)
        self.assertIn("lab.download(manifest_url, manifest_path, pins['manifest_sha1'])", patched)

    def test_is_idempotent(self):
        first = self.run_patcher()
        self.assertEqual(first.returncode, 0, first.stderr)
        once = self.source.read_bytes()
        second = self.run_patcher()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.source.read_bytes(), once)

    def test_rejects_ambiguous_old_anchor_without_editing(self):
        self.source.write_text("def download_game(version, directory):\n" + OLD + OLD, encoding="utf-8")
        before = self.source.read_bytes()
        result = self.run_patcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("found 2", result.stderr)
        self.assertEqual(self.source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
