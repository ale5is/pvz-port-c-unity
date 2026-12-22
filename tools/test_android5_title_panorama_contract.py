"""Regression tests for the real Android GLES2 title panorama integration."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_title_panorama_contract import title_panorama_blockers

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = Path(os.environ.get("PAVO_ANDROID5_SOURCE_ROOT", str(ROOT / "upstream/horizon-078")))


class TitlePanoramaContractTests(unittest.TestCase):
    def test_generated_horizon_source_has_a_complete_title_panorama_path(self):
        blockers = title_panorama_blockers(SOURCE_ROOT)
        self.assertEqual(blockers, [], "\n".join(blockers))


if __name__ == "__main__":
    unittest.main()